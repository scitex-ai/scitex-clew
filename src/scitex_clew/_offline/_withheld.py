#!/usr/bin/env python3
"""Withheld inputs: a real file kept private, a redacted stand-in published.

A project may publish a copy in which a sensitive input (patient recording
start dates in a config file, say) is replaced by a stand-in, while the real
file exists only on the private machine. Declaring that input WITHHELD keeps
the claim graph honest on both sides:

* the declaration records the input's path, the sha256 of the REAL content
  and a reason ("withheld for privacy (data agreement)") on every recorded
  run that read exactly those bytes;
* where the real file is present (the private machine), it is hash-checked
  as usual and nothing changes;
* where it is absent or a stand-in (the published copy), the input stands as
  declared and the run reads as an ``exception`` with that reason, so claims
  downstream read ``exception`` — never ``verified``, never failed.

Same status semantics and report as an offline step
(:mod:`scitex_clew._offline`), decided per host at verification time.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

#: ``runs.metadata`` key: list of ``{"path", "sha256", "reason", "declared_at"}``.
WITHHELD_KEY = "withheld"


def _metadata(run_info: dict | None) -> dict:
    raw = (run_info or {}).get("metadata")
    if isinstance(raw, dict):
        return raw
    try:
        meta = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return meta if isinstance(meta, dict) else {}


def withheld_entries(run_info: dict | None) -> dict[str, dict]:
    """``{resolved path: entry}`` of the inputs withheld for a run."""
    entries = _metadata(run_info).get(WITHHELD_KEY) or []
    return {e["path"]: e for e in entries if isinstance(e, dict) and e.get("path")}


def unchecked_withheld(
    run_info: dict | None, hash_cache: dict | None = None
) -> list[dict]:
    """Withheld inputs of a run whose REAL content is not here (absent or a stand-in)."""
    from .._hash import hash_file, hashes_match

    out = []
    for path, entry in withheld_entries(run_info).items():
        p = Path(path)
        if p.is_file() and hashes_match(
            entry.get("sha256"), hash_file(p, hash_cache=hash_cache)
        ):
            continue
        out.append(entry)
    return out


def withheld_reason(entries: list[dict]) -> str:
    """One line naming each withheld input and its reason."""
    return "; ".join(
        f"{Path(e['path']).name} withheld: {e.get('reason')}" for e in entries
    )


def declare_withheld(
    path: str | Path,
    reason: str,
    *,
    sha256: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Declare an input withheld: the real content stays private, a stand-in may be published.

    Run it on the private machine, where the real file is (its sha256 is then
    computed), or pass ``sha256`` of the real content.

    Parameters
    ----------
    path : str or Path
        The input as the runs read it.
    reason : str
        Why the real content is withheld, e.g. "withheld for privacy (data
        agreement)". Required.
    sha256 : str, optional
        sha256 of the REAL content (default: computed from ``path``).
    dry_run : bool
        Report the runs that would be marked; write nothing.

    Returns
    -------
    dict
        ``path``, ``sha256``, ``reason``, ``runs`` (marked: they read exactly
        those bytes), ``skipped`` (read the path with other content),
        ``dry_run``.

    Raises
    ------
    ValueError
        Empty reason, or no sha256 given and the file is absent.
    """
    from .._db import get_db
    from .._hash import hash_file, hashes_match

    reason = (reason or "").strip()
    if not reason:
        raise ValueError("a reason is required: say why the real content is withheld")
    resolved = str(Path(path).resolve())
    if sha256 is None:
        if not Path(resolved).is_file():
            raise ValueError(
                f"{path} is not here: run this where the real file is, or pass sha256"
            )
        sha256 = hash_file(resolved)
    sha256 = sha256.strip().lower()

    db = get_db()
    runs, skipped = [], []
    for sid in db.find_session_by_file(resolved, role="input"):
        recorded = db.get_file_hashes(sid, role="input").get(resolved)
        (runs if hashes_match(recorded, sha256) else skipped).append(sid)
    result = {
        "path": resolved,
        "sha256": sha256,
        "reason": reason,
        "runs": runs,
        "skipped": skipped,
        "dry_run": dry_run,
    }
    if dry_run:
        return result
    entry = {
        "path": resolved,
        "sha256": sha256,
        "reason": reason,
        "declared_at": datetime.now().isoformat(),
    }
    for sid in runs:
        current = withheld_entries(db.get_run(sid))
        current[resolved] = entry
        # merge_run_metadata extends lists: write the replaced list whole.
        _replace_withheld(db, sid, list(current.values()))
    return result


def _replace_withheld(db, session_id: str, entries: list[dict]) -> None:
    from scitex_dev.store import ANY_REVISION

    row = db._runs.get((session_id,))
    raw = row.values.get("metadata") if row is not None else None
    meta = json.loads(raw) if raw else {}
    meta[WITHHELD_KEY] = entries
    db._runs.put(
        {"session_id": session_id, "metadata": db._metadata_json(meta, default=str)},
        expected_revision=ANY_REVISION,
    )


__all__ = [
    "WITHHELD_KEY",
    "declare_withheld",
    "unchecked_withheld",
    "withheld_entries",
    "withheld_reason",
]

# EOF
