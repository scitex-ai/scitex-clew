#!/usr/bin/env python3
"""Recorded lineage moves with the project directory.

THE PROBLEM
-----------
clew records every path absolute and resolved (``/workspace/proj/data/a.csv``):
``file_path`` is part of a ``file_hashes`` row's identity, and every lookup
matches the resolved spelling. The project's SCOPE already travels with the
directory (``.scitex/clew/project-id``, see :mod:`._scope`), but the paths do
not. Copy, move or mount the project somewhere else, or delete the run
directory it was recorded in (a container's work dir at teardown), and every
claim reports ``SOURCE_MISSING`` and every lineage lookup ``NO_LINEAGE``.

THE DESIGN
----------
* Each checkout records WHERE its records were written: a small marker,
  ``<root>/.scitex/clew/runtime/project-root.json`` holding the resolved
  project root and the project scope. It is regenerable runtime state (the
  directory carries its own ``*`` .gitignore), and it travels with any copy
  of the directory, so a copy knows the root its records name.
* Every in-project path of a record is that root plus a relative path; the
  content hashes, not the paths, decide "unchanged".
* When clew opens a project whose marker names ANOTHER root ``OLD`` (same
  scope), the project moved. Every record of the scope under ``OLD`` is
  re-keyed onto the current root — runs, file hashes, claims, citations —
  with the same machinery that follows a session's run-dir move. Paths
  outside ``OLD`` (system files, shared datasets, a sibling checkout) are
  never rewritten: they stay absolute and are reported as external.
* This happens automatically only when it is unambiguous: ``OLD`` no longer
  exists, or ``OLD`` is another spelling of the current root (a symlink or
  mount pointing here). When ``OLD`` still exists as a separate directory —
  a copy beside its original, both sharing one scope — the records may be
  the original's, so nothing is changed and a warning gives the explicit
  command, ``clew store rebase --from OLD --to NEW``.
* Records keep their absolute form in the store. ``file_path`` is identity:
  storing it relative would fork every existing row and break older clew
  versions reading the same host store. Stores written before this change
  still verify in place; one whose project already moved is rebased with the
  explicit command (``clew store list-roots`` lists the roots its runs recorded).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from .._core._logging import getLogger
from .._core._times import local_stamp
from ._rebase_conflicts import (
    RebaseConflictError,
    apply_rebind,
    find_conflicts,
    format_conflicts,
    plan_rebind,
)
from ._relocate import relocated, relocated_json, relocated_tree

logger = getLogger(__name__)

__all__ = [
    "MARKER_SCHEMA",
    "ProjectRebaseError",
    "RebaseConflictError",
    "adopt_moved_root",
    "marker_path",
    "read_marker",
    "rebase_store",
    "recorded_roots",
    "write_marker",
]

#: Schema tag of the marker document.
MARKER_SCHEMA = "clew-project-root/1"

#: (store, scope, root) triples this process already checked.
_checked: set[tuple[str, str, str]] = set()
#: Warnings already given in this process.
_warned: set[str] = set()

#: How many external paths a report names (the count is always complete).
_EXTERNAL_SAMPLE = 20


class ProjectRebaseError(ValueError):
    """A rebase request that cannot be carried out safely."""


def marker_path(root: str | os.PathLike) -> Path:
    """Where ``root``'s project-root marker lives."""
    return Path(root) / ".scitex" / "clew" / "runtime" / "project-root.json"


def read_marker(root: str | os.PathLike) -> dict | None:
    """The marker at ``root`` as a dict, or None when absent or unreadable."""
    try:
        data = json.loads(marker_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("project_root"):
        return None
    return data


def write_marker(root: str | os.PathLike, project: str) -> bool:
    """Record that ``project``'s records here are written at ``root``.

    Best effort (a read-only checkout simply has no marker) and atomic (a
    temp file renamed into place). Returns whether the marker was written.
    """
    path = marker_path(root)
    body = {
        "schema": MARKER_SCHEMA,
        "project_root": str(root),
        "project": project,
        "recorded_at": local_stamp()[:19],
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        ignore = path.parent / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        return False
    return True


def _inside(inner: str, outer: str) -> bool:
    """True when ``inner`` is ``outer`` or lies below it (path components)."""
    return relocated(inner, outer, outer) is not None


def _nested(a: str, b: str) -> bool:
    """True when one root is the other or lies below it."""
    return _inside(a, b) or _inside(b, a)


def _same_directory(old: str, root: Path) -> bool:
    try:
        return Path(old).resolve() == root
    except OSError:
        return False


def _warn_once(key: str, message: str) -> None:
    if key not in _warned:
        _warned.add(key)
        logger.warning(message)


def _store_key() -> str:
    return os.environ.get("SCITEX_STORE_DSN", "")


def adopt_moved_root(project: str, *, db=None) -> dict | None:
    """Re-key ``project``'s records if its directory moved; see module doc.

    Called whenever clew opens a store for the environment's project. The
    common case costs one small file read. Returns the rebase report when
    records were moved, else None. Never raises: a failure here must not stop
    the caller from reading or recording; it is logged instead.
    """
    from ._explicit import explicit_scope
    from ._paths import project_root_info
    from ._scope import is_planned

    if explicit_scope() is not None:
        # A host-pinned store (scitex_clew.project_store): the host owns the
        # paths of the records it serves.
        return None
    if is_planned(project):
        # Nothing is recorded under it, and looking must not write a marker.
        return None
    root = Path(project_root_info()["project_root"]).resolve()
    key = (_store_key(), project, str(root))
    if key in _checked:
        return None
    _checked.add(key)
    try:
        return _adopt(project, root, db)
    except Exception as exc:  # noqa: BLE001 - logged; never blocks the caller
        logger.warning(
            f"clew: could not check whether project {root} moved "
            f"({type(exc).__name__}: {exc}); records were left as they are."
        )
        return None


def _adopt(project: str, root: Path, db) -> dict | None:
    marker = read_marker(root)
    if marker is None or marker.get("project") != project:
        # First open here (or the id changed): record where we are. Records
        # an older clew wrote elsewhere are not guessed at.
        write_marker(root, project)
        return None
    old = str(marker["project_root"])
    if old == str(root):
        return None
    command = f"clew store rebase --from {old} --to {root}"
    if _nested(old, str(root)):
        # Never automatic: a nested pair is not an unambiguous move. When OLD
        # lies inside this root (a nested checkout such as a git worktree),
        # the explicit rebase is safe and the warning names it.
        hint = f":\n\n    {command}\n" if _inside(old, str(root)) else "."
        _warn_once(
            f"nested:{old}:{root}",
            f"clew: this project's records were written at {old}, which "
            f"contains (or lies inside) the current root {root}. Nothing was "
            f"changed; rebase explicitly if the project really moved{hint}",
        )
        return None
    if os.path.exists(old) and not _same_directory(old, root):
        _warn_once(
            f"copy:{old}:{root}",
            f"clew: this project is a copy of {old} (which still exists) and "
            "shares its provenance scope; its records point at the original's "
            "files. Nothing was changed. To point them at this copy:\n\n"
            f"    {command}\n",
        )
        return None
    report = rebase_store(old, root, project=project, db=db)
    moved = report["total"]
    logger.warning(
        f"clew: project moved from {old} to {root}; re-keyed {moved} "
        f"record(s) onto the new root ({report['external']} external path(s) "
        "left absolute)."
    )
    return report


def rebase_store(
    old_root: str | os.PathLike,
    new_root: str | os.PathLike | None = None,
    *,
    project: str | None = None,
    db=None,
    dry_run: bool = False,
    rebind_by_disk: bool = False,
    resolve_by_disk_bytes: bool = False,
) -> dict:
    """Point a project's records under ``old_root`` at ``new_root``.

    Every run, file-hash, claim and citation record of the project whose path
    is ``old_root`` or lies below it is rewritten to the same relative path
    under ``new_root`` (default: the current project root). Hashes, statuses
    and every other field are kept; a move changes where the bytes are, not
    what they are. Paths outside ``old_root`` are left as recorded and
    counted as ``external``. Idempotent. On success the current checkout's
    marker names ``new_root``.

    ``old_root`` is taken literally (made absolute, not resolved: after a move
    it usually no longer exists). ``project`` pins the scope (default: this
    project's); ``db`` is an open ``VerificationDB`` of that scope to reuse.

    Rows moved next to rows already at ``new_root`` for the same path (other
    runs, other bytes) are history and are kept side by side. Only an
    identity clash is refused — the same ``(session, path, role)`` already at
    ``new_root`` with other bytes (see :mod:`._rebase_conflicts`); ``dry_run``
    lists clashes without raising. No row is hidden or dropped. With
    ``rebind_by_disk`` each claim on a moved path is bound to the run whose
    recorded hash is the bytes now on disk (``rebound``; claims no run
    recorded the bytes for are listed in ``not_rebound``).
    ``resolve_by_disk_bytes`` is the 0.60.0 name of ``rebind_by_disk``.

    Returns ``{"from", "to", "project", "dry_run", "runs", "file_hashes",
    "claims", "citations", "total", "external", "external_examples",
    "conflicts", "rebound", "not_rebound", "dropped"}`` (``dropped`` is
    always empty: nothing is dropped).

    Raises
    ------
    RebaseConflictError
        An identity clash; nothing is written. ``conflicts`` lists them.
    ProjectRebaseError
        A root is the filesystem root, or ``new_root`` lies inside
        ``old_root``. ``old_root`` inside ``new_root`` is allowed: a nested
        checkout (a git worktree under ``<repo>/.worktrees/``) is adopted by
        the checkout that contains it, and only paths under ``old_root`` move.
    """
    from ._paths import _find_project_root
    from ._scope import resolve_project_scope

    old = os.path.abspath(os.fspath(old_root)).rstrip(os.sep)
    new = str(
        Path(new_root if new_root is not None else _find_project_root()).resolve()
    )
    if not old or not new or new == os.sep:
        raise ProjectRebaseError("refusing to rebase from or to the filesystem root")
    if old != new and _inside(new, old):
        # NEW inside OLD: every path already under NEW is also under OLD and
        # would move again (OLD/x/a -> OLD/x/x/a). OLD inside NEW is fine: a
        # nested checkout (``<repo>/.worktrees/<name>``) adopted by the
        # checkout that contains it; only paths under OLD match, and none are
        # left under OLD afterwards, so a second run is a no-op.
        raise ProjectRebaseError(
            f"{new} lies inside {old}; rebasing onto a directory inside the "
            "old root would rewrite paths that are already in place"
        )
    scope = project if project is not None else resolve_project_scope()
    report: dict = {
        "from": old,
        "to": new,
        "project": scope,
        "dry_run": dry_run,
        "runs": 0,
        "file_hashes": 0,
        "claims": 0,
        "citations": 0,
        "conflicts": [],
        "rebound": [],
        "not_rebound": [],
        "dropped": [],
    }
    rebind = rebind_by_disk or resolve_by_disk_bytes
    owned = db is None
    if owned:
        from ._core import VerificationDB

        db = VerificationDB(project=scope)
    try:
        external = _external_paths(db, old, new)
        if old != new:
            report["conflicts"] = find_conflicts(db, old, new)
            if report["conflicts"] and not dry_run:
                raise RebaseConflictError(
                    f"rebasing {old} onto {new} would overwrite "
                    f"{len(report['conflicts'])} recorded row(s) of the same "
                    "session with other bytes; nothing was changed.\n"
                    + "\n".join(format_conflicts(report["conflicts"])),
                    report["conflicts"],
                )
            if rebind:
                plan = _rebind_plan(db, scope, old, new)
                report["rebound"], report["not_rebound"] = plan
            report.update(db.relocate_project_paths(old, new, dry_run=dry_run))
            report["claims"] = _rebase_claims(scope, old, new, dry_run)
            if not dry_run:
                apply_rebind(scope, report["rebound"])
            report["citations"] = _rebase_citations(scope, old, new, dry_run)
    finally:
        if owned:
            db.close()
    report["total"] = sum(
        report[k] for k in ("runs", "file_hashes", "claims", "citations")
    )
    report["external"] = len(external)
    report["external_examples"] = sorted(external)[:_EXTERNAL_SAMPLE]
    if not dry_run and _same_directory(new, Path(_find_project_root()).resolve()):
        write_marker(new, scope)
    return report


def _rebind_plan(db, scope: str, old: str, new: str):
    """Claims on moved output paths, matched to the producers after the move."""
    from .._claim._store import _new_store

    producers, moved_paths = {}, set()
    rows = db._file_hashes.rows()
    for row, at in zip(rows, db.times_of(rows)):
        values = {**row.values, "recorded_at": at}
        if values.get("role") != "output":
            continue
        target = relocated(values.get("file_path"), old, new)
        if target is not None:
            moved_paths.add(target)
        path = target or values.get("file_path")
        producers.setdefault(path, []).append(values)
    producers = {p: rows for p, rows in producers.items() if p in moved_paths}
    store = _new_store(project=scope)
    try:
        claims = []
        for row in store.rows():
            values = dict(row.values)
            source = values.get("source_file")
            values["source_file"] = relocated(source, old, new) or source
            claims.append(values)
    finally:
        store.close()
    return plan_rebind(claims, producers)


def _external_paths(db, old: str, new: str) -> set[str]:
    """Recorded file paths under neither root — left absolute, never moved."""
    out = set()
    for row in db._file_hashes.rows():
        path = row.values.get("file_path")
        if (
            path
            and os.path.isabs(path)
            and relocated(path, old, old) is None
            and relocated(path, new, new) is None
        ):
            out.add(path)
    return out


def _rebase_claims(scope: str, old: str, new: str, dry_run: bool) -> int:
    from .._claim._relocate import relocate_claim_paths
    from .._claim._store import _new_store

    store = _new_store(project=scope)
    try:
        return len(relocate_claim_paths(old, new, store=store, dry_run=dry_run))
    finally:
        store.close()


def relocated_citation_row(values, old: str, new: str) -> dict | None:
    """The changed fields of a ``citations`` row moved, or None if unchanged.

    Two paths of a citation lie in the project: ``manuscript_file`` (where the
    key is cited) and the bib file inside ``check_json`` (the entry Clew
    checked, re-read by its hash on every verify). Both move; a path outside
    ``old`` is kept as recorded.
    """
    payload = {"cite_key": values["cite_key"]}
    moved = relocated(values.get("manuscript_file"), old, new)
    if moved is not None:
        payload["manuscript_file"] = moved
    check = values.get("check_json")
    if isinstance(check, str):
        relocated_check = relocated_json(check, old, new)
    elif isinstance(check, dict):
        relocated_check = relocated_tree(check, old, new)
    else:
        relocated_check = check
    if relocated_check != check:
        payload["check_json"] = relocated_check
    return payload if len(payload) > 1 else None


def _rebase_citations(scope: str, old: str, new: str, dry_run: bool) -> int:
    from scitex_dev.store import ANY_REVISION

    from .._citation._model import citations_store

    store = citations_store(project=scope)
    changed = 0
    try:
        with store.batch():
            for row in store.rows():
                payload = relocated_citation_row(row.values, old, new)
                if payload is None:
                    continue
                changed += 1
                if not dry_run:
                    store.put(payload, expected_revision=ANY_REVISION)
    finally:
        store.close()
    return changed


def recorded_roots(project: str | None = None, *, db=None) -> list[dict]:
    """The project roots this project's records were written at.

    From each run's recorded root (``clew_project_root`` / the session's
    ``project_root`` in the run metadata) plus the current checkout's marker.
    Each entry: ``{"root", "runs", "exists", "current"}``, most runs first.
    Use it to find ``--from`` for ``clew store rebase`` on a store written
    before the marker existed.
    """
    from ._paths import _find_project_root
    from ._scope import resolve_project_scope

    scope = project if project is not None else resolve_project_scope()
    current = str(Path(_find_project_root()).resolve())
    counts: dict[str, int] = {}
    owned = db is None
    if owned:
        from ._core import VerificationDB

        db = VerificationDB(project=scope)
    try:
        for row in db._runs.rows():
            root = _run_root(row.values.get("metadata"))
            if root:
                counts[root] = counts.get(root, 0) + 1
    finally:
        if owned:
            db.close()
    marker = read_marker(current)
    if marker and marker.get("project") == scope:
        counts.setdefault(str(marker["project_root"]), 0)
    return [
        {
            "root": root,
            "runs": n,
            "exists": os.path.isdir(root),
            "current": root == current,
        }
        for root, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]


def _run_root(raw) -> str | None:
    try:
        meta = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return None
    if not isinstance(meta, dict):
        return None
    info = meta.get("clew_project_root")
    if isinstance(info, dict) and info.get("project_root"):
        return str(info["project_root"])
    root = meta.get("project_root")
    return str(root) if isinstance(root, str) and root else None


# EOF
