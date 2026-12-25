#!/usr/bin/env python3
"""Provenance gaps: saves that clew observed but could not record.

WHY
---
The io hooks must never block or break the save they observe, so when the
store cannot be opened they fail OPEN (see ``_observers._store_ready``). That
must not turn into a silent gap: a claim on such an output must never verify
as if its record existed. Each skipped save is appended to a local,
store-independent ledger with the file's content hash at save time.
``verify_claim`` consults the ledger and reports a claim whose source still
has exactly that content as UNVERIFIED (both modes) until a later recorded
save of the same path resolves the gap.

WHERE
-----
``<clew user root>/provenance_gaps/<machine>.jsonl``: append-only JSON lines,
one ``{"event": "gap"|"resolved", "path", "hash", "at", "reason", "session_id"}``
per line. It lives beside, not inside, the journal directory, so journal
recovery never mistakes it for a session journal. Override the directory with
``SCITEX_CLEW_GAPS_DIR`` (tests do).

IO
--
- Reads: the ledger files; the saved file (to hash it).
- Writes: one appended line per skipped or resolving save. Never the store.
"""

from __future__ import annotations

import json
import os
import socket
from pathlib import Path
from typing import Any

from .._core._times import local_stamp, now_iso

GAPS_DIR_ENV = "SCITEX_CLEW_GAPS_DIR"

__all__ = ["GAPS_DIR_ENV", "gap_for", "gaps_dir", "record_gap", "resolve_gap"]


def gaps_dir() -> Path:
    """The ledger directory (``SCITEX_CLEW_GAPS_DIR`` or the clew user root)."""
    override = os.environ.get(GAPS_DIR_ENV)
    if override:
        return Path(override).expanduser()
    from .._core._config import _user_root

    return _user_root() / "provenance_gaps"


def _ledger() -> Path:
    try:
        machine = socket.gethostname() or "localhost"
    except OSError:
        machine = "localhost"
    return gaps_dir() / f"{machine}.jsonl"


def _append(event: dict[str, Any]) -> None:
    path = _ledger()
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(event, sort_keys=True) + "\n"
    # O_APPEND: concurrent writers interleave whole lines, never bytes.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, line.encode("utf-8"))
    finally:
        os.close(fd)


def _key(path: Any) -> str:
    return str(Path(path).expanduser().resolve())


def record_gap(path: Any, reason: str, session_id: str | None) -> None:
    """Record that ``path`` was saved but its provenance was NOT recorded."""
    from .._hash import hash_file

    target = Path(path)
    digest = hash_file(target) if target.is_file() else None
    _append(
        {
            "event": "gap",
            "path": _key(target),
            "hash": digest,
            "at": local_stamp(),
            "at_utc": now_iso(),
            "reason": reason,
            "session_id": session_id or "",
        }
    )


def resolve_gap(path: Any) -> None:
    """A later save of ``path`` WAS recorded: its earlier gap no longer applies."""
    if gap_for(path) is None:
        return
    _append({"event": "resolved", "path": _key(path), "at": local_stamp()})


#: (directory, ledger signatures) -> {path: latest event}. The ledgers only
#: grow (O_APPEND), so a changed size or mtime means "parse again".
_INDEX: tuple[tuple, dict[str, dict[str, Any]]] | None = None


def _latest_events() -> dict[str, dict[str, Any]]:
    """``{path: latest event}`` over every ledger, re-parsed only on change.

    ``verify_all_claims`` asks once per claim; re-reading and re-parsing the
    whole ledger each time made verifying a 900-claim manuscript take most of
    a minute in this function alone.
    """
    global _INDEX
    directory = gaps_dir()
    if not directory.is_dir():
        return {}
    signature = []
    for ledger in sorted(directory.glob("*.jsonl")):
        try:
            stat = ledger.stat()
        except OSError:
            continue
        signature.append((str(ledger), stat.st_size, stat.st_mtime_ns))
    key = (str(directory), tuple(signature))
    if _INDEX is not None and _INDEX[0] == key:
        return _INDEX[1]
    latest: dict[str, dict[str, Any]] = {}
    for ledger, _, _ in signature:
        try:
            lines = Path(ledger).read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for raw in lines:
            try:
                event = json.loads(raw)
            except ValueError:
                continue
            if isinstance(event, dict) and isinstance(event.get("path"), str):
                latest[event["path"]] = event
    _INDEX = (key, latest)
    return latest


def gap_for(path: Any, current_hash: str | None = None) -> dict[str, Any] | None:
    """The open gap for ``path`` (matching ``current_hash`` when given), else None.

    The latest event per path wins: a ``resolved`` after a ``gap`` closes it.
    With ``current_hash``, a gap recorded for DIFFERENT content does not apply
    (the file was rewritten since; ordinary hash/lineage checks govern it).
    """
    latest = _latest_events().get(_key(path))
    if latest is None or latest.get("event") != "gap":
        return None
    if current_hash is not None and latest.get("hash") not in (None, current_hash):
        return None
    return latest


# EOF
