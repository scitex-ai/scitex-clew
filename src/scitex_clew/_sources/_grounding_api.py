#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Per-claim grounding verdict — thin public wrapper around ``is_grounded``.

``is_grounded`` (see :mod:`._gate`) is the pure, reusable chain-walk primitive
behind the aggregate verify/export gate: it collapses a claim's provenance
status to a single bool. That is exactly right for ``verify_all_claims``
(which only needs a pass/fail bit to decide an exit code), but WRONG for a
live inline editor (scitex-writer's SSOT paper editor) that needs to tell a
human apart:

* "nothing registered yet" (amber, fine — compose-phase convenience) from
* "a manifest exists and this claim fails it" (red, a real problem)

Collapsing those two into the same ``False`` would misreport a claim's
actual provenance status — the exact bug class this whole feature exists to
prevent. :func:`is_claim_grounded` is the richer, per-claim verdict: the SAME
``grounded`` bool (guaranteed to agree with :func:`~._gate.is_grounded`
bit-for-bit on the same claim/manifest/db whenever a manifest is present —
see the HARD invariant tested in
``tests/scitex_clew/_sources/test__grounding_api.py``), plus a precise
``reason`` + actionable ``fix_hint`` + the matched anchor (if any).

Locked design: agreed with scitex-writer + scitex-dev on 2026-07-08
(scitex-writer ADR 0001 §4 "Inline engine", status Accepted). Tracked by
scitex-todo card ``clew-per-claim-grounding-api``.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Optional

from .._claim._model import _ensure_claims_table, _resolve_claim
from .._db import get_db
from .._db._paths import project_root
from ._every_start import unlisted_settings
from ._gate import (
    _hash_consistent,
    collect_chain_files,
    is_grounded,
    unsourced_message,
)
from ._manifest import SourcesManifest, _resolve_sources_tier3, load_sources_manifest

# ---------------------------------------------------------------------------
# Reason enum — a stable, importable constant. A plain tuple (mirrors
# ``scitex_clew._claim.CLAIM_TYPES``, not an ``Enum`` class like ``Severity``
# — the reason is a descriptive classification field, not a config-coerced
# value). Downstream consumers (scitex-dev's future ``provenance_verdict``)
# should import this rather than hardcode the strings.
# ---------------------------------------------------------------------------
GROUNDING_REASONS = (
    "grounded",
    "no_chain_match",
    "no_manifest",
    "manifest_untrusted",
    "claim_not_found",
)

_FIX_HINTS: Dict[str, str] = {
    "grounded": "",
    "no_chain_match": (
        "its chain starts from no registered source (the check names the file)"
    ),
    "no_manifest": (
        "no sources manifest found under this workdir — provenance gate is "
        "inactive (compose-phase convenience, not an error)"
    ),
    "manifest_untrusted": (
        "sources manifest exists but failed signature/trust verification — "
        "re-sign it (clew sign) or check for tampering"
    ),
    "claim_not_found": (
        "no claim matches this location — check the claim_id or file:line"
    ),
}


def _verdict(
    *,
    grounded: bool,
    claim_id: str,
    matched_source: Optional[Dict[str, str]],
    reason: str,
    fix_hint: Optional[str] = None,
) -> Dict:
    """Build the canonical ``GroundingVerdict`` dict."""
    return {
        "grounded": grounded,
        "claim_id": claim_id,
        "matched_source": matched_source,
        "reason": reason,
        "fix_hint": fix_hint or _FIX_HINTS[reason],
    }


def _resolve_sources_path_for_workdir(root: Path) -> Path:
    """Resolve the sources manifest path for an explicit ``root`` (not cwd).

    Mirrors :func:`scitex_clew._sources._manifest.resolve_sources_path`'s
    tier2/tier3 precedence exactly, reusing the SAME tier-3 helper
    (:func:`~scitex_clew._sources._manifest._resolve_sources_tier3`) with
    ``root`` instead of a cwd-derived project root.
    """
    env_path = os.environ.get("SCITEX_CLEW_SOURCES")
    if env_path:
        return Path(env_path)
    path, _label = _resolve_sources_tier3(root / ".scitex" / "clew")
    return path


def _find_matched_entry(claim, manifest: SourcesManifest, db):
    """Return the first VALID manifest entry that grounds ``claim`` (else ``None``).

    Mirrors :func:`~._gate.is_grounded`'s own chain-walk EXACTLY (same
    ``collect_chain_files`` candidates, same ``anchor_paths``, same
    ``_hash_consistent`` comparison) so the returned entry is always the one
    ``is_grounded`` itself would have matched — never a second, drifting
    implementation of the walk.
    """
    anchor_paths = manifest.anchor_paths()
    if not anchor_paths:
        return None
    for abspath, fhash in collect_chain_files(claim, db):
        if abspath in anchor_paths:
            for entry in manifest.valid_entries:
                if str(entry.abspath) == abspath and _hash_consistent(
                    fhash, entry.sha256
                ):
                    return entry
    return None


def is_claim_grounded(claim_location: str, *, workdir: str = ".") -> Dict:
    """Per-claim grounding verdict for a live inline editor.

    Resolves ``claim_location`` (a bare ``claim_id`` OR a ``file.tex:L42``
    location — reusing :func:`scitex_clew._claim._model._resolve_claim`, the
    SAME resolution ``verify_claim`` uses) against the clew DB + registered-
    source manifest found under ``workdir``, and returns a richer verdict
    than :func:`~._gate.is_grounded`'s bare bool.

    This function OWNS opening the sources manifest and the clew DB
    internally (via ``workdir``) — callers must never construct a
    ``SourcesManifest`` or a DB handle directly.

    Parameters
    ----------
    claim_location : str
        A claim_id or a ``file.tex:L42``-style location.
    workdir : str, optional
        Directory the clew DB + sources manifest are resolved under
        (default ``"."`` — the current working directory, byte-identical to
        every other clew call that resolves implicitly from cwd since
        ``Path(".").resolve()`` is the cwd).

    Returns
    -------
    dict
        The ``GroundingVerdict``::

            {
                "grounded": bool,        # see Notes — never disagrees with
                                         # the aggregate gate
                "claim_id": str,
                "matched_source": {"path": str, "sha256": str} | None,
                "reason": str,           # one of GROUNDING_REASONS
                "fix_hint": str,
            }

    Notes
    -----
    ``grounded`` NEVER disagrees with the aggregate ``verify_all_claims`` /
    ``export_claims_json`` gate on the same claim: when a manifest is
    present, ``grounded`` is the LITERAL return value of
    :func:`~._gate.is_grounded` (including its ``True`` when nothing is
    registered in it — reason folds to ``"grounded"``, there is no separate
    reason for that edge case); when no manifest exists
    at all, the aggregate gate is INACTIVE (it never demotes a claim), so
    ``grounded=True`` here too — reason ``"no_manifest"`` carries the
    "amber, not a failure" nuance the bool alone cannot express.
    """
    # ``workdir`` still selects WHICH manifest is consulted (it is per-capsule,
    # a file on disk). It no longer selects a store: clew has no database file,
    # so runs and claims come from THE store this host uses — see
    # ``_db/_core.py`` and the same reasoning in ``_gate_plugin.py``.
    root = Path(workdir).resolve()
    db = get_db()
    _ensure_claims_table(db)

    claim = _resolve_claim(claim_location, db)
    if claim is None:
        return _verdict(
            grounded=False,
            claim_id=claim_location,
            matched_source=None,
            reason="claim_not_found",
        )

    sources_path = _resolve_sources_path_for_workdir(root)
    with project_root(root):  # the root a manifest elsewhere falls back to
        manifest = load_sources_manifest(sources_path)
    if manifest is None:
        return _verdict(
            grounded=True,
            claim_id=claim.claim_id,
            matched_source=None,
            reason="no_manifest",
        )

    grounded = is_grounded(claim, manifest, db)
    if not grounded:
        # `problem`: no claim at all can be grounded (missing, not signed, or
        # no usable source), as opposed to this claim's chain not matching.
        reason = "manifest_untrusted" if manifest.problem else "no_chain_match"
        matched_source = None
        # The words of the check itself: what to do depends on whether the list is signed.
        hint = unsourced_message(claim, manifest, db).removeprefix("Unsourced: ")
    else:
        reason, hint = "grounded", None
        entry = _find_matched_entry(claim, manifest, db)
        matched_source = (
            {"path": entry.path, "sha256": entry.sha256}
            if entry is not None
            else None
        )

    verdict = _verdict(
        grounded=grounded,
        claim_id=claim.claim_id,
        matched_source=matched_source,
        reason=reason,
        fix_hint=hint,
    )
    if manifest.every_start:  # not asked to be listed, so at least named
        verdict["unlisted_settings"] = unlisted_settings(claim, manifest, db)
    return verdict


# EOF
