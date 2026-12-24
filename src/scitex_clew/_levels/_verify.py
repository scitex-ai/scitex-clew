#!/usr/bin/env python3
"""``verify_levels``: check claims up to a level and say honestly what held.

Level 1 and 2 come from one ``verify_all_claims`` pass (the value is re-read
whenever a claim has ``source_keys``). Level 3 re-runs, in a sandbox, the
recorded computation behind each claim that held so far (``rerun_dag``);
level 4 is reported ``unavailable`` until an isolated-environment rebuild
runner exists. Every claim gets one verdict (:data:`VERDICTS`), the level it
reached and the time; with ``record=True`` the result is also written to
the store's verification log (``verification_results``: session id
``claim:<claim_id>``, level ``L<n>``, status = verdict).
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from ._vocabulary import (
    CONTRADICTED,
    LEVELS,
    OUTCOME_VERDICTS,
    RERUN_CONTRADICTED,
    SUPPORTS_ONLY,
    UNVERIFIABLE,
    VERDICTS,
    VERIFIED,
    label,
)

__all__ = ["claim_level_history", "verdict_of", "verify_levels"]

_REBUILD_UNAVAILABLE = (
    "no isolated-environment rebuild runner is configured on this host"
)


def _rests_on_claims_only(claim) -> bool:
    """Whether the claim (a sentence, for example) names no source of its own."""
    return (
        claim is not None
        and not getattr(claim, "source_file", True)
        and not getattr(claim, "source_references", None)
    )


def _from_outcome(claim, outcome: str) -> tuple[str, int, str, str]:
    verdict, level, en, ja = OUTCOME_VERDICTS.get(
        outcome, (UNVERIFIABLE, 0, f"clew reported {outcome}", f"確認結果 {outcome}")
    )
    if outcome == "OK" and claim is not None and claim.source_keys:
        level, en, ja = 2, "the stated value matches the source", "記載の値が元資料と一致"
    elif outcome == "OK" and _rests_on_claims_only(claim):
        en, ja = SUPPORTS_ONLY
    return verdict, level, en, ja


def verdict_of(claim, outcome: str) -> dict:
    """The level-1/2 honest verdict for one claim's verification outcome.

    Turns the outcome of one claim check (``ClaimVerification.outcome`` from
    :func:`scitex_clew.verify_claim` / :func:`scitex_clew.verify_all_claims`)
    into the verdict a reader is shown. Pure: it reads no file, re-runs
    nothing and writes nothing. This is the dict the evidence report and a
    Live Paper bundle carry per claim as ``verification``, and the per-claim
    verdict of :func:`scitex_clew.verify_levels` at levels 1-2.

    Parameters
    ----------
    claim : Claim or None
        The registered claim (``scitex_clew.list_claims()`` items), or any
        object with a ``source_keys`` attribute, or None. When
        ``claim.source_keys`` is non-empty and the outcome is ``"OK"``, the
        stated value was re-read from the source and the verdict reaches
        level 2 (value); otherwise level 1 (link). A claim that names neither
        ``source_file`` nor ``source_references`` rests on other claims only,
        and the reason says that the statement itself was not judged.
    outcome : str
        The clew outcome name, e.g. ``"OK"``, ``"VALUE_UNCHECKED"``,
        ``"VALUE_MISMATCH"``, ``"HASH_MISMATCH"``, ``"SOURCE_MISSING"``,
        ``"NO_LINEAGE"``, ``"UNVERIFIED"``. An unknown name gives
        ``unverifiable`` with the name in the reason (never ``verified``).

    Returns
    -------
    dict
        ``{"verdict", "achieved_level", "reason": {"en", "ja"},
        "label": {"en", "ja"}}``.

        - ``verdict`` -- one of ``"verified"``, ``"unverifiable"``,
          ``"contradicted"``.
        - ``achieved_level`` -- 1 (link) or 2 (value) when verified; 2 when
          a re-read value contradicted the claim; 0 when unverifiable.
        - ``reason`` -- what happened, in English and Japanese.
        - ``label`` -- the sentence to show, in English and Japanese.

    Notes
    -----
    ``unverifiable`` means the *link* cannot be proven -- the source
    changed or is missing, no computation was recorded, or nothing is
    linked. It does NOT say the result is wrong; its label says so
    ("the result may still be right"). Only ``contradicted`` says a
    re-read value or a re-run gave a different result. Display it
    accordingly: never as an error or "broken".

    Examples
    --------
    >>> import scitex_clew as clew
    >>> clew.verdict_of(None, "HASH_MISMATCH")["verdict"]
    'unverifiable'
    >>> clew.verdict_of(None, "OK")["achieved_level"]
    1
    """
    verdict, level, en, ja = _from_outcome(claim, outcome)
    return {
        "verdict": verdict,
        "achieved_level": level if verdict != UNVERIFIABLE else 0,
        "reason": {"en": en, "ja": ja},
        "label": label(verdict, level, en, ja),
    }


def _rerun_step(source_file: str, timeout: int) -> tuple[str, str | None]:
    """``(status, detail)``: verified / contradicted / not_run for one source."""
    from .._chain._types import VerificationLevel, VerificationStatus
    from .._rerun import rerun_dag

    try:
        dag = rerun_dag([source_file], timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - a failed re-run is reported, not raised
        return "not_run", f"{type(exc).__name__}: {exc}"
    if not dag.runs:
        return "not_run", "no recorded computation to re-run"
    rerun = [r for r in dag.runs if r.level == VerificationLevel.RERUN]
    if any(r.status == VerificationStatus.MISMATCH for r in rerun):
        return "contradicted", "re-executed outputs differ from the recorded ones"
    if rerun and all(r.is_verified_from_scratch for r in dag.runs):
        return "verified", None
    return "not_run", "the re-run did not complete for every step"


def _claim_entry(claim, cv, level: int, timeout: int, rerun_cache: dict) -> dict:
    verdict, achieved, en, ja = _from_outcome(claim, cv.outcome)
    if verdict == UNVERIFIABLE:
        steps = [{"level": 1, "status": "failed", "reason": en}]
    elif verdict == CONTRADICTED:
        steps = [{"level": 1, "status": "done"}, {"level": 2, "status": "contradicted", "reason": en}]
    else:
        steps = [{"level": n, "status": "done"} for n in range(1, achieved + 1)]
        if achieved == 1 and level >= 2:
            steps.append({"level": 2, "status": "not_checkable", "reason": "no locator: the value is not re-read"})
    if level >= 3 and verdict == VERIFIED and claim.source_file:
        key = str(Path(claim.source_file))
        if key not in rerun_cache:
            rerun_cache[key] = _rerun_step(key, timeout)
        status, detail = rerun_cache[key]
        steps.append({"level": 3, "status": status, **({"reason": detail} if detail else {})})
        if status == "verified":
            achieved, en, ja = 3, "the computation re-ran and reproduced the record", "再実行で記録どおりの結果を再現"
        elif status == "contradicted":
            verdict, achieved = CONTRADICTED, 3
            en, ja = RERUN_CONTRADICTED
    elif level >= 3:
        steps.append({"level": 3, "status": "skipped", "reason": "lower level did not hold"})
    if level >= 4:
        steps.append({"level": 4, "status": "unavailable", "reason": _REBUILD_UNAVAILABLE})
    return {
        "claim_id": claim.claim_id,
        "location": cv.location,
        "outcome": cv.outcome,
        "verdict": verdict,
        "achieved_level": achieved if verdict != UNVERIFIABLE else 0,
        "achieved_level_name": LEVELS[achieved]["name"] if verdict == VERIFIED else None,
        "reason": {"en": en, "ja": ja},
        "label": label(verdict, achieved, en, ja),
        # the severity ``clew verify`` (same strict/config) gives this outcome
        "gate_severity": cv.severity,
        "facts": cv.facts,
        "steps": steps,
    }


def verify_levels(
    level: int = 1,
    *,
    file_path: str | None = None,
    claim_type: str | None = None,
    strict: bool = False,
    config=None,
    severity_overrides=None,
    require_support=None,
    timeout: int = 300,
    record: bool = True,
) -> dict:
    """Verify every registered claim up to ``level``; one honest verdict each.

    Parameters
    ----------
    level
        1 link, 2 value, 3 rerun (costly, premium), 4 rebuild in an isolated
        environment (premium; reported ``unavailable`` for now). Levels 1 and
        2 run together; a claim reaches level 2 when its value is re-read.
    file_path, claim_type, strict, config, severity_overrides, require_support
        As :func:`scitex_clew.verify_all_claims` (the DONE-gate this result
        never passes more leniently than).
    timeout
        Seconds per re-run step (level 3).
    record
        Write each verdict to the store's verification log.

    Returns
    -------
    dict
        ``requested_level``, ``verified_at`` (UTC ISO time), ``levels`` (the
        ladder: name, labels, cost, premium), ``counts`` per verdict,
        ``gate`` (``exit_code`` / ``exit_name`` / ``ok`` of the same
        ``verify_all_claims`` pass), ``ok`` (the gate passed AND every claim
        is ``verified``; never weaker than ``clew verify`` with the same
        options) and ``claims``: per claim
        ``verdict`` (``verified`` / ``unverifiable`` / ``contradicted``),
        ``achieved_level`` (0 when unverifiable), ``outcome`` (clew's
        detailed outcome name), ``reason`` / ``label`` (``en`` / ``ja``) and
        ``steps`` (what each level did: done / failed / verified /
        contradicted / not_run / skipped / unavailable).
    """
    if level not in LEVELS:
        raise ValueError(f"level must be one of {sorted(LEVELS)}: {level!r}")
    from .._claim import list_claims, verify_all_claims

    result = verify_all_claims(
        file_path=file_path,
        claim_type=claim_type,
        strict=strict,
        config=config,
        severity_overrides=severity_overrides,
        require_support=require_support,
    )
    claims = {c.claim_id: c for c in list_claims(file_path=file_path, claim_type=claim_type, limit=10_000)}
    rerun_cache: dict = {}
    entries = [
        _claim_entry(claims[cv.claim_id], cv, level, timeout, rerun_cache)
        for cv in result.claims
        if cv.claim_id in claims
    ]
    now = datetime.now(timezone.utc).isoformat()
    for entry in entries:
        entry["verified_at"] = now
    if record and entries:
        _record(entries)
    counts = {v: sum(1 for e in entries if e["verdict"] == v) for v in VERDICTS}
    return {
        "requested_level": level,
        "verified_at": now,
        "levels": LEVELS,
        "counts": counts,
        "gate": {"exit_code": result.exit_code, "exit_name": result.exit_name, "ok": result.ok},
        "ok": result.ok and bool(entries) and counts[VERIFIED] == len(entries),
        "claims": entries,
    }


def claim_level_history(claim_id: str, limit: int = 10) -> list[dict]:
    """The recorded level checks of a claim, newest first.

    Each: ``{"level": "L<n>", "status": verdict, "verified_at": ISO time}``
    as :func:`verify_levels` (``record=True``) wrote them.
    """
    from .._db import get_db

    return get_db().get_verification_history(f"claim:{claim_id}", limit=limit)


def _record(entries: list[dict]) -> None:
    """Append each verdict to the verification log; a failed write never fails
    the check (a read-only store still gets its verdicts)."""
    import warnings

    from .._db import get_db

    try:
        db = get_db()
        for entry in entries:
            db.record_verification(
                f"claim:{entry['claim_id']}", f"L{entry['achieved_level']}", entry["verdict"]
            )
    except Exception as exc:  # noqa: BLE001 - history is an extra, never fatal
        warnings.warn(
            f"scitex-clew: level verdicts not recorded: {type(exc).__name__}: {exc}",
            RuntimeWarning,
            stacklevel=3,
        )


# EOF
