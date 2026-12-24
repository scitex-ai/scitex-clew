#!/usr/bin/env python3
"""Claim listing — list_claims, matching_rows, format_claims.

Split out of ``_register.py`` (512-line limit); ``_register`` re-exports
these names so existing imports keep resolving.
"""

from __future__ import annotations

from pathlib import Path

from .._db._paths import with_project_root
from ._model import Claim, _file_path_matches_prefix, _row_to_claim
from ._store import _open_store


@with_project_root
def list_claims(
    file_path: str | None = None,
    claim_type: str | None = None,
    status: str | None = None,
    limit: int = 100,
    *,
    include_superseded: bool = False,
    file_path_prefix: str | None = None,
) -> list[Claim]:
    """List registered claims with optional filters.

    Parameters
    ----------
    file_path : str, optional
        Filter by manuscript file path (exact match).
    claim_type : str, optional
        Filter by claim type.
    status : str, optional
        Filter by verification status.
    limit : int
        Maximum number of claims to return.
    include_superseded : bool, optional
        When False (default), excludes claims with status ``"superseded"``
        so they do not pollute the active-claim view or fail-loud gate.
        Pass True to see the full audit trail including superseded rows.
    file_path_prefix : str, optional
        Prefix-match on file_path (resolved).  Only claims whose
        ``file_path`` starts with this prefix are returned.  If both
        ``file_path`` and ``file_path_prefix`` are given, both filters
        apply (intersection).

    Returns
    -------
    list of Claim
    """
    matched = matching_rows(
        file_path,
        claim_type,
        status,
        include_superseded=include_superseded,
        file_path_prefix=file_path_prefix,
    )
    return [_row_to_claim(r) for r in matched[:limit]]


def matching_rows(
    file_path: str | None = None,
    claim_type: str | None = None,
    status: str | None = None,
    *,
    include_superseded: bool = False,
    file_path_prefix: str | None = None,
) -> list:
    """The raw store rows :func:`list_claims` returns, in its order.

    Same filters and order as ``list_claims``, without decoding every row
    into a :class:`Claim` (callers that only need ids and statuses).
    Runs in the caller's project scope.
    """
    resolved_file_path = str(Path(file_path).resolve()) if file_path else None
    resolved_prefix = None
    if file_path_prefix:
        resolved_prefix = str(Path(file_path_prefix).resolve())
        # Ensure the prefix ends with separator so /foo/bar doesn't match /foo/barbaz
        if not resolved_prefix.endswith("/"):
            resolved_prefix = resolved_prefix + "/"

    store = _open_store()
    try:
        rows = store.rows()
    finally:
        store.close()

    # Filter comparisons run against the RAW stored status (never the
    # legacy-normalized one — the old ``WHERE status = ?`` compared against
    # the raw column too, so a caller filtering status="suspect" never
    # matched a legacy "partial" row; normalization only happens when
    # building the returned Claim, via ``_row_to_claim``).
    matched = []
    for row in rows:
        v = row.values
        if resolved_file_path is not None and v["file_path"] != resolved_file_path:
            continue
        if resolved_prefix is not None and not _file_path_matches_prefix(
            v["file_path"], resolved_prefix
        ):
            continue
        if claim_type and v["claim_type"] != claim_type:
            continue
        row_status = v["status"]
        if status and row_status != status:
            continue
        if not include_superseded and not status and row_status == "superseded":
            continue
        matched.append(row)

    # ORDER BY file_path, line_number — NULL line_number sorts first
    # in ascending order, mirrored here as a (is_not_none, value) key.
    matched.sort(
        key=lambda r: (
            r.values["file_path"] or "",
            (0, 0) if r.values["line_number"] is None else (1, r.values["line_number"]),
        )
    )
    return matched


def format_claims(claims: list[Claim], verbose: bool = False) -> str:
    """Format claims list for terminal display."""
    if not claims:
        return "No claims registered."

    lines = []
    # Schema v1.3: ASCII-ish markers only — no ⊘/🔒 status glyphs.
    status_icons = {
        "registered": "○",  # ○
        "verified": "✓",  # ✓
        "mismatch": "✗",  # ✗
        "missing": "?",
        "suspect": "~",
        "superseded": "-",
    }

    for c in claims:
        icon = status_icons.get(c.status, "?")
        loc = c.location
        val = f" = {c.claim_value}" if c.claim_value else ""
        lines.append(f"  {icon} [{c.claim_type}] {loc}{val}")
        if verbose and c.source_file:
            src = Path(c.source_file).name
            lines.append(
                f"      source: {src} (session: {c.source_session or 'unknown'})"
            )

    return "\n".join(lines)


# EOF
