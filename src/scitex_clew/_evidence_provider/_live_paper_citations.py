#!/usr/bin/env python3
"""The bundle's ``citation-verification.json``, derived from clew's citation claims.

A Live Paper reader shows citations twice: the Citations tab and its count
(``claims.json`` ``citations``) and the marks on the PDF's bibliography
(``citation-verification.json``). Both used to come from different checkers
(clew's citation claims vs the compile's own sidecar), so one reader could
call a reference verified in the tab and unverified on the page. When the
bundle carries citation claims, this module writes the PDF sidecar FROM
them, so both views read one verdict per key. Without citation claims the
compile's sidecar is carried unchanged (see ``_live_paper_bundle``).

Contract: ``scitex-live-paper/citation-verification/v1`` (status
``verified`` / ``exception`` / ``unverified`` / ``unknown``; ``match`` says
how the verdict was reached).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

__all__ = ["CITATION_SCHEMA", "citation_verification", "write_citation_verification"]

CITATION_SCHEMA = "scitex-live-paper/citation-verification/v1"

#: Clew check outcome -> (v1 status, v1 match).
_OUTCOME_CONTRACT: dict[str, tuple[str, str]] = {
    "matched": ("verified", "doi"),
    "manual": ("exception", "manual"),
    "no_doi": ("unverified", "unchecked"),
    "unchecked": ("unverified", "unchecked"),
    "incomplete": ("unverified", "unchecked"),
    "unresolved": ("unverified", "unresolved"),
    "mismatch": ("unverified", "unresolved"),
    "changed": ("unverified", "unchecked"),
    "missing": ("unknown", "not_in_bib"),
}
#: Reader state -> v1 status, for an entry whose outcome is not known here.
_STATE_STATUS = {"verified": "verified", "exception": "exception"}


def _entry(claim: dict) -> dict:
    """One citation claim (``claims.json`` ``citations`` item) as a v1 verdict."""
    outcome = claim.get("outcome")
    status, match = _OUTCOME_CONTRACT.get(
        outcome, (_STATE_STATUS.get(claim.get("status"), "unknown"), "unchecked")
    )
    check = claim.get("check") if isinstance(claim.get("check"), dict) else {}
    out = {"status": status, "match": match}
    for name, value in (
        ("doi", claim.get("doi")),
        ("link", claim.get("link")),
        ("reason", claim.get("reason")),
        ("resolver_source", check.get("resolver")),
        ("claim_id", claim.get("claim_id")),
        ("provenance", f"scitex-clew citation claim (outcome: {outcome})"),
    ):
        if isinstance(value, str) and value:
            out[name] = value
    return out


def citation_verification(citations: list, pdf_sha256: str) -> dict:
    """The v1 payload for a bundled PDF from its citation claims."""
    from .. import __version__

    verdicts = {}
    stamps = []
    for claim in citations:
        if not isinstance(claim, dict) or claim.get("claim_type") != "citation":
            continue
        key = claim.get("cite_key") or claim.get("claim_id")
        if isinstance(key, str) and key:
            verdicts[key] = _entry(claim)
            check = claim.get("check") if isinstance(claim.get("check"), dict) else {}
            if isinstance(check.get("checked_at"), str):
                stamps.append(check["checked_at"])
    payload = {
        "schema": CITATION_SCHEMA,
        "pdf": "manuscript.pdf",
        "pdf_sha256": pdf_sha256,
        "checker": {"name": "scitex-clew", "version": __version__, "state": "checked"},
        "citations": dict(sorted(verdicts.items())),
    }
    if stamps:
        payload["checked_at"] = max(stamps)
    return payload


def write_citation_verification(staging: Path, manuscript_name: str) -> bool:
    """Write ``citation-verification.json`` from the staged ``claims.json``.

    Returns False (writing nothing) for a non-PDF manuscript or a bundle
    without citation claims.
    """
    from ._live_paper_bundle import CITATION_VERIFICATION_FILE, CLAIMS_FILE

    pdf = staging / manuscript_name
    if pdf.suffix.lower() != ".pdf":
        return False
    exported = json.loads((staging / CLAIMS_FILE).read_text(encoding="utf-8"))
    citations = exported.get("citations") if isinstance(exported, dict) else None
    if not isinstance(citations, list) or not citations:
        return False
    payload = citation_verification(
        citations, hashlib.sha256(pdf.read_bytes()).hexdigest()
    )
    if not payload["citations"]:
        return False
    (staging / CITATION_VERIFICATION_FILE).write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return True


# EOF
