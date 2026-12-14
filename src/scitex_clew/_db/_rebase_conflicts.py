#!/usr/bin/env python3
"""Rows that a rebase would make collide — found before anything is written.

THE PROBLEM
-----------
``clew store rebase --from OLD --to NEW`` re-keys every record under ``OLD``
onto ``NEW``. When ``NEW`` already holds records of its own — the original
checkout of a copy that was re-run, or a worktree re-recording what its parent
recorded earlier — the moved rows land on paths that are already recorded.
A ``file_hashes`` row's identity includes its path, so the moved output and
the one already there are now two producers of ONE file with different bytes,
and which one a claim resolves to depends on which was written last. Nothing
said so: a rebase that silently picked the older run left 179 of 254 claims
of a real project failing verify.

THE RULE
--------
A conflict is a target path whose recorded OUTPUT rows would come from both
sides — moved from ``OLD`` and already at ``NEW`` — with at least one pair of
different hashes. (Inputs are not conflicts: two runs reading one file at
different times is history, not ambiguity. Rows of one side that differ among
themselves are that side's own history.) Claims and citations are keyed by
id, not path, so a rebase cannot create a second row for either; a claim is
listed under the conflict of the file it rests on.

* By default a rebase with conflicts is refused and nothing is written; the
  error carries the list (each path, the claims resting on it, and every
  row's session, timestamp and recorded hash). ``dry_run`` reports it too.
* ``resolve_by_disk`` keeps, per conflict, the side whose recorded hash is
  the bytes now on disk at the target, hides the other side's rows (a Store
  never deletes) and re-binds a claim bound to a hidden session to the kept
  one. A conflict where neither side, or both sides, recorded the bytes on
  disk is refused: the disk does not decide it.
"""

from __future__ import annotations

import os

from .._hash import hash_file, hashes_match
from ._relocate import relocated

__all__ = [
    "RebaseConflictError",
    "find_conflicts",
    "format_conflicts",
    "hide_dropped",
    "plan_conflicts",
    "rebind_claims",
    "resolve_by_disk",
]

#: The two sides of a conflict: rows moved from --from, rows already at --to.
FROM, TO = "from", "to"


class RebaseConflictError(ValueError):
    """A rebase would make rows collide; ``conflicts`` lists them."""

    def __init__(self, message: str, conflicts: list[dict]):
        super().__init__(message)
        self.conflicts = conflicts


def _row(values, side: str) -> dict:
    return {
        "side": side,
        "session_id": values.get("session_id"),
        "recorded_at": values.get("recorded_at"),
        "hash": values.get("hash"),
        "file_path": values.get("file_path"),
        "role": values.get("role"),
    }


def _disk_hash(path: str) -> str | None:
    try:
        return hash_file(path) if os.path.isfile(path) else None
    except OSError:
        return None


def find_conflicts(db, claims: list, old: str, new: str) -> list[dict]:
    """The conflicts re-keying ``old`` onto ``new`` would create (see module doc).

    ``db`` is the project's ``VerificationDB``; ``claims`` its claim rows'
    values (dicts). Each conflict: ``{"path", "disk_hash", "rows", "claims"}``
    with ``rows`` = every output row of both sides at ``path`` and ``claims``
    = ``[{"claim_id", "source_session", "source_hash"}]`` resting on it.
    """
    by_target: dict[str, dict[str, list[dict]]] = {}
    outputs = [r.values for r in db._file_hashes.rows()]
    outputs = [v for v in outputs if v.get("role") == "output"]
    for values in outputs:
        target = relocated(values.get("file_path"), old, new)
        if target is not None:
            by_target.setdefault(target, {FROM: [], TO: []})[FROM].append(
                _row(values, FROM)
            )
    for values in outputs:
        sides = by_target.get(values.get("file_path"))
        if sides is not None and relocated(values.get("file_path"), old, old) is None:
            sides[TO].append(_row(values, TO))
    conflicts = []
    for target, sides in sorted(by_target.items()):
        if not any(
            not hashes_match(a["hash"], b["hash"])
            for a in sides[FROM]
            for b in sides[TO]
        ):
            continue
        resting = []
        for c in claims:
            source = c.get("source_file")
            if (relocated(source, old, new) or source) == target:
                resting.append(
                    {
                        "claim_id": c.get("claim_id"),
                        "source_session": c.get("source_session"),
                        "source_hash": c.get("source_hash"),
                    }
                )
        conflicts.append(
            {
                "path": target,
                "disk_hash": _disk_hash(target),
                "rows": sides[FROM] + sides[TO],
                "claims": sorted(resting, key=lambda c: str(c["claim_id"])),
            }
        )
    return conflicts


def resolve_by_disk(conflicts: list[dict]) -> list[dict]:
    """Decide each conflict by the bytes on disk; mark rows ``kept``/``dropped``.

    Adds to each conflict ``kept_side`` and, per row, ``kept`` (bool); per
    claim, ``rebind_to`` (the kept session, or None when it already rests on
    one). Raises :class:`RebaseConflictError` listing every conflict the disk
    does not decide (no side, or both sides, recorded the current bytes; or
    the file cannot be read).
    """
    undecided = []
    for conflict in conflicts:
        disk = conflict["disk_hash"]
        matching = {
            row["side"]
            for row in conflict["rows"]
            if disk and hashes_match(row["hash"], disk)
        }
        if len(matching) != 1:
            conflict["undecided"] = (
                "the file is missing or unreadable"
                if not disk
                else ("neither side" if not matching else "both sides")
                + " recorded the bytes on disk"
            )
            undecided.append(conflict)
            continue
        (side,) = matching
        conflict["kept_side"] = side
        kept_sessions = []
        for row in conflict["rows"]:
            row["kept"] = row["side"] == side and hashes_match(row["hash"], disk)
            if row["kept"]:
                kept_sessions.append(row)
        newest = max(kept_sessions, key=lambda r: str(r["recorded_at"] or ""))
        kept_ids = {r["session_id"] for r in kept_sessions}
        for claim in conflict["claims"]:
            claim["rebind_to"] = (
                None if claim["source_session"] in kept_ids else newest["session_id"]
            )
            claim["rebind_hash"] = disk
    if undecided:
        raise RebaseConflictError(
            f"{len(undecided)} conflict(s) cannot be decided by the bytes on "
            "disk; nothing was changed",
            undecided,
        )
    return conflicts


def format_conflicts(conflicts: list[dict]) -> list[str]:
    """Human-readable lines: each path, its claims and every row on it."""
    lines = []
    for conflict in conflicts:
        lines.append(f"CONFLICT {conflict['path']}")
        if conflict.get("undecided"):
            lines.append(f"  undecided: {conflict['undecided']}")
        disk = conflict.get("disk_hash") or "-"
        lines.append(f"  on disk: {disk}")
        ids = ", ".join(str(c["claim_id"]) for c in conflict["claims"]) or "-"
        lines.append(f"  claims: {ids}")
        for row in conflict["rows"]:
            mark = {True: " kept", False: " DROPPED"}.get(row.get("kept"), "")
            lines.append(
                f"  [{row['side']}]{mark} session {row['session_id']} "
                f"at {row['recorded_at']} hash {row['hash']}"
            )
    return lines


def _claim_values(scope: str) -> list[dict]:
    from .._claim._store import _new_store

    store = _new_store(project=scope)
    try:
        return [dict(row.values) for row in store.rows()]
    finally:
        store.close()


def plan_conflicts(db, scope, old, new, dry_run: bool, by_disk: bool) -> list[dict]:
    """Find the conflicts; refuse (raise) unless dry-run or decided by disk."""
    conflicts = find_conflicts(db, _claim_values(scope), old, new)
    if not conflicts:
        return conflicts
    if not by_disk:
        if dry_run:
            return conflicts
        raise RebaseConflictError(
            f"rebasing {old} onto {new} would give {len(conflicts)} file(s) two "
            "recorded producers with different bytes; nothing was changed. "
            "Rerun with --resolve-by-disk to keep the rows that recorded the "
            "bytes now on disk.\n" + "\n".join(format_conflicts(conflicts)),
            conflicts,
        )
    try:
        return resolve_by_disk(conflicts)
    except RebaseConflictError as exc:
        if dry_run:
            return conflicts
        raise RebaseConflictError(
            f"{exc}\n" + "\n".join(format_conflicts(exc.conflicts)), exc.conflicts
        ) from None


def hide_dropped(db, conflicts: list[dict], old: str, new: str) -> list[dict]:
    """Hide every dropped row before the move (a Store never deletes).

    A dropped row already at the target under the same key as a kept moved
    row is not hidden: the move overwrites it.
    """
    from scitex_dev.store import ANY_REVISION

    dropped = []
    with db._file_hashes.batch():
        for conflict in conflicts:
            kept_keys = {
                (r["session_id"], relocated(r["file_path"], old, new), r["role"])
                for r in conflict["rows"]
                if r.get("kept")
            }
            for row in conflict["rows"]:
                if row.get("kept") is not False:
                    continue
                key = (row["session_id"], row["file_path"], row["role"])
                if key not in kept_keys:
                    db._file_hashes.hide(key, expected_revision=ANY_REVISION)
                dropped.append(row)
    return dropped


def rebind_claims(scope: str, conflicts: list[dict], dry_run: bool) -> list[dict]:
    """Bind each claim that rested on a dropped session to the kept one."""
    rebound = [
        claim
        for conflict in conflicts
        for claim in conflict["claims"]
        if claim.get("rebind_to")
    ]
    if dry_run or not rebound:
        return rebound
    from scitex_dev.store import ANY_REVISION

    from .._claim._store import _new_store

    store = _new_store(project=scope)
    try:
        with store.batch():
            for claim in rebound:
                store.put(
                    {
                        "claim_id": claim["claim_id"],
                        "source_session": claim["rebind_to"],
                        "source_hash": claim["rebind_hash"],
                    },
                    expected_revision=ANY_REVISION,
                )
    finally:
        store.close()
    return rebound


# EOF
