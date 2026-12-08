#!/usr/bin/env python3
"""Claim verification — verify_claim, verify_all_claims, verify_claims_dag."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Dict, List, Optional, Union

from .._db import get_db
from .._db._paths import _find_project_root, with_project_root
from ._classify import _classify_claim
from ._model import (
    ClaimVerification,
    VerificationResult,
    _ensure_claims_table,
    _resolve_claim,
    _update_claim_status,
)
from ._register import list_claims
from ._store import with_shared_claims_store


@with_project_root
@with_shared_claims_store
def verify_claim(
    claim_id_or_location: str,
    hash_cache: dict[str, str] | None = None,
    chain_cache: dict[str, object] | None = None,
    env_cache: dict | None = None,
    records=None,
) -> dict:
    """Verify a specific claim by checking its source against the verification chain.

    Parameters
    ----------
    claim_id_or_location : str
        Either a claim_id or a location string like "paper.tex:L42".
    hash_cache : dict or None, optional
        Per-pass cache mapping resolved-path -> hash (see
        :func:`scitex_clew._hash.hash_file`). When provided, a source file
        shared by multiple claims is hashed at most once per pass. Pass
        ``None`` (default) to disable caching — direct callers are unaffected.
    chain_cache : dict or None, optional
        Per-pass memo mapping ``str(resolved source_file)`` ->
        :class:`~scitex_clew._chain.ChainVerification`. When provided, the
        full chain walk (``verify_chain``) for a source_file that appears on
        multiple claims is executed at most once per :func:`verify_all_claims`
        pass. Pass ``None`` (default) to disable memoization — direct callers
        are unaffected.
    env_cache : dict or None, optional
        Per-pass cache of this environment's installed distributions (see
        :func:`scitex_clew._chain._env_requirements.current_distribution`).
    records : PassRecords or None, optional
        Per-pass read cache of the provenance store
        (:func:`scitex_clew._chain._pass_cache.pass_records`). When provided,
        a run shared by several claims' pruned graphs is read from the store once
        per pass. ``None`` (default) uses a cache scoped to this claim.

    Returns
    -------
    dict
        Verification result with claim details and chain status.
        ``environment_findings`` lists the pruned graph's environment requirements
        that are not reproducible from the record (a distribution installed
        from a local build, edited after installation, or with other content
        here under the same version); empty when all are reproducible.
    """
    db = get_db()
    _ensure_claims_table(db)

    claim = _resolve_claim(claim_id_or_location, db)
    if not claim:
        return {
            "status": "not_found",
            "message": f"No claim found for '{claim_id_or_location}'",
        }

    result = {
        "claim": claim.to_dict(),
        "source_verified": False,
        "chain_verified": False,
        "details": [],
    }

    if claim.source_references:
        from .._core._source_reference import verify_source_references

        try:
            references = verify_source_references(
                claim.source_references, _find_project_root(), hash_cache=hash_cache
            )
        except (OSError, ValueError) as error:
            result["source_reference_error"] = str(error)
            result["details"].append("Source references could not be verified.")
            _update_claim_status(claim.claim_id, "suspect", db)
            result["claim"]["status"] = "suspect"
            return result
        result["source_references"] = references
        failed = {ref["status"] for ref in references} - {"verified"}
        if failed:
            if "missing" in failed:
                result["details"].append("One or more source references are missing.")
            if "mismatch" in failed:
                result["details"].append("One or more source reference hashes differ.")
            status = "mismatch" if "mismatch" in failed else "missing"
            _update_claim_status(claim.claim_id, status, db)
            result["claim"]["status"] = status
            return result

    # Check source file exists and hash matches
    if claim.source_file:
        source_path = Path(claim.source_file)
        if not source_path.exists():
            result["details"].append(f"Source file missing: {claim.source_file}")
            _update_claim_status(claim.claim_id, "missing", db)
            result["claim"]["status"] = "missing"
            return result

        from .._hash import hash_file, hashes_match

        current_hash = hash_file(source_path, hash_cache=hash_cache)
        if hashes_match(claim.source_hash, current_hash):
            from .._observers._gaps import gap_for

            gap = gap_for(source_path, current_hash)
            if gap is not None:
                # This exact content was saved while the store was
                # unavailable, so no record backs it. A claim must never
                # verify without its record: UNVERIFIED in both modes.
                result["provenance_gap"] = gap
                result["details"].append(
                    f"Provenance gap: saved at {gap.get('at')} without a record "
                    f"({gap.get('reason')}); re-save it with the store available"
                )
                _update_claim_status(claim.claim_id, "unrecorded", db)
                result["claim"]["status"] = "unrecorded"
                return result
            result["source_verified"] = True
            result["details"].append("Source file hash matches")
        else:
            result["details"].append(
                f"Source hash mismatch: stored={claim.source_hash}, current={current_hash}"
            )
            _update_claim_status(claim.claim_id, "mismatch", db)
            result["claim"]["status"] = "mismatch"
            return result

    # The claimed VALUE: text vs registered value, a located value vs its
    # source, and a locator-free value justified by search or reported
    # unchecked (see _claim._value_check). A contradicted value stops here.
    if claim.source_file:
        from ._value_check import check_claim_value

        stop_status = check_claim_value(claim, result)
        if stop_status:
            _update_claim_status(claim.claim_id, stop_status, db)
            result["claim"]["status"] = stop_status
            return result

    # Verify the chain if we have a source file. Only the claim's minimal
    # pruned graph is checked: the runs and files on a path to the source, so a
    # changed sibling output elsewhere in a run never stales this claim.
    if claim.source_file:
        from .._chain import verify_chain

        try:
            # Per-pass chain memo: avoid re-walking the same source chain when
            # multiple claims share one source_file (strict-mode perf).
            chain_key = str(Path(claim.source_file).resolve())
            if chain_cache is not None and chain_key in chain_cache:
                chain = chain_cache[chain_key]
            else:
                chain = verify_chain(
                    claim.source_file,
                    minimal=True,
                    db_factory=get_db if records is None else (lambda: records),
                )
                if chain_cache is not None:
                    chain_cache[chain_key] = chain
            result["chain_verified"] = chain.is_verified
            from .._chain._types import missing_external_paths, only_external_missing

            missing_external = missing_external_paths(chain.runs)
            if missing_external:
                result["external_missing"] = missing_external
                result["external_only"] = only_external_missing(chain.runs)
                result["details"].append(
                    f"{len(missing_external)} external input(s) missing on "
                    f"this machine: {missing_external[:5]}"
                )
            _check_environment(result, chain, env_cache)
            from .._chain._types import exception_nodes

            exceptions = exception_nodes(chain.runs)
            if exceptions:
                # A hand-declared step on the lineage: reported, and the claim
                # reads "exception" (never "verified") when the rest holds.
                result["exceptions"] = exceptions
                for e in exceptions:
                    result["details"].append(
                        f"Lineage passes through hand-declared step "
                        f"{e['session_id']} (not re-run): {e['reason']}"
                    )
            # "no_lineage": no recorded run produced the source at all.
            # Anything else that is not verified is a lineage that EXISTS but
            # no longer holds (changed upstream input, failed run, ...).
            result["chain_status"] = (
                "no_lineage" if not chain.runs else chain.status.value
            )
            if chain.is_verified:
                result["details"].append(f"Chain verified ({len(chain.runs)} runs)")
            else:
                result["details"].append(
                    f"Chain verification failed ({len(chain.failed_runs)} failed runs)"
                )
        except Exception as e:
            # Never OK: a claim whose lineage could not be checked is not a
            # verified claim (it classifies as VERIFY_ERROR in both modes).
            result["chain_status"] = "error"
            result["chain_error"] = f"{type(e).__name__}: {e}"
            result["details"].append(f"Chain verification error: {e}")

    # Update status. A claim whose stated value could not be checked is not
    # "verified" (green) whatever its hash and chain say: it is "suspect".
    if (
        result["source_verified"]
        and result["chain_verified"]
        and "value_unchecked" not in result
    ):
        _update_claim_status(claim.claim_id, "verified", db)
        result["claim"]["status"] = "verified"
    elif result["source_verified"]:
        _update_claim_status(claim.claim_id, "suspect", db)
        result["claim"]["status"] = "suspect"

    return result


def _check_environment(result: dict, chain, env_cache: dict | None) -> None:
    """Record the claim's pruned-graph non-reproducible environment requirements."""
    pruned = getattr(chain, "pruned", None)
    if pruned is None or not chain.runs:
        return
    findings = pruned.environment_findings(cache=env_cache)
    result["environment_findings"] = findings
    for f in findings:
        result["details"].append(
            f"environment: {f['distribution']}=={f['version']} {f['kind']}: "
            f"{f['message']}"
        )


@with_project_root
def verify_claims_dag(
    file_path: str | None = None,
    claim_type: str | None = None,
    *,
    minimal: bool = False,
    level: int = 1,
):
    """Build a unified DAG from all claims, tracing each back to its source.

    Parameters
    ----------
    file_path : str, optional
        Filter claims by manuscript file path.
    claim_type : str, optional
        Filter claims by type.
    minimal : bool, optional
        Restrict to the claims' file-level pruned graph (see
        :mod:`scitex_clew._chain._prune`).
    level : int, optional
        Prune level when ``minimal``.

    Returns
    -------
    DAGVerification
        Unified verification result covering all claim source chains merged.
    """
    from .._chain import DAGVerification, VerificationStatus, verify_dag

    claims = list_claims(file_path=file_path, claim_type=claim_type)

    # Collect unique source files from claims
    source_files = []
    for c in claims:
        if c.source_file and c.source_file not in source_files:
            source_files.append(c.source_file)

    if not source_files:
        return DAGVerification(
            target_files=[],
            runs=[],
            edges=[],
            status=VerificationStatus.UNKNOWN,
            topological_order=[],
        )

    return verify_dag(source_files, minimal=minimal, level=level)


@with_project_root
@with_shared_claims_store
def verify_all_claims(
    file_path: str | None = None,
    claim_type: str | None = None,
    *,
    strict: bool = False,
    config: str | Path | None = None,
    severity_overrides: Mapping[str, object] | None = None,
) -> VerificationResult:
    """Verify every registered claim and reduce to a fail-loud result.

    This is the reusable core behind ``clew verify`` (claim-set mode). It
    re-verifies each claim (re-hashing its source and, in ``strict`` mode,
    checking upstream ``@stx.session`` lineage), updates each claim's stored
    status as a side effect (via :func:`verify_claim`), and reduces the
    per-claim outcomes to a single :class:`VerificationResult`.

    Parameters
    ----------
    file_path : str, optional
        Restrict to claims registered against this manuscript path.
    claim_type : str, optional
        Restrict to claims of this type.
    strict : bool, optional
        When True, a claim only passes if its source additionally has
        upstream computation lineage (its provenance chain verifies).
        A hand-written leaf (no ``@stx.session`` behind it) fails with
        ``NO_LINEAGE`` even though its hash matches. ``strict`` also promotes
        ``NO_LINEAGE`` to ERROR severity regardless of config. Default False.
    config : str or pathlib.Path, optional
        Explicit ``.scitex/clew`` config file/dir overriding the resolved
        user/project severity map (see :mod:`scitex_clew._core._config`).
    severity_overrides : mapping, optional
        ``{pattern_key: severity}`` applied over the config, like
        ``resolve_severity(overrides=...)``. A pattern set here keeps that
        severity under ``strict`` (``{"env_not_reproducible": "warning"}``
        verifies strictly without failing a claim on its environment).

    Returns
    -------
    VerificationResult
        Structured outcome. ``result.exit_code == 0`` (``result.ok``) is the
        DONE-gate; any nonzero code means the agent MUST abstain honestly
        instead of claiming success. Per-pattern severity (configurable via
        ``.scitex/clew``) decides which fired patterns are ``errors`` (fail)
        vs ``warnings`` (tolerated). See :mod:`scitex_clew._cli._exit_codes`.
    """
    from .._cli._exit_codes import (
        ENV_NOT_REPRODUCIBLE,
        EXCEPTION,
        KEY_BY_CODE,
        NO_CLAIMS,
        OK,
        UNSOURCED,
        Severity,
        classify_exit,
        name_of,
        reason_of,
        resolve_severity,
    )

    severities = resolve_severity(
        explicit=config, strict=strict, overrides=severity_overrides
    )

    # Registered-source gate (opt-in): load the manifest ONCE per pass. When
    # absent -> None -> gate inactive (zero behavior change). A malformed
    # manifest fails loud (ValueError) rather than silently disabling the gate.
    from .._sources import is_grounded, load_sources_manifest

    manifest = load_sources_manifest()
    gate_active = manifest is not None and manifest.active
    severity_view = {KEY_BY_CODE[code]: lvl.value for code, lvl in severities.items()}

    claims = list_claims(file_path=file_path, claim_type=claim_type, limit=10_000)

    if not claims:
        exit_code, errors, warnings = classify_exit([NO_CLAIMS], severities)
        return VerificationResult(
            exit_code=exit_code,
            exit_name=name_of(exit_code),
            reason=reason_of(exit_code),
            strict=strict,
            total=0,
            verified=0,
            counts={name_of(NO_CLAIMS): 1},
            claims=[],
            severities=severity_view,
            errors=errors,
            warnings=warnings,
        )

    # Perf B: one hash_cache per pass so a source file shared by N claims is
    # hashed exactly once (O(D) instead of O(C·D)).  The cache is fresh every
    # call to verify_all_claims so a file changed between two independent passes
    # is always re-hashed — no stale entries leak across passes.
    from .._chain._hash_cache import new_hash_cache

    hash_cache = new_hash_cache()
    # Strict-mode chain memo: in strict mode, verify_chain(source_file) walks
    # upstream provenance — O(depth) per unique source.  Claims sharing one
    # source_file would otherwise re-walk the same chain O(C) times.  The memo
    # is keyed by str(resolved source_file) and populated on first encounter so
    # each unique chain is walked at most once per pass.  A fresh dict is
    # created each call so no stale entries leak across independent passes.
    chain_cache: dict[str, object] = {}
    # This environment's installed distributions, looked up once per pass.
    env_cache: dict = {}
    # One read cache of the provenance store per pass: a run on several
    # claims' pruned graphs is read once. Fresh every call, like the caches above.
    from .._chain._pass_cache import pass_records

    records = pass_records(get_db())

    per_claim: list[ClaimVerification] = []
    per_codes: list[int] = []
    verified = 0
    counts: dict[str, int] = {}

    db = get_db()

    for c in claims:
        result = verify_claim(
            c.claim_id,
            hash_cache=hash_cache,
            chain_cache=chain_cache,
            env_cache=env_cache,
            records=records,
        )
        code = _classify_claim(result, strict=strict)

        # Environment gate: an otherwise-OK claim whose runs imported a
        # distribution that is not reproducible from the record. At ERROR
        # severity (--strict) the claim's outcome becomes the pattern; at
        # WARNING it stays OK and the pattern is surfaced in ``warnings``.
        environment = result.get("environment_findings") or []
        if code == OK and environment:
            if severities[ENV_NOT_REPRODUCIBLE] == Severity.ERROR:
                code = ENV_NOT_REPRODUCIBLE
            else:
                per_codes.append(ENV_NOT_REPRODUCIBLE)

        # Exception gate: an otherwise-OK claim whose lineage passes through a
        # hand-declared step. It reads "exception", never "verified"; at
        # WARNING (the default, also under --strict) it still counts as passing
        # and the pattern is surfaced, at ERROR it is the claim's outcome.
        exceptions = result.get("exceptions") or []
        exception_status = None
        if code == OK and exceptions:
            exception_status = "exception"
            if severities[EXCEPTION] == Severity.ERROR:
                code = EXCEPTION
            else:
                per_codes.append(EXCEPTION)

        # Source gate: an otherwise-OK (link-verified) claim whose chain reaches
        # NO registered source is DEMOTED to UNSOURCED. Hash/lineage failures
        # already carry a stronger code and are never overridden here.
        gate_status = None
        if gate_active and code == OK:
            if not is_grounded(c, manifest, db):
                code = UNSOURCED
                gate_status = "unsourced"

        per_codes.append(code)
        cname = name_of(code)
        counts[cname] = counts.get(cname, 0) + 1
        if code == OK:
            verified += 1

        rclaim = result.get("claim", {})
        sev = "ok" if code == OK else severities[code].value
        per_claim.append(
            ClaimVerification(
                claim_id=c.claim_id,
                location=c.location,
                claim_value=c.claim_value,
                status=gate_status
                or exception_status
                or rclaim.get("status", c.status),
                source_file=rclaim.get("source_file", c.source_file),
                source_session=rclaim.get("source_session", c.source_session),
                source_verified=result.get("source_verified", False),
                chain_verified=result.get("chain_verified", False),
                outcome=cname,
                severity=sev,
                details=result.get("details", []),
                environment=environment,
                exceptions=exceptions,
                source_references=result.get("source_references", []),
            )
        )

    exit_code, errors, warnings = classify_exit(per_codes, severities)
    return VerificationResult(
        exit_code=exit_code,
        exit_name=name_of(exit_code),
        reason=reason_of(exit_code),
        strict=strict,
        total=len(claims),
        verified=verified,
        counts=counts,
        claims=per_claim,
        severities=severity_view,
        errors=errors,
        warnings=warnings,
    )


# EOF
