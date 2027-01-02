#!/usr/bin/env python3
"""Per-pattern severity for ``clew verify`` — ERROR / WARNING / IGNORE per code.

Split out of :mod:`._exit_codes` (512-line limit), which re-exports every
name here; import them from ``_exit_codes`` as before.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from enum import Enum
from pathlib import Path

from ._exit_codes import (
    CHILD_PROCESS_UNRECORDED,
    CITATION_ABSENT,
    CITATION_STUB,
    CITATION_UNLINKED,
    CITATION_UNRESOLVED,
    CLAIM_CYCLE,
    ENV_NOT_REPRODUCIBLE,
    EXCEPTION,
    EXTERNAL_MISSING,
    HASH_MISMATCH,
    LINT_ERROR,
    NO_CLAIMS,
    NO_LINEAGE,
    OK,
    READ_UNRECORDED,
    SOURCE_MISSING,
    STALE_LINEAGE,
    SUPPORT_FAILED,
    SUPPORT_MISSING,
    UNSOURCED,
    UNSUPPORTED,
    UNVERIFIED,
    VALUE_MISMATCH,
    VALUE_UNCHECKED,
    VERIFY_ERROR,
    name_of,
    worst_code,
)

__all__ = [
    "CODE_BY_KEY",
    "DEFAULT_SEVERITY",
    "KEY_BY_CODE",
    "Severity",
    "classify_exit",
    "resolve_severity",
]


# --- Per-pattern severity (configurable — the "linter for provenance" model) -
# The exit codes above say WHAT failed. Severity says how much each failure
# COUNTS: ERROR fails the run (blocks DONE), WARNING is reported but tolerated,
# IGNORE is dropped. The map is tunable per pattern via .scitex/clew/config.yaml
# (see :mod:`scitex_clew._core._config`), so a project can downgrade a pattern without
# touching code — exactly like a linter's per-rule severities.
class Severity(Enum):
    """How a fired verification pattern affects the overall result."""

    ERROR = "error"  # contributes to a nonzero exit; blocks DONE
    WARNING = "warning"  # surfaced but does NOT fail the run
    IGNORE = "ignore"  # suppressed entirely


# Stable lowercase config keys <-> exit codes (the verify.severity schema).
KEY_BY_CODE: dict[int, str] = {
    UNVERIFIED: "unverified",
    SOURCE_MISSING: "source_missing",
    HASH_MISMATCH: "hash_mismatch",
    NO_LINEAGE: "no_lineage",
    CITATION_STUB: "citation_stub",
    CITATION_UNRESOLVED: "citation_unresolved",
    CITATION_UNLINKED: "citation_unlinked",
    UNSOURCED: "unsourced",
    STALE_LINEAGE: "stale_lineage",
    VERIFY_ERROR: "verify_error",
    VALUE_MISMATCH: "value_mismatch",
    NO_CLAIMS: "no_claims",
    EXTERNAL_MISSING: "external_missing",
    ENV_NOT_REPRODUCIBLE: "env_not_reproducible",
    VALUE_UNCHECKED: "value_unchecked",
    EXCEPTION: "exception",
    SUPPORT_FAILED: "support_failed",
    SUPPORT_MISSING: "support_missing",
    CLAIM_CYCLE: "claim_cycle",
    UNSUPPORTED: "unsupported",
    CITATION_ABSENT: "citation_absent",
    CHILD_PROCESS_UNRECORDED: "child_process_unrecorded",
    READ_UNRECORDED: "read_unrecorded",
    LINT_ERROR: "lint_error",
}
CODE_BY_KEY: dict[str, int] = {key: code for code, key in KEY_BY_CODE.items()}

# Default posture: fail-loud on every integrity/fabrication pattern. NO_LINEAGE
# defaults to WARNING because it only fires under --strict, which itself
# promotes it to ERROR (the flag means "require real computation, fatally").
# All citation patterns default ERROR: a hallucinated / unresolved / unlinked
# citation must block a research-project compile ("一発アウト").
DEFAULT_SEVERITY: dict[int, Severity] = {
    UNVERIFIED: Severity.ERROR,
    SOURCE_MISSING: Severity.ERROR,
    HASH_MISMATCH: Severity.ERROR,
    NO_LINEAGE: Severity.WARNING,
    CITATION_STUB: Severity.ERROR,
    CITATION_UNRESOLVED: Severity.ERROR,
    CITATION_UNLINKED: Severity.ERROR,
    # The source gate fails the run by default (colour amber, exit non-zero).
    UNSOURCED: Severity.ERROR,
    # A stale lineage is an integrity failure: fail by default, both modes.
    STALE_LINEAGE: Severity.ERROR,
    # An unverifiable claim and a value that contradicts its source both fail.
    VERIFY_ERROR: Severity.ERROR,
    VALUE_MISMATCH: Severity.ERROR,
    NO_CLAIMS: Severity.ERROR,
    # A missing external dependency is never a silent pass.
    EXTERNAL_MISSING: Severity.ERROR,
    # Replay risk, not a false record: reported, fails only under --strict.
    ENV_NOT_REPRODUCIBLE: Severity.WARNING,
    # A stated value nothing checked is never silent: a warning by default,
    # promoted to ERROR by --strict (like NO_LINEAGE).
    VALUE_UNCHECKED: Severity.WARNING,
    # A hand-declared step is allowed but always reported, also under
    # --strict; a project (or --fail-on-exception) can make it an error.
    EXCEPTION: Severity.WARNING,
    SUPPORT_FAILED: Severity.ERROR,
    SUPPORT_MISSING: Severity.ERROR,
    CLAIM_CYCLE: Severity.ERROR,
    # Fires only when --require-support / verify.require_support enables it.
    UNSUPPORTED: Severity.ERROR,
    # `clew bundle rerun` only: reported without --strict; --strict promotes
    # it to ERROR unless the config sets it explicitly (like
    # ENV_NOT_REPRODUCIBLE).
    CITATION_ABSENT: Severity.WARNING,
    # Unrecorded evidence, not a contradiction: reported by default, fails
    # under --strict (like ENV_NOT_REPRODUCIBLE).
    CHILD_PROCESS_UNRECORDED: Severity.WARNING,
    READ_UNRECORDED: Severity.WARNING,
    # `clew verify --lint` only: about the scripts, not the recorded evidence.
    LINT_ERROR: Severity.WARNING,
}


def _coerce_severity(value: object, *, key: str, source: str) -> Severity:
    """Parse a config value into a :class:`Severity` (fail-loud)."""
    if isinstance(value, Severity):
        return value
    try:
        return Severity(str(value).strip().lower())
    except ValueError as e:
        raise ValueError(
            f"Invalid severity {value!r} for pattern {key!r} ({source}); "
            f"valid: {[s.value for s in Severity]}"
        ) from e


def _apply_overrides(
    sev: dict[int, Severity],
    raw: Mapping[str, object],
    *,
    source: str,
) -> dict[int, Severity]:
    """Overlay a ``{pattern_key: severity}`` mapping (fail-loud on bad keys)."""
    for key, value in dict(raw).items():
        code = CODE_BY_KEY.get(str(key).strip().lower())
        if code is None:
            raise ValueError(
                f"Unknown verify-severity pattern {key!r} ({source}); "
                f"valid keys: {sorted(CODE_BY_KEY)}"
            )
        sev[code] = _coerce_severity(value, key=str(key), source=source)
    return sev


def resolve_severity(
    *,
    overrides: Mapping[str, object] | None = None,
    start: Path | None = None,
    explicit: str | Path | None = None,
    strict: bool = False,
    lint: bool = False,
) -> dict[int, Severity]:
    """Resolve per-pattern severity: defaults < ``.scitex/clew`` config < overrides.

    ``--strict`` keeps every pattern that is ERROR by default at ERROR: a
    config or ``overrides`` cannot lower it. It promotes :data:`NO_LINEAGE` and :data:`VALUE_UNCHECKED`
    to ERROR regardless of config, and :data:`ENV_NOT_REPRODUCIBLE`,
    :data:`CITATION_ABSENT`, :data:`CHILD_PROCESS_UNRECORDED` and
    :data:`READ_UNRECORDED` to ERROR
    unless the config or ``overrides`` set their severity explicitly (a
    project may accept, say, an editable sibling checkout as policy).
    :data:`LINT_ERROR` is part of the result only with ``lint=True`` (``clew
    verify --lint``), and is promoted like those.
    Raises on an unknown pattern key or an invalid severity value.
    """
    sev: dict[int, Severity] = dict(DEFAULT_SEVERITY)

    from .._core import load_config  # lazy: avoid an import cycle at load time

    cfg = load_config(start=start, explicit=explicit)
    raw = ((cfg.get("verify") or {}).get("severity")) or {}
    if raw:
        sev = _apply_overrides(sev, raw, source="config")
    if overrides:
        sev = _apply_overrides(sev, overrides, source="argument")
    if strict:
        # A settings file beside the work must not switch a check off: what is
        # an error by default stays one.
        for code, level in DEFAULT_SEVERITY.items():
            if level == Severity.ERROR:
                sev[code] = Severity.ERROR
        sev[NO_LINEAGE] = Severity.ERROR
        sev[VALUE_UNCHECKED] = Severity.ERROR
        explicit_keys = {str(k).strip().lower() for k in [*raw, *(overrides or {})]}
        for code in (
            ENV_NOT_REPRODUCIBLE,
            CITATION_ABSENT,
            CHILD_PROCESS_UNRECORDED,
            READ_UNRECORDED,
            LINT_ERROR,
        ):
            if KEY_BY_CODE[code] not in explicit_keys:
                sev[code] = Severity.ERROR
    if not lint:
        del sev[LINT_ERROR]
    return sev


def classify_exit(
    fired_codes: Iterable[int],
    severities: Mapping[int, Severity],
) -> tuple[int, list[str], list[str]]:
    """Reduce fired pattern codes to ``(exit_code, error_names, warning_names)``.

    A pattern contributes to the exit code only if its resolved severity is
    ERROR; the returned code is the highest-severity ERROR pattern (see
    :func:`worst_code`). WARNING patterns are surfaced but never fail the run;
    IGNORE patterns are dropped. Returns ``OK`` when no ERROR pattern fired.
    """
    errors: list[int] = []
    warnings: list[int] = []
    for code in fired_codes:
        if code == OK:
            continue
        level = severities.get(code, Severity.ERROR)
        if level == Severity.ERROR:
            errors.append(code)
        elif level == Severity.WARNING:
            warnings.append(code)
        # Severity.IGNORE -> dropped
    exit_code = worst_code(errors) if errors else OK
    return exit_code, [name_of(c) for c in errors], [name_of(c) for c in warnings]


# EOF
