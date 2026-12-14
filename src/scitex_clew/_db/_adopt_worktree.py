#!/usr/bin/env python3
"""Adopt a linked git worktree's records into its main checkout's scope.

WHY THIS EXISTS
---------------
Since 0.58.0 every linked worktree has its own provenance scope
(:mod:`._worktree`, :mod:`._scope`). A common workflow re-records evidence
in a worktree, merges the branch and fast-forwards the main checkout. The
main checkout's scope then needs those records, keyed at the main checkout's
paths; :func:`._rebase_store.rebase_store` only re-keys paths within ONE
scope, so the main checkout kept resolving its claims to its own older runs.

WHAT IT DOES
------------
Every run, file hash, session parent, environment, claim and citation of the
worktree's scope is copied into the main checkout's scope, with each path
under the worktree root re-keyed to the same relative path under the main
root (paths outside it stay as recorded). The worktree's own scope is left
untouched: adopting copies, it never deletes. Rows already present with the
same content are skipped; verification results are not copied (they are
derived: verify again from the main checkout).

CONFLICTS
---------
It refuses, writing nothing, when a copied row cannot coexist with one the
main scope already holds:

* ``claim``    — the same claim id with a different source (file or hash) or
                 value: two producers for one claim id;
* ``path``     — the same output file recorded with different bytes by the
                 adopted runs and by the main scope's runs;
* ``run``      — the same session id with a different script;
* ``citation`` — the same cite key with a different DOI.

Each conflict names the claim id or path and both sides' sessions,
timestamps and recorded hashes. ``resolve_by_disk_bytes`` decides ``claim``
and ``path`` conflicts by the bytes now on disk under the main root (the side
that recorded them is kept, the other dropped and reported); a conflict the
disk does not decide, and every ``run`` / ``citation`` conflict, is refused.
"""

from __future__ import annotations

import os
from pathlib import Path

from .._hash import hash_file, hashes_match
from ._relocate import relocated, relocated_hash_row, relocated_json

__all__ = ["AdoptError", "adopt_worktree", "format_adopt_conflicts"]

_W, _M = "worktree", "main"


class AdoptError(ValueError):
    """The adoption cannot be carried out; ``conflicts`` lists any collisions."""

    def __init__(self, message: str, conflicts: list[dict] | None = None):
        super().__init__(message)
        self.conflicts = conflicts or []


def _scope_of(root: Path) -> str:
    from ._scope import _read_project_id, project_id_path

    scope = _read_project_id(project_id_path(root))
    if not scope:
        raise AdoptError(f"{root} has no clew project id; nothing recorded there")
    return scope


def _bare(values) -> dict:
    return {k: v for k, v in dict(values).items() if k != "project"}


def _disk_hash(path: str | None) -> str | None:
    try:
        return hash_file(path) if path and os.path.isfile(path) else None
    except OSError:
        return None


def _side(side: str, session, recorded_at, hash_) -> dict:
    return {"side": side, "session_id": session, "recorded_at": recorded_at,
            "hash": hash_}  # fmt: skip


def _plan_runs(wdb, mdb, old, new, conflicts) -> list[dict]:
    moves = []
    for row in wdb._runs.rows():
        values = _bare(row.values)
        values["script_path"] = relocated(
            values.get("script_path"), old, new
        ) or values.get("script_path")
        values["metadata"] = relocated_json(values.get("metadata"), old, new)
        have = mdb._runs.get((values["session_id"],))
        if have is None:
            moves.append(values)
        elif have.values.get("script_path") != values["script_path"]:
            conflicts.append({"kind": "run", "key": values["session_id"], "sides": [
                _side(_W, values["session_id"], values.get("started_at"),
                      values.get("script_path")),
                _side(_M, values["session_id"], have.values.get("started_at"),
                      have.values.get("script_path"))]})  # fmt: skip
    return moves


def _plan_hashes(wdb, mdb, old, new, conflicts) -> list[dict]:
    moves = []
    main_outputs: dict[str, list] = {}
    for row in mdb._file_hashes.rows():
        if row.values.get("role") == "output":
            main_outputs.setdefault(row.values.get("file_path"), []).append(row.values)
    flagged: dict[str, dict] = {}
    for row in wdb._file_hashes.rows():
        values = relocated_hash_row(row.values, old, new) or _bare(row.values)
        values = {k: v for k, v in values.items() if k != "project"}
        target = values["file_path"]
        existing = main_outputs.get(target, []) if values["role"] == "output" else []
        clash = [e for e in existing if not hashes_match(e.get("hash"), values["hash"])]
        if clash:
            entry = flagged.setdefault(target, {"kind": "path", "key": target,
                "sides": [_side(_M, e.get("session_id"), e.get("recorded_at"),
                                e.get("hash")) for e in clash], "rows": []})  # fmt: skip
            entry["sides"].append(_side(_W, values["session_id"],
                                        values.get("recorded_at"), values["hash"]))  # fmt: skip
            entry["rows"].append(values)
            continue
        same = mdb._file_hashes.get((values["session_id"], target, values["role"]))
        if same is None or not hashes_match(same.values.get("hash"), values["hash"]):
            moves.append(values)
    conflicts.extend(flagged.values())
    return moves


def _plan_claims(wscope, mscope, old, new, conflicts) -> list[dict]:
    from .._claim._store import _new_store

    with _new_store(project=wscope) as wstore, _new_store(project=mscope) as mstore:
        main = {r.values["claim_id"]: r.values for r in mstore.rows()}
        moves = []
        for row in wstore.rows():
            values = _bare(row.values)
            for name in ("source_file", "file_path"):
                values[name] = relocated(values.get(name), old, new) or values.get(name)
            have = main.get(values["claim_id"])
            if have is None:
                moves.append(values)
                continue
            fields = ("source_file", "source_hash", "claim_value")
            if all(have.get(f) == values.get(f) for f in fields):
                continue
            conflicts.append({"kind": "claim", "key": values["claim_id"],
                "path": values.get("source_file"), "candidate": values, "sides": [
                _side(_W, values.get("source_session"), values.get("registered_at"),
                      values.get("source_hash")),
                _side(_M, have.get("source_session"), have.get("registered_at"),
                      have.get("source_hash"))]})  # fmt: skip
    return moves


def _plan_citations(wscope, mscope, old, new, conflicts) -> list[dict]:
    from .._citation._model import citations_store
    from ._rebase_store import relocated_citation_row

    with citations_store(project=wscope) as ws, citations_store(project=mscope) as ms:
        main = {r.values["cite_key"]: r.values for r in ms.rows()}
        moves = []
        for row in ws.rows():
            values = _bare(row.values)
            values.update(relocated_citation_row(values, old, new) or {})
            have = main.get(values["cite_key"])
            if have is None:
                moves.append(values)
            elif (have.get("doi") or "") != (values.get("doi") or ""):
                conflicts.append({"kind": "citation", "key": values["cite_key"],
                    "sides": [_side(_W, None, values.get("registered_at"),
                                    values.get("doi")),
                              _side(_M, None, have.get("registered_at"),
                                    have.get("doi"))]})  # fmt: skip
    return moves


def _resolve(conflicts: list[dict], plan: dict) -> list[dict]:
    """Decide claim/path conflicts by the disk; return the dropped sides."""
    undecided, dropped = [], []
    for c in conflicts:
        disk = _disk_hash(c["key"] if c["kind"] == "path" else c.get("path"))
        sides = {s["side"] for s in c["sides"]
                 if c["kind"] in ("claim", "path") and disk
                 and hashes_match(s["hash"], disk)}  # fmt: skip
        if len(sides) != 1:
            c["undecided"] = ("cannot be decided by the disk"
                              if c["kind"] in ("run", "citation") else
                              "neither side" if not sides else "both sides")  # fmt: skip
            undecided.append(c)
            continue
        (keep,) = sides
        c["kept_side"] = keep
        dropped += [dict(s, kind=c["kind"], key=c["key"]) for s in c["sides"]
                    if s["side"] != keep]  # fmt: skip
        if keep == _W and c["kind"] == "claim":
            plan["claims"].append(c["candidate"])
        if keep == _W and c["kind"] == "path":
            plan["file_hashes"].extend(c["rows"])
            plan["hide_main"] += [(s["session_id"], c["key"], "output")
                                  for s in c["sides"] if s["side"] == _M]  # fmt: skip
    if undecided:
        raise AdoptError(f"{len(undecided)} conflict(s) the disk does not decide; "
                         "nothing was changed", undecided)  # fmt: skip
    return dropped


def _write(plan: dict, wdb, mdb, mscope: str) -> None:
    from scitex_dev.store import ANY_REVISION

    from .._citation._model import citations_store
    from .._claim._store import _new_store

    with mdb._runs.batch():
        for values in plan["runs"]:
            mdb._runs.put(values, expected_revision=ANY_REVISION)
    with mdb._file_hashes.batch():
        for key in plan["hide_main"]:
            mdb._file_hashes.hide(key, expected_revision=ANY_REVISION)
        for values in plan["file_hashes"]:
            mdb._file_hashes.put(values, expected_revision=ANY_REVISION)
    for row in wdb._session_parents.rows():
        mdb._session_parents.put(_bare(row.values), expected_revision=ANY_REVISION)
    for row in wdb._environments.rows():
        digest = row.values.get("sha256")
        if mdb._environments.get((digest,)) is None:
            mdb._environments.put(_bare(row.values), expected_revision=ANY_REVISION)
    with _new_store(project=mscope) as store, store.batch():
        for values in plan["claims"]:
            store.put(values, expected_revision=ANY_REVISION)
    with citations_store(project=mscope) as store, store.batch():
        for values in plan["citations"]:
            store.put(values, expected_revision=ANY_REVISION)


def adopt_worktree(
    worktree: str | os.PathLike,
    into: str | os.PathLike | None = None,
    *,
    dry_run: bool = False,
    resolve_by_disk_bytes: bool = False,
) -> dict:
    """Copy a linked worktree's records into the main checkout's scope.

    ``worktree`` is the linked worktree's root (it need not exist any more
    when ``into`` is given); ``into`` the main checkout (default: the main
    worktree of ``worktree``'s repository). See the module doc for what is
    copied and what conflicts. ``dry_run`` writes nothing and returns the
    same report. Returns ``{"from", "to", "from_project", "to_project",
    "dry_run", "runs", "file_hashes", "claims", "citations", "moved",
    "conflicts", "dropped"}``; ``moved`` lists the run ids, claim ids and
    cite keys copied.

    Raises
    ------
    AdoptError
        A conflict (``conflicts`` lists it), no main checkout found, or a
        root without a clew project id. Nothing is written.
    """
    from ._core import VerificationDB
    from ._worktree import main_worktree_counterpart

    old = os.path.abspath(os.fspath(worktree)).rstrip(os.sep)
    if into is None:
        main = main_worktree_counterpart(Path(old))
        if main is None:
            raise AdoptError(f"{old} is not a linked git worktree; pass --into")
        into = main
    new = str(Path(into).resolve())
    if old == new:
        raise AdoptError("the worktree and the main checkout are the same directory")
    wscope, mscope = _scope_of(Path(old)), _scope_of(Path(new))
    report = {"from": old, "to": new, "from_project": wscope, "to_project": mscope,
              "dry_run": dry_run, "conflicts": [], "dropped": []}  # fmt: skip
    if wscope == mscope:
        raise AdoptError(
            f"{old} already shares the main checkout's scope {mscope!r}; use "
            f"`clew store rebase --from {old} --to {new}` instead"
        )
    wdb, mdb = VerificationDB(project=wscope), VerificationDB(project=mscope)
    try:
        conflicts: list[dict] = []
        plan = {
            "runs": _plan_runs(wdb, mdb, old, new, conflicts),
            "file_hashes": _plan_hashes(wdb, mdb, old, new, conflicts),
            "claims": _plan_claims(wscope, mscope, old, new, conflicts),
            "citations": _plan_citations(wscope, mscope, old, new, conflicts),
            "hide_main": [],
        }
        report["conflicts"] = conflicts
        if conflicts and resolve_by_disk_bytes:
            try:
                report["dropped"] = _resolve(conflicts, plan)
            except AdoptError:
                if not dry_run:
                    raise
        elif conflicts and not dry_run:
            raise AdoptError(
                f"adopting {old} into {new} would collide in {len(conflicts)} "
                "place(s); nothing was changed. Rerun with --resolve-by-disk to "
                "keep the rows that recorded the bytes now on disk.",
                conflicts,
            )
        for name in ("runs", "file_hashes", "claims", "citations"):
            report[name] = len(plan[name])
        report["moved"] = {
            "runs": sorted(v["session_id"] for v in plan["runs"]),
            "claims": sorted(str(v["claim_id"]) for v in plan["claims"]),
            "citations": sorted(str(v["cite_key"]) for v in plan["citations"]),
        }
        if not dry_run:
            _write(plan, wdb, mdb, mscope)
    finally:
        wdb.close()
        mdb.close()
    return report


def format_adopt_conflicts(conflicts: list[dict]) -> list[str]:
    """Human-readable lines: each conflict and both of its sides."""
    lines = []
    for c in conflicts:
        lines.append(f"CONFLICT {c['kind']} {c['key']}")
        if c.get("undecided"):
            lines.append(f"  undecided: {c['undecided']}")
        for s in c["sides"]:
            lines.append(f"  [{s['side']}] session {s['session_id']} at "
                         f"{s['recorded_at']} hash {s['hash']}")  # fmt: skip
    return lines


# EOF
