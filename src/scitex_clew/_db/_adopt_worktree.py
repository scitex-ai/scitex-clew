#!/usr/bin/env python3
"""Adopt a linked git worktree's records into its main checkout's scope.

WHY THIS EXISTS
---------------
Since 0.58.0 every linked worktree has its own provenance scope
(:mod:`._worktree`, :mod:`._scope`). A common workflow re-records evidence
in a worktree, merges the branch and fast-forwards the main checkout. The
main checkout's scope then needs those records, keyed at the main checkout's
paths; :func:`._rebase_store.rebase_store` only re-keys paths within ONE
scope.

WHAT IT DOES
------------
Every run, file hash, session parent, environment, claim and citation of the
worktree's scope is copied into the main checkout's scope, with each path
under the worktree root re-keyed to the same relative path under the main
root (paths outside it stay as recorded). Copied runs and file hashes are
ADDITIONAL HISTORY: the main scope's own rows for the same paths — older
runs, other bytes — are kept as they are. The worktree's scope is left
untouched. Rows already present with the same content are skipped.
Verification results are not copied (derived: verify again).

WHAT IT REFUSES
---------------
Only rows that cannot coexist (see :mod:`._rebase_conflicts`); nothing is
written when any exists:

* ``run``       — the same session id with a different script;
* ``file_hash`` — the same ``(session, path, role)`` with different bytes;
* ``citation``  — the same cite key with a different DOI.

A claim id the main scope already has is NOT overwritten: which run a claim
rests on is the registrar's call. It is reported as ``claims_kept``. With
``rebind_by_disk`` each claim on a path the adoption touched is bound to the
run whose recorded hash is the bytes on disk, takes the value the worktree
registered for those bytes, and every change is listed.
Nothing is ever hidden or deleted.
"""

from __future__ import annotations

import os
from pathlib import Path

from .._hash import hashes_match
from ._rebase_conflicts import (
    apply_rebind,
    format_conflicts,
    format_rebind,
    plan_rebind,
    side,
)
from ._relocate import relocated, relocated_hash_row, relocated_json

__all__ = ["AdoptError", "adopt_worktree", "format_adopt_report"]

_W, _M = "worktree", "main"


class AdoptError(ValueError):
    """The adoption cannot be carried out; ``conflicts`` lists any clashes."""

    def __init__(self, message: str, conflicts: list[dict] | None = None):
        super().__init__(message)
        self.conflicts = conflicts or []


def _scope_of(root: Path) -> str:
    from ._scope import _read_project_id, project_id_path

    scope = _read_project_id(project_id_path(root))
    if not scope:
        raise AdoptError(f"{root} has no clew project id; nothing recorded there")
    return scope


def _target_scope(root: Path) -> str:
    from ._scope import _read_project_id, _scope_without_id, project_id_path

    return _read_project_id(project_id_path(root)) or _scope_without_id(root)


def _bare(values) -> dict:
    return {k: v for k, v in dict(values).items() if k != "project"}


def _plan_runs(wdb, mdb, old, new, conflicts) -> list[dict]:
    copies = []
    for row in wdb._runs.rows():
        values = _bare(row.values)
        script = values.get("script_path")
        values["script_path"] = relocated(script, old, new) or script
        values["metadata"] = relocated_json(values.get("metadata"), old, new)
        have = mdb._runs.get((values["session_id"],))
        if have is None:
            copies.append(values)
        elif have.values.get("script_path") != values["script_path"]:
            conflicts.append({"kind": "run", "key": values["session_id"], "sides": [
                dict(side(_W, values), hash=values["script_path"]),
                dict(side(_M, have.values), hash=have.values.get("script_path"))]})  # fmt: skip
    return copies


def _plan_hashes(wdb, mdb, old, new, conflicts) -> list[dict]:
    copies = []
    for row in wdb._file_hashes.rows():
        values = relocated_hash_row(row.values, old, new) or _bare(row.values)
        values = {k: v for k, v in values.items() if k != "project"}
        have = mdb._file_hashes.get(
            (values["session_id"], values["file_path"], values["role"])
        )
        if have is None:
            copies.append(values)
        elif not hashes_match(have.values.get("hash"), values.get("hash")):
            conflicts.append({"kind": "file_hash", "key": values["file_path"],
                              "role": values["role"],
                              "sides": [side(_W, values), side(_M, have.values)]})  # fmt: skip
    return copies


def _plan_claims(wscope, mscope, old, new):
    from .._claim._store import _new_store

    with _new_store(project=wscope) as wstore, _new_store(project=mscope) as mstore:
        main = {r.values["claim_id"]: _bare(r.values) for r in mstore.rows()}
        copies, kept, registered = [], [], {}
        for row in wstore.rows():
            values = _bare(row.values)
            for name in ("source_file", "file_path"):
                values[name] = relocated(values.get(name), old, new) or values.get(name)
            registered[values["claim_id"]] = values
            have = main.get(values["claim_id"])
            if have is None:
                copies.append(values)
            elif any(have.get(f) != values.get(f)
                     for f in ("source_file", "source_hash", "claim_value",
                               "source_session")):  # fmt: skip
                kept.append({"claim_id": values["claim_id"],
                             "main_session": have.get("source_session"),
                             "worktree_session": values.get("source_session")})  # fmt: skip
    return copies, kept, list(main.values()), registered


def _plan_citations(wscope, mscope, old, new, conflicts) -> list[dict]:
    from .._citation._model import citations_store
    from ._rebase_store import relocated_citation_row

    with citations_store(project=wscope) as ws, citations_store(project=mscope) as ms:
        main = {r.values["cite_key"]: r.values for r in ms.rows()}
        copies = []
        for row in ws.rows():
            values = _bare(row.values)
            values.update(relocated_citation_row(values, old, new) or {})
            have = main.get(values["cite_key"])
            if have is None:
                copies.append(values)
            elif (have.get("doi") or "") != (values.get("doi") or ""):
                conflicts.append({"kind": "citation", "key": values["cite_key"],
                    "sides": [dict(side(_W, values), hash=values.get("doi")),
                              dict(side(_M, have), hash=have.get("doi"))]})  # fmt: skip
    return copies


def _rebind(mdb, plan: dict, main_claims: list[dict], registered: dict[str, dict]):
    """Claims of the main scope on touched paths, matched by disk bytes."""
    touched = {v["file_path"] for v in plan["file_hashes"] if v["role"] == "output"}
    producers: dict[str, list[dict]] = {}
    rows = mdb._file_hashes.rows()
    for row, at in zip(rows, mdb.times_of(rows)):
        values = {**row.values, "recorded_at": at}
        if values.get("role") == "output" and values.get("file_path") in touched:
            producers.setdefault(values["file_path"], []).append(values)
    for values in plan["file_hashes"]:
        if values["role"] == "output":
            producers.setdefault(values["file_path"], []).append(values)
    return plan_rebind(main_claims + plan["claims"], producers, registered)


def _write(plan: dict, wdb, mdb, mscope: str) -> None:
    from scitex_dev.store import ANY_REVISION

    from .._citation._model import citations_store
    from .._claim._store import _new_store

    with mdb._runs.batch():
        for values in plan["runs"]:
            mdb._runs.put(values, expected_revision=ANY_REVISION)
    with mdb._file_hashes.batch():
        for values in plan["file_hashes"]:
            mdb._file_hashes.put(values, expected_revision=ANY_REVISION)
    for row in wdb._session_parents.rows():
        mdb._session_parents.put(_bare(row.values), expected_revision=ANY_REVISION)
    for row in wdb._environments.rows():
        if mdb._environments.get((row.values.get("sha256"),)) is None:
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
    rebind_by_disk: bool = False,
    resolve_by_disk_bytes: bool = False,
) -> dict:
    """Copy a linked worktree's records into the main checkout's scope.

    ``worktree`` is the linked worktree's root (it need not exist any more
    when ``into`` is given); ``into`` the main checkout (default: the main
    worktree of ``worktree``'s repository). See the module doc for what is
    copied, what is refused and what is re-bound. ``dry_run`` writes nothing
    and returns the same report. ``resolve_by_disk_bytes`` is the 0.60.0 name
    of ``rebind_by_disk``.

    Returns ``{"from", "to", "from_project", "to_project", "dry_run", "runs",
    "file_hashes", "claims", "citations", "copied", "claims_kept",
    "conflicts", "rebound", "not_rebound", "dropped"}``; ``copied`` lists
    the run ids, claim ids and cite keys copied; ``dropped`` is always empty.

    Raises
    ------
    AdoptError
        A clash (``conflicts`` lists it), no main checkout found, or a root
        without a clew project id. Nothing is written.
    """
    from ._core import VerificationDB
    from ._worktree import main_worktree_counterpart

    old = os.path.abspath(os.fspath(worktree)).rstrip(os.sep)
    if into is None:
        into = main_worktree_counterpart(Path(old))
        if into is None:
            raise AdoptError(f"{old} is not a linked git worktree; pass --into")
    new = str(Path(into).resolve())
    if old == new:
        raise AdoptError("the worktree and the main checkout are the same directory")
    # The main checkout may have recorded nothing yet: the first copied record
    # then puts its id on disk, and a dry run writes nothing.
    wscope, mscope = _scope_of(Path(old)), _target_scope(Path(new))
    if wscope == mscope:
        raise AdoptError(
            f"{old} already shares the main checkout's scope {mscope!r}; use "
            f"`clew store rebase --from {old} --to {new}` instead"
        )
    report = {"from": old, "to": new, "from_project": wscope, "to_project": mscope,
              "dry_run": dry_run, "rebound": [], "not_rebound": [], "dropped": []}  # fmt: skip
    wdb, mdb = VerificationDB(project=wscope), VerificationDB(project=mscope)
    try:
        conflicts: list[dict] = []
        claims, kept, main_claims, registered = _plan_claims(wscope, mscope, old, new)
        plan = {
            "runs": _plan_runs(wdb, mdb, old, new, conflicts),
            "file_hashes": _plan_hashes(wdb, mdb, old, new, conflicts),
            "claims": claims,
            "citations": _plan_citations(wscope, mscope, old, new, conflicts),
        }
        report["conflicts"], report["claims_kept"] = conflicts, kept
        if conflicts and not dry_run:
            raise AdoptError(
                f"adopting {old} into {new} would overwrite {len(conflicts)} "
                "row(s) that cannot coexist; nothing was changed.",
                conflicts,
            )
        if rebind_by_disk or resolve_by_disk_bytes:
            report["rebound"], report["not_rebound"] = _rebind(
                mdb, plan, main_claims, registered
            )
        for name in ("runs", "file_hashes", "claims", "citations"):
            report[name] = len(plan[name])
        report["copied"] = {
            "runs": sorted(v["session_id"] for v in plan["runs"]),
            "claims": sorted(str(v["claim_id"]) for v in plan["claims"]),
            "citations": sorted(str(v["cite_key"]) for v in plan["citations"]),
        }
        if not dry_run:
            _write(plan, wdb, mdb, mscope)
            apply_rebind(mscope, report["rebound"])
    finally:
        wdb.close()
        mdb.close()
    return report


def format_adopt_report(report: dict) -> list[str]:
    """Human-readable lines: copies, claims kept, clashes and re-bindings."""
    lines = [f"  {n}: {report[n]}" for n in ("runs", "file_hashes", "claims",
                                              "citations") if n in report]  # fmt: skip
    for name, ids in (report.get("copied") or {}).items():
        lines += [f"    copied {name[:-1]}: {item}" for item in ids]
    for c in report.get("claims_kept", []):
        lines.append(f"  kept main claim {c['claim_id']} (main {c['main_session']}, "
                     f"worktree {c['worktree_session']})")  # fmt: skip
    lines += [f"  {line}" for line in format_conflicts(report.get("conflicts", []))]
    lines += [f"  {line}" for line in format_rebind(report.get("rebound", []),
                                                    report.get("not_rebound", []))]  # fmt: skip
    return lines


# EOF
