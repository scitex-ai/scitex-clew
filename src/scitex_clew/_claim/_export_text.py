#!/usr/bin/env python3
"""claims.json text, without re-encoding the entries that did not change.

``json.dumps(..., indent=2)`` runs Python's pure-Python encoder, which made
re-writing a 1000-claim export the dominant cost of registering one claim.
:func:`dump_document` produces the SAME bytes as
``json.dumps(payload, indent=2, default=str)`` but encodes each claim entry
once per process and reuses that text while the entry is unchanged.
:func:`remember` / :func:`recall` keep the last document this process wrote,
so an unchanged file is not read and parsed again.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

__all__ = ["dump_document", "recall", "remember"]

#: claim_id -> (entry, its indented text). Checked by equality, so an entry
#: of another project with the same id is simply re-encoded.
_ENTRY_TEXT: dict[str, tuple[dict, str]] = {}
_ENTRY_TEXT_MAX = 50_000

#: path -> (file signature, document) of the last document written there.
_LAST_WRITTEN: dict[str, tuple[tuple, dict]] = {}

_SENTINEL = "__clew_claims_entries_9f1c2b__"


def _entry_text(entry: dict) -> str:
    """``entry`` as it appears inside the indented ``claims`` list."""
    claim_id = str(entry.get("claim_id"))
    cached = _ENTRY_TEXT.get(claim_id)
    if cached is not None and cached[0] == entry:
        return cached[1]
    # JSON strings never hold a raw newline, so every "\n" is a line break.
    text = "    " + json.dumps(entry, indent=2, default=str).replace("\n", "\n    ")
    if len(_ENTRY_TEXT) >= _ENTRY_TEXT_MAX:
        _ENTRY_TEXT.clear()
    _ENTRY_TEXT[claim_id] = (entry, text)
    return text


def dump_document(payload: dict) -> str:
    """``json.dumps(payload, indent=2, default=str)``, entries cached."""
    entries = payload.get("claims")
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        return json.dumps(payload, indent=2, default=str)
    head = dict(payload)
    head["claims"] = _SENTINEL
    text = json.dumps(head, indent=2, default=str)
    if entries:
        body = "[\n" + ",\n".join(_entry_text(e) for e in entries) + "\n  ]"
    else:
        body = "[]"
    return text.replace(json.dumps(_SENTINEL), body, 1)


def _signature(path: Path) -> tuple | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_ino, st.st_size, st.st_mtime_ns)


def remember(path: Path, payload: dict) -> None:
    """Record ``payload`` as what ``path`` now holds (after writing it)."""
    signature = _signature(path)
    if signature is not None:
        _LAST_WRITTEN[str(path)] = (signature, payload)


def recall(path: Path) -> dict | None:
    """The document this process last wrote to ``path``, if still on disk.

    None when the file was replaced or changed since (another process, an
    editor), so the caller reads it again.
    """
    known = _LAST_WRITTEN.get(str(path))
    if known is None or known[0] != _signature(path):
        return None
    return known[1]


def write_atomic(path: Path, text: str, read_only: bool) -> None:
    """Write ``text`` to ``path`` in one step (temp file, then rename).

    Readers never see a half-written file, and the read-only bit of the old
    file does not block the replacement.
    """
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(text)
        if read_only:
            try:
                tmp.chmod(0o444)
            except OSError:
                # Best-effort — on filesystems that don't support unix
                # perms (e.g. some Windows mounts) this is a no-op.
                pass
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


# EOF
