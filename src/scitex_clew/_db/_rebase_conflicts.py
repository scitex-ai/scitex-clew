#!/usr/bin/env python3
"""What a rebase or an adoption must refuse, and how a claim is re-bound.

HISTORY IS NOT A CONFLICT
-------------------------
One output path recorded by several runs with different bytes is ordinary
re-recording history: each run wrote the file once, and every one of those
rows is provenance. Moving or copying rows next to that history adds to it.
Verify and registration already pick a producer by content (the run whose
recorded hash is the bytes in question), never "whoever wrote last".

So the only thing refused is an IDENTITY CLASH: a row whose identity —
``(session_id, file_path, role)`` for a file hash — already exists at the
target with a DIFFERENT hash. Writing it would overwrite one session's
recorded bytes with another's, which cannot be told apart afterwards.

NOTHING IS DELETED OR HIDDEN
----------------------------
No rebase or adoption hides a provenance row. The only resolution offered is
re-binding a CLAIM: each claim resting on a touched path is bound to the run
whose recorded output hash is the bytes now on disk (the newest such run),
and every change is listed. A claim whose bytes no run recorded is left as it
is and listed as not re-bound. Claim binding stays the registrar's call
unless re-binding is asked for explicitly.

A VALUE BELONGS TO ITS BYTES
----------------------------
A claim's value was registered for the bytes it was bound to. Re-binding to
other bytes takes the value registered for those bytes (an adoption knows it:
the worktree's own claim). When nobody registered one, the old value stays and
the change says so; registering the claim again settles it.
"""

from __future__ import annotations

import os

from .._core._times import shown
from .._hash import hash_file, hashes_match
from ._order import choose_newest, say_uncertain
from ._relocate import relocated

__all__ = [
    "RebaseConflictError",
    "apply_rebind",
    "find_conflicts",
    "format_conflicts",
    "format_rebind",
    "plan_rebind",
]

#: The two sides of a clash: the row being written, the row already there.
FROM, TO = "from", "to"


class RebaseConflictError(ValueError):
    """Rows would clash on identity; ``conflicts`` lists them."""

    def __init__(self, message: str, conflicts: list[dict]):
        super().__init__(message)
        self.conflicts = conflicts


def side(name: str, values) -> dict:
    """One side of a clash: its session, timestamp and recorded hash."""
    return {
        "side": name,
        "session_id": values.get("session_id"),
        "recorded_at": values.get("recorded_at") or values.get("started_at"),
        "hash": values.get("hash"),
    }


def find_conflicts(db, old: str, new: str) -> list[dict]:
    """File-hash rows whose re-keyed identity exists at ``new`` with other bytes."""
    rows = [r.values for r in db._file_hashes.rows()]
    index = {(v.get("session_id"), v.get("file_path"), v.get("role")): v for v in rows}
    conflicts = []
    for values in rows:
        target = relocated(values.get("file_path"), old, new)
        if target is None:
            continue
        have = index.get((values.get("session_id"), target, values.get("role")))
        if have is not None and not hashes_match(have.get("hash"), values.get("hash")):
            conflicts.append(
                {
                    "kind": "file_hash",
                    "key": target,
                    "role": values.get("role"),
                    "sides": [side(FROM, values), side(TO, have)],
                }
            )
    return sorted(conflicts, key=lambda c: (c["key"], str(c["sides"][0]["session_id"])))


def _disk_hash(path: str | None) -> str | None:
    try:
        return hash_file(path) if path and os.path.isfile(path) else None
    except OSError:
        return None


def _value_for(claim: dict, disk: str, registered: dict[str, dict]):
    """``(known, value)`` registered under this claim's id for the bytes ``disk``."""
    if hashes_match(claim.get("source_hash"), disk):
        # The same bytes, under another run: the claim's own value is for them.
        return True, claim.get("claim_value")
    other = registered.get(claim.get("claim_id"))
    if (
        other is not None
        and other.get("source_file") == claim.get("source_file")
        and hashes_match(other.get("source_hash"), disk)
    ):
        return True, other.get("claim_value")
    return False, claim.get("claim_value")


def plan_rebind(
    claims: list[dict],
    producers: dict[str, list[dict]],
    registered: dict[str, dict] | None = None,
):
    """Which claims to bind to the run that recorded the bytes on disk.

    ``claims``: claim values with their FINAL ``source_file``; ``producers``:
    ``{path: [output row values]}`` as they will be after the operation.
    Only claims whose ``source_file`` is a key of ``producers`` are looked at.
    ``registered``: ``{claim_id: claim values}`` of another registration of the
    same claims (the adopted worktree's), whose value is taken when it was made
    for the bytes on disk.
    Returns ``(changes, not_rebound)``: each change ``{"claim_id", "path",
    "from_session", "to_session", "from_hash", "to_hash", "from_value",
    "to_value", "value_known"}`` (``value_known`` False: no value was registered
    for these bytes, the old one stays); each not-rebound entry ``{"claim_id",
    "path", "reason"}``.
    """
    changes, not_rebound = [], []
    for claim in claims:
        path = claim.get("source_file")
        rows = producers.get(path)
        if not rows:
            continue
        disk = _disk_hash(path)
        matching = [r for r in rows if disk and hashes_match(r.get("hash"), disk)]
        if not matching:
            reason = "file missing" if not disk else "no run recorded the bytes on disk"
            not_rebound.append({"claim_id": claim.get("claim_id"), "path": path,
                                "reason": reason})  # fmt: skip
            continue
        bound = claim.get("source_session")
        if bound in {r.get("session_id") for r in matching} and hashes_match(
            claim.get("source_hash"), disk
        ):
            continue
        choice = choose_newest(matching)
        say_uncertain(None, path, choice)
        known, value = _value_for(claim, disk, registered or {})
        changes.append(
            {
                "claim_id": claim.get("claim_id"),
                "path": path,
                "from_session": bound,
                "to_session": choice.session_id,
                "from_hash": claim.get("source_hash"),
                "to_hash": disk,
                "from_value": claim.get("claim_value"),
                "to_value": value,
                "value_known": known,
            }
        )
    return changes, not_rebound


def apply_rebind(scope: str, changes: list[dict]) -> None:
    """Write each change's run, hash and value to its claim."""
    if not changes:
        return
    from scitex_dev.store import ANY_REVISION

    from .._claim._store import _new_store

    store = _new_store(project=scope)
    try:
        with store.batch():
            for change in changes:
                store.put(
                    {
                        "claim_id": change["claim_id"],
                        "source_session": change["to_session"],
                        "source_hash": change["to_hash"],
                        "claim_value": change["to_value"],
                    },
                    expected_revision=ANY_REVISION,
                )
    finally:
        store.close()


def format_conflicts(conflicts: list[dict]) -> list[str]:
    """Human-readable lines: each clash and both of its sides."""
    lines = []
    for c in conflicts:
        role = f" ({c['role']})" if c.get("role") else ""
        lines.append(f"CONFLICT {c['kind']} {c['key']}{role}")
        for s in c["sides"]:
            lines.append(f"  [{s['side']}] session {s['session_id']} at "
                         f"{shown(s['recorded_at'])} hash {s['hash']}")  # fmt: skip
    return lines


def _value_note(change: dict) -> str:
    old, new = change.get("from_value"), change.get("to_value")
    if not change.get("value_known", True):
        return (f"; VALUE NOT UPDATED: {old!r} was registered for other bytes, "
                "register the claim again")  # fmt: skip
    return "" if old == new else f"; value {old!r} -> {new!r}"


def format_rebind(changes: list[dict], not_rebound: list[dict]) -> list[str]:
    """Human-readable lines: every claim re-bound and every one left as is."""
    lines = [f"REBOUND claim {c['claim_id']}: {c['from_session']} -> "
             f"{c['to_session']} ({c['path']}){_value_note(c)}"
             for c in changes]  # fmt: skip
    lines += [f"NOT REBOUND claim {c['claim_id']}: {c['reason']} ({c['path']})"
              for c in not_rebound]  # fmt: skip
    return lines


# EOF
