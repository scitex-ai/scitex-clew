#!/usr/bin/env python3
"""Claim model — dataclasses, status palette, table + low-level DB helpers.

Inside ``_claim`` it imports only the leaf ``._store``, so every other
module of the package can depend on it without an import cycle.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from scitex_dev.store import ANY_REVISION

from .._core._times import local_stamp
from ._store import _open_store

# Canonical claim types
CLAIM_TYPES = ("statistic", "figure", "table", "text", "value")

# ---------------------------------------------------------------------------
# Clew's own status-to-hex palette, used by clew's exports (claims.json
# `color` / `palette`) and clew's GUI. It is presentation, not contract:
# consumers key on the status strings and own their own colours (Live Paper
# styles statuses in its CSS and reads them through the evidence-report
# contract, never these hexes).
# Introduced in schema v1.1; referenced by legend block added in v1.2.
# Schema v1.3 (color-only taxonomy): "partial" renamed to "suspect";
# full-7 statuses, each a distinct CUD-accessible hue (bare 6-hex, no '#').
# Schema v1.4 (registered-source gate): adds the 8th status "unsourced" — an
# amber (#b26a00) for a claim whose provenance reaches NO registered source.
# The hue clears the CUD delta-E floor (CIE76 >= 12) of the locked 7 across
# normal/protan/deutan/tritan (see tests/scitex_clew/_claim/test__model.py).
# ---------------------------------------------------------------------------
_CLAIM_PALETTE: dict[str, str] = {
    "verified": "2da44e",  # green
    "suspect": "d29922",  # amber
    "mismatch": "cf222e",  # red
    "missing": "a40e26",  # dark red (distinct from mismatch)
    "registered": "6e7781",  # grey
    "exception": "8250df",  # violet
    "frozen": "0072b2",  # blue (CUD/Okabe-Ito)
    "unsourced": "b26a00",  # burnt amber — ungrounded (no registered source)
    "unrecorded": "fae17d",  # pale yellow — source saved without a record
}
_PALETTE_FALLBACK = "6e7781"  # grey — used for any unknown/future status

# ---------------------------------------------------------------------------
# Schema v1.3: 4-bucket display palette (reader-facing, color-only, no icons).
# Maps the 4 display buckets to accessible hex values.
# ---------------------------------------------------------------------------
_DISPLAY_PALETTE: dict[str, str] = {
    "verified": "2da44e",
    "suspect": "d29922",
    "failed": "cf222e",
    "exception": "8250df",
    # Schema v1.4.1 (operator decision): the registered-source gate does NOT
    # get its own reader bucket — `unsourced` FOLDS into `suspect` (amber
    # "questionable"). See _DISPLAY_GROUPS below. The full-8 status palette
    # (_CLAIM_PALETTE) keeps `unsourced`=b26a00 distinct for author/DAG.
}

# ---------------------------------------------------------------------------
# Schema v1.3: per-status display_group — collapses the full-7 taxonomy to
# the MINIMAL 4-bucket reader set. registered folds into suspect (amber:
# "not confirmed"), mismatch+missing fold into failed (red), frozen folds
# into verified (green). clew still EMITS full-7 (author tooling + DAG
# fidelity); readers see only the 4 buckets.
# ---------------------------------------------------------------------------
_DISPLAY_GROUPS: dict[str, str] = {
    "verified": "verified",
    "suspect": "suspect",
    "mismatch": "failed",
    "missing": "failed",
    "registered": "suspect",
    "exception": "exception",
    "frozen": "verified",
    # Schema v1.4.1 (operator decision): unsourced FOLDS into `suspect` (amber
    # "questionable") at the reader level — "no verified source" reads as the
    # single amber questionable state. The full-8 STATUS + _CLAIM_PALETTE keep
    # `unsourced` (b26a00) distinct for author tooling + DAG fidelity; only the
    # 4-bucket reader display + legend fold.
    "unsourced": "suspect",
    # Additive: the source was saved while the store was unavailable, so no
    # record backs it ("not confirmed", like suspect).
    "unrecorded": "suspect",
}


def _resolve_status(
    status: str,
    has_exception: bool,
    has_frozen: bool,
    grounded: bool | None = None,
) -> str:
    """Resolve a claim to its single full-8 status (color precedence).

    Precedence (schema v1.4, operator-approved):
    ``mismatch/missing > unsourced > [verified claims only: exception >
    frozen] > unrecorded / suspect > verified > registered``.

    Chain-provenance overrides (exception violet / frozen blue) apply ONLY
    to claims that have PASSED verification (``status == "verified"``). A
    never-verified (``registered``) or chain-broken (``suspect``) claim is
    NEVER promoted by its chain flags — a frozen or declared-exception
    chain must not green/violet a claim whose value was never checked
    (false-green is the cardinal sin). Failure dominance is absolute:
    ``mismatch``/``missing`` always win.

    Registered-source gate (schema v1.4)
    ------------------------------------
    ``grounded`` is the OPT-IN gate signal:

    * ``None`` (default) — the gate is INACTIVE (no manifest). Behavior is
      IDENTICAL to schema v1.3: zero change for existing DAGs / tests.
    * ``True`` — the claim's chain reaches a registered source; resolution
      falls through to the existing full-7 logic.
    * ``False`` — the gate is active and the claim reaches NO registered
      source. It resolves to ``"unsourced"`` (amber), DEMOTING what would
      otherwise be ``verified`` / ``suspect`` / ``registered``. Hash failures
      (``mismatch`` / ``missing``) still outrank ``unsourced`` — a red claim
      stays red. This is the whole point: being link-hash-verified does NOT
      exempt a claim from the source gate.

    Parameters
    ----------
    status : str
        The claim's stored status (verified, suspect, mismatch, missing,
        unrecorded, registered; legacy "partial" is normalized to "suspect" upstream).
    has_exception : bool
        True if the claim's provenance chain contains an exception node.
    has_frozen : bool
        True if the claim's provenance chain contains a frozen file.
    grounded : bool or None, optional
        Registered-source gate signal (see above). ``None`` keeps the gate
        inactive (opt-in).

    Returns
    -------
    str
        One of: "verified", "suspect", "mismatch", "missing", "registered",
        "exception", "frozen", "unsourced", "unrecorded".
    """
    if status in ("mismatch", "missing"):
        return status
    # Gate active + ungrounded: demote to unsourced (outranks a would-be
    # verified/suspect/registered green; outranked only by mismatch/missing).
    if grounded is False:
        return "unsourced"
    if status == "verified":
        if has_exception:
            return "exception"
        if has_frozen:
            return "frozen"
        return "verified"
    if status in ("suspect", "unrecorded"):
        return status
    return "registered"


def _resolve_display_group(
    status: str,
    has_exception: bool,
    has_frozen: bool,
    grounded: bool | None = None,
) -> str:
    """Resolve the reader display group for a claim.

    Composes :func:`_resolve_status` (full-8 precedence) with the
    per-status ``_DISPLAY_GROUPS`` collapse map.

    Returns
    -------
    str
        One of: "verified", "suspect", "failed", "exception". (``unsourced``
        folds into ``suspect`` per the operator's reader-treatment decision;
        the full-8 STATUS from :func:`_resolve_status` still keeps ``unsourced``
        distinct for author tooling + DAG fidelity.)
    """
    return _DISPLAY_GROUPS[_resolve_status(status, has_exception, has_frozen, grounded)]


# ---------------------------------------------------------------------------
# Back-compat helper: normalise legacy stored "partial" -> "suspect".
# ---------------------------------------------------------------------------
_LEGACY_STATUS_MAP: dict[str, str] = {
    "partial": "suspect",
}


@dataclass
class Claim:
    """A traceable assertion in a manuscript."""

    claim_id: str
    file_path: str
    line_number: int | None
    claim_type: str
    claim_value: str | None
    source_session: str | None
    source_file: str | None
    source_hash: str | None
    registered_at: str | None = None
    verified_at: str | None = None
    status: str = "registered"
    #: Structured claimed value (scalar or ``{field: value}``); ``None`` means
    #: ``claim_value`` (the display string) is the value.
    value: object = None
    #: ``{field | ".": locator}`` into ``source_file`` (see
    #: :mod:`scitex_clew._claim._locator`); ``None`` = hash check only.
    source_keys: dict | None = None
    #: Claim-level ``{"abs_tol", "rel_tol"}`` for the value check.
    tolerance: dict | None = None
    #: Free-form caller metadata, stored verbatim.
    metadata: dict | None = None
    source_references: list[dict] | None = None
    #: What the claim rests on: claim ids, ``cite:<key>`` and ``file:<path>``
    #: entries (see :mod:`scitex_clew._claim._supports`).
    supports: list[str] = field(default_factory=list)
    #: ``{"file:<path>": sha256}`` pinned at registration for file supports.
    support_files: dict = field(default_factory=dict)
    #: Git version of the claim's files at registration (scitex_clew._git).
    git: dict | None = None
    #: ``{"before", "now", "since"}`` while the value comes from another script
    #: than before and the author has not confirmed it (:mod:`._source_change`).
    source_change: dict | None = None

    @property
    def checked_value(self) -> object:
        """The value the source check compares (structured, else display)."""
        return self.value if self.value is not None else self.claim_value

    @property
    def registrar(self) -> str | None:
        """Who registered the claim (``metadata["registrar"]``; see ``sync_claims``)."""
        return (self.metadata or {}).get("registrar")

    @property
    def document(self) -> str | None:
        """The document the registrar registered it for (``metadata["document"]``)."""
        return (self.metadata or {}).get("document")

    @property
    def location(self) -> str:
        """Human-readable location string."""
        if self.line_number:
            return f"{self.file_path}:L{self.line_number}"
        return self.file_path

    def to_dict(self) -> dict:
        return {
            "claim_id": self.claim_id,
            "file_path": self.file_path,
            "line_number": self.line_number,
            "claim_type": self.claim_type,
            "claim_value": self.claim_value,
            "source_session": self.source_session,
            "source_file": self.source_file,
            "source_hash": self.source_hash,
            "registered_at": self.registered_at,
            "verified_at": self.verified_at,
            "status": self.status,
            "value": self.value,
            "source_keys": self.source_keys,
            "tolerance": self.tolerance,
            "metadata": self.metadata,
            **({"source_references": self.source_references} if self.source_references else {}),
            **({"supports": list(self.supports)} if self.supports else {}),
            **({"git": self.git} if self.git else {}),
            **({"source_change": self.source_change} if self.source_change else {}),
        }


@dataclass
class ClaimVerification:
    """Per-claim verification outcome (one row of a :class:`VerificationResult`)."""

    claim_id: str
    location: str
    claim_value: str | None
    status: str | None
    source_file: str | None
    source_session: str | None
    source_verified: bool
    chain_verified: bool
    outcome: str  # exit-code NAME: "OK" / "UNVERIFIED" / "HASH_MISMATCH" / ...
    severity: str  # resolved severity for this outcome: error/warning/ignore/ok
    details: list[str]
    #: Non-reproducible environment requirements of the claim's pruned graph
    #: (``{"distribution", "version", "kind", "message", "runs"}`` each).
    environment: list[dict] = field(default_factory=list)
    #: Hand-declared steps on the claim's lineage (``session_id``,
    #: ``script_path``, ``reason``, ``declared_files``, ``weak_files`` each).
    exceptions: list[dict] = field(default_factory=list)
    #: Programs the lineage's runs started whose reads were not recorded
    #: (``session_id``, ``script_path``, ``program``, ``argv``, ``count``,
    #: ``message`` each).
    child_processes: list[dict] = field(default_factory=list)
    #: Files the lineage's runs read that could not be recorded
    #: (``session_id``, ``script_path``, ``path``, ``message`` each).
    unrecorded_reads: list[dict] = field(default_factory=list)
    #: Files behind the claim that differ from their record (``path``, ``role``,
    #: ``change``: ``changed`` or ``missing``, each).
    changed_files: list[dict] = field(default_factory=list)
    source_references: list[dict] = field(default_factory=list)
    #: One finding per support entry (``entry``, ``kind``, ``outcome``,
    #: ``path`` to the failing upstream, ``detail``).
    supports: list[dict] = field(default_factory=list)
    #: The open notice of a source that changed to another script, with its
    #: ``message``; it changes no outcome.
    source_change: dict | None = None
    #: ``{"value", "record", "sentence"}``: does the value match its file, and
    #: is a run known that made the file (see :mod:`._facts`).
    facts: dict | None = None
    #: Sentences: where the order of the runs behind the claim is a guess.
    order_not_certain: list[str] = field(default_factory=list)

    @property
    def is_verified(self) -> bool:
        return self.outcome == "OK"

    def to_dict(self) -> dict:
        return {
            "claim_id": self.claim_id,
            "location": self.location,
            "claim_value": self.claim_value,
            "status": self.status,
            "source_file": self.source_file,
            "source_session": self.source_session,
            "source_verified": self.source_verified,
            "chain_verified": self.chain_verified,
            "outcome": self.outcome,
            "severity": self.severity,
            "facts": self.facts,
            "details": self.details,
            "environment": self.environment,
            "exceptions": self.exceptions,
            "child_processes": self.child_processes,
            "unrecorded_reads": self.unrecorded_reads,
            **({"changed_files": self.changed_files} if self.changed_files else {}),
            **({"source_change": self.source_change} if self.source_change else {}),
            **({"order_not_certain": self.order_not_certain} if self.order_not_certain else {}),
            **({"source_references": self.source_references} if self.source_references else {}),
            **({"supports": self.supports} if self.supports else {}),
        }


@dataclass
class VerificationResult:
    """Structured result of ``verify_all_claims`` / ``clew verify`` (claim-set mode).

    The single object a harness branches on. ``exit_code`` is the fail-loud
    contract code (see :mod:`scitex_clew._cli._exit_codes`); ``ok`` is the
    DONE-gate. Per-pattern severity (configurable via ``.scitex/clew``) decides
    which fired patterns count as ``errors`` (fail) vs ``warnings`` (tolerated).
    ``.to_dict()`` returns the canonical CLI ``--json`` shape.
    """

    exit_code: int
    exit_name: str
    reason: str
    strict: bool
    total: int
    verified: int
    counts: dict[str, int]
    claims: list[ClaimVerification]
    severities: dict[str, str]  # pattern key -> resolved severity (transparency)
    errors: list[str]  # pattern NAMES that fired at ERROR severity
    warnings: list[str]  # pattern NAMES that fired at WARNING severity

    @property
    def ok(self) -> bool:
        """True iff exit_code == 0 — a solver may then legitimately signal DONE."""
        return self.exit_code == 0

    def to_dict(self) -> dict:
        return {
            "exit_code": self.exit_code,
            "exit_name": self.exit_name,
            "reason": self.reason,
            "strict": self.strict,
            "total": self.total,
            "verified": self.verified,
            "counts": self.counts,
            "severities": self.severities,
            "errors": self.errors,
            "warnings": self.warnings,
            "claims": [c.to_dict() for c in self.claims],
        }


def migrate_add_claims_table() -> None:
    """Ensure the claims store exists. Safe to call multiple times.

    The ``Store`` constructor itself performs the schema-creation equivalent
    of the old ``CREATE TABLE IF NOT EXISTS`` DDL (under a schema lock), so
    "ensure" is now "open a Store once and close it" — enough to
    materialise the physical tables without holding a connection open.
    """
    _open_store().close()


def _generate_claim_id(
    file_path: str,
    line_number: int | None,
    claim_type: str,
    claim_value: str | None = None,
) -> str:
    """Generate a deterministic claim ID.

    ``claim_value`` is folded into the hash so two DISTINCT assertions sharing
    the same ``(file_path, line_number, claim_type)`` — e.g. several numbers on
    one line, or many claims registered with ``line_number=None`` — get DISTINCT
    ids instead of collapsing under ``INSERT OR REPLACE``. Re-registering the
    SAME ``(location, type, value)`` stays idempotent (same id → overwrite),
    which is the desired dedup. Callers that need a stable, human-meaningful id
    (e.g. a figure save-path) should pass ``add_claim(..., claim_id=...)``
    instead of relying on this hash.
    """
    loc = f"{file_path}:L{line_number}" if line_number else file_path
    import hashlib

    key = f"{loc}:{claim_type}:{claim_value if claim_value is not None else ''}"
    h = hashlib.sha256(key.encode()).hexdigest()[:12]
    return f"claim_{h}"


def _ensure_claims_table(db=None) -> None:
    """Ensure the claims table exists (run migration).

    ``db`` is accepted and ignored: there is one store per host and it does
    not depend on which ``VerificationDB`` the caller happens to hold.
    """
    migrate_add_claims_table()


def _file_path_matches_prefix(file_path: str | None, resolved_prefix: str) -> bool:
    """Whether ``file_path`` matches the old
    ``file_path LIKE '<prefix>%' OR file_path = '<prefix without trailing />'``.

    The original ``LIKE`` was case-insensitive on ASCII by default (the
    raw connect helper this package used to call never set
    ``case_sensitive_like``), so the comparison lower-cases both sides.
    ``resolved_prefix`` must already end with the path separator — every
    caller resolves it that way before calling this.
    """
    fp = (file_path or "").lower()
    prefix = resolved_prefix.lower()
    return fp.startswith(prefix) or fp == prefix.rstrip("/")


def _row_to_claim(row) -> Claim:
    """Adapt a :class:`scitex_dev.store.Row` from the claims store to a ``Claim``."""
    from ._supports import (
        GIT_KEY,
        SOURCE_CHANGE_KEY,
        has_native_supports,
        legacy_supports,
        split_metadata,
    )

    v = row.values
    raw_metadata = _decode_json(v.get("metadata"))
    metadata, supports, support_files = split_metadata(raw_metadata)
    reserved = raw_metadata if isinstance(raw_metadata, dict) else {}
    if not has_native_supports(raw_metadata):
        # Read compatibility: the old register_intermediate JSON-in-value form.
        supports = legacy_supports(v["claim_value"]) or []
    return Claim(
        claim_id=v["claim_id"],
        file_path=v["file_path"],
        line_number=v["line_number"],
        claim_type=v["claim_type"],
        claim_value=v["claim_value"],
        source_session=v["source_session"],
        source_file=v["source_file"],
        source_hash=v["source_hash"],
        registered_at=v["registered_at"],
        verified_at=v["verified_at"],
        # Back-compat: normalize legacy "partial" -> "suspect"
        status=_LEGACY_STATUS_MAP.get(v["status"], v["status"]),
        value=_decode_json(v.get("value")),
        source_keys=_decode_json(v.get("source_keys")),
        tolerance=_decode_json(v.get("tolerance")),
        metadata=metadata,
        source_references=_decode_json(v.get("source_references")),
        supports=supports,
        support_files=support_files,
        git=reserved.get(GIT_KEY),
        source_change=reserved.get(SOURCE_CHANGE_KEY),
    )


def _decode_json(raw):
    """Stored JSON text -> object (``None`` when absent)."""
    if raw is None or raw == "":
        return None
    import json

    return json.loads(raw)


def _resolve_claim(identifier: str, db) -> Claim | None:
    """Resolve a claim by ID or location string."""
    store = _open_store()
    try:
        # Try claim_id first
        row = store.get({"claim_id": identifier})
        if row is not None:
            return _row_to_claim(row)

        # Try location format: file.tex:L42
        match = re.match(r"^(.+):L(\d+)$", identifier)
        if match:
            fpath = str(Path(match.group(1)).resolve())
            line = int(match.group(2))
            for row in store.rows():
                if (
                    row.values["file_path"] == fpath
                    and row.values["line_number"] == line
                ):
                    return _row_to_claim(row)
            return None

        # Try file path only (returns first match, NULL line_number first —
        # mirrors the original ``ORDER BY line_number`` NULL-first order).
        fpath = str(Path(identifier).resolve())
        candidates = [r for r in store.rows() if r.values["file_path"] == fpath]
        if not candidates:
            return None
        candidates.sort(
            key=lambda r: (
                (0, 0)
                if r.values["line_number"] is None
                else (1, r.values["line_number"])
            )
        )
        return _row_to_claim(candidates[0])
    finally:
        store.close()


def _update_claim_status(
    claim_id: str,
    status: str,
    db,
    *,
    registration: Claim | None = None,
    verified_at: str | None = None,
) -> None:
    """Update an existing claim, skipping a superseded registration if supplied."""
    store = _open_store()
    try:
        row = store.get({"claim_id": claim_id})
        if row is None:
            return
        if (
            registration is not None
            and row.values["registered_at"] != registration.registered_at
        ):
            return
        store.put(
            {
                "claim_id": claim_id,
                "status": status,
                "verified_at": verified_at or local_stamp(),
            },
            expected_revision=ANY_REVISION,
        )
    finally:
        store.close()


def _write_status_updates(updates: list[tuple[Claim, str, str]], db) -> None:
    """Persist the pass in one transaction, after the verification reads."""
    store = _open_store()
    try:
        with store.batch():
            # Consistent lock order when verification passes overlap. Sorting
            # is stable, so repeated writes to one claim retain their order.
            for claim, status, checked_at in sorted(
                updates, key=lambda update: update[0].claim_id
            ):
                _update_claim_status(
                    claim.claim_id,
                    status,
                    db,
                    registration=claim,
                    verified_at=checked_at,
                )
    finally:
        store.close()


# EOF
