#!/usr/bin/env python3
"""Incremental claims.json update — re-enrich only the claims that changed.

A full export (:func:`~scitex_clew.export_claims_json`) walks the lineage of
EVERY stored claim. Running it after each registration made registering a
manuscript's claims quadratic in their number. :func:`refresh_claims_json`
re-enriches only the changed claims and keeps every other entry from the
current file, so one registration costs the same whatever the project size.
The full rebuild stays the reference: whenever the current file cannot be
trusted to match the store apart from the changed claims, it is used instead.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

from ._export import (
    EXPORT_LIMIT,
    SCHEMA_VERSION,
    EnrichContext,
    _ensure_runtime_gitignore,
    build_payload,
    citations,
    enrich_claim,
    export_claims_json,
    package_version,
    resolve_export_path,
    write_payload,
)

__all__ = ["auto_export_mode", "refresh_claims_json"]


def auto_export_mode() -> str:
    """``SCITEX_CLEW_AUTO_EXPORT_CLAIMS``: ``off``, ``full`` or ``incremental``.

    ``0`` turns the automatic export off, ``full`` rebuilds the whole file
    after every change (the behaviour before incremental updates), anything
    else (default) updates only the changed claims.
    """
    import os

    value = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", "1").strip().lower()
    if value == "0":
        return "off"
    if value == "full":
        return "full"
    return "incremental"


def refresh_claims_json(claim_ids: Iterable[str]) -> Path:
    """Bring the default claims.json up to date after ``claim_ids`` changed.

    Only the named claims are re-enriched (status, lineage flags, paths);
    every other entry is kept from the current file. Falls back to the full
    rebuild when the file cannot be trusted to match the store apart from
    these claims: no file yet, another schema or clew version, claims added
    or removed behind its back (e.g. while
    ``SCITEX_CLEW_AUTO_EXPORT_CLAIMS=0``), or an exception node in a changed
    claim's chain (the top-level ``exceptions`` list is deduplicated across
    claims). Removed or superseded ids are dropped from the file.

    Returns
    -------
    Path
        The path written (absolute).
    """
    from ._model import _LEGACY_STATUS_MAP, _row_to_claim
    from ._register import matching_rows

    path, runtime_default = resolve_export_path(None)
    changed = {str(cid) for cid in claim_ids}
    current = _read_current(path)
    if current is None:
        return export_claims_json()

    rows = matching_rows()
    if len(rows) >= EXPORT_LIMIT:
        return export_claims_json()
    store_ids = [row.values["claim_id"] for row in rows]
    old = {entry.get("claim_id"): entry for entry in current["claims"]}
    if len(old) != len(current["claims"]):
        return export_claims_json()
    if set(store_ids) - changed != set(old) - changed:
        return export_claims_json()
    if any(old[cid].get("chain_has_exception") for cid in changed if cid in old):
        return export_claims_json()

    context = EnrichContext.load()
    fresh = {}
    for row in rows:
        if row.values["claim_id"] not in changed:
            continue
        entry, exception_pairs = enrich_claim(_row_to_claim(row), context)
        if exception_pairs or entry["chain_has_exception"]:
            return export_claims_json()
        fresh[entry["claim_id"]] = entry

    enriched = [fresh.get(cid) or old[cid] for cid in store_ids]
    statuses = [
        _LEGACY_STATUS_MAP.get(row.values["status"], row.values["status"])
        for row in rows
    ]
    exception_pairs = {
        item["session_id"]: item["reason"] for item in current.get("exceptions") or []
    }
    payload = build_payload(
        statuses, enriched, exception_pairs, citations(context.root)
    )
    if runtime_default:
        _ensure_runtime_gitignore(path.parent)
    write_payload(path, payload, read_only=True)
    return path


def _read_current(path: Path) -> dict | None:
    """The existing export when it can be updated in place, else None."""
    from ._export_text import recall

    current = recall(path)
    if current is None:
        try:
            current = json.loads(path.read_text())
        except (OSError, ValueError):
            return None
    if not isinstance(current, dict) or not isinstance(current.get("claims"), list):
        return None
    if current.get("schema_version") != SCHEMA_VERSION:
        return None
    if (current.get("attestation") or {}).get("version") != package_version():
        return None
    return current


# EOF
