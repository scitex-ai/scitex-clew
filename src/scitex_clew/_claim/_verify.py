#!/usr/bin/env python3
"""Claim verification — verify_claim, verify_all_claims, verify_claims_dag."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Dict, List, Optional, Union

from .._db import get_db
from .._db._paths import _find_project_root, with_project_root
from ._classify import _classify_claim  # noqa: F401 - imported from here by _gate_plugin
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
    _pass=None,
) -> dict:
    """Verify a claim: its own sources, then the claims it rests on.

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
        ``child_processes`` lists the programs its runs started whose reads
        were not recorded (absent when there are none).
        ``supports`` (when the claim has supports) holds one finding per
        support (see :mod:`._support_pass`); ``_pass`` is the
        :class:`~._support_pass.VerifyPass` that memoises upstream claims
        (one is made when omitted).
        ``facts`` says apart whether the value matches its file and whether a
        run is known that made the file (see :mod:`._facts`).
    """
    db = get_db()
    _ensure_claims_table(db)

    claim = _resolve_claim(claim_id_or_location, db)
    if not claim:
        return {
            "status": "not_found",
            "message": f"No claim found for '{claim_id_or_location}'",
        }
    result = _verify_own(claim, db, hash_cache, chain_cache, env_cache, records)
    if claim.supports:
        from ._support_pass import VerifyPass, apply_support_status

        if _pass is None:
            _pass = VerifyPass(hash_cache=hash_cache, env_cache=env_cache)
        result["supports"] = _pass.support_findings(claim)
        apply_support_status(claim, result, db)
    from ._facts import claim_facts

    result["facts"] = claim_facts(result, db)
    return result


def _verify_own(claim, db, hash_cache, chain_cache, env_cache, records) -> dict:
    """A claim's own check: source references, source file, value and chain."""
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

    if claim.source_change:
        from ._source_change import describe

        message = describe(claim.source_change)
        result["source_change"] = {**claim.source_change, "message": message}
        result["details"].append(f"source changed: {message}")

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
            from .._chain._types import (
                changed_files,
                missing_external_paths,
                only_external_missing,
            )

            missing_external = missing_external_paths(chain.runs)
            if missing_external:
                result["external_missing"] = missing_external
                result["external_only"] = only_external_missing(chain.runs)
                result["details"].append(
                    f"{len(missing_external)} external input(s) missing on "
                    f"this machine: {missing_external[:5]}"
                )
            _check_environment(result, chain, env_cache)
            from .._chain._child_processes import child_process_findings

            children = child_process_findings(
                chain.runs, db if records is None else records
            )
            if children:
                result["child_processes"] = children
                result["details"].extend(
                    f"child process: {c['message']}" for c in children
                )
            from .._chain._unrecorded_reads import unrecorded_read_findings

            unrecorded = unrecorded_read_findings(
                chain.runs, db if records is None else records
            )
            if unrecorded:
                result["unrecorded_reads"] = unrecorded
                result["details"].extend(
                    f"unrecorded read: {u['message']}" for u in unrecorded
                )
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
                changed = changed_files(chain.runs, _find_project_root().resolve())
                if changed:
                    result["changed_files"] = changed
        except Exception as e:
            # Never OK: a claim whose lineage could not be checked is not a
            # verified claim (it classifies as VERIFY_ERROR in both modes).
            result["chain_status"] = "error"
            result["chain_error"] = f"{type(e).__name__}: {e}"
            result["details"].append(f"Chain verification error: {e}")

    # Update status. A claim whose stated value could not be checked, or whose
    # runs have unrecorded reads (their own or a program's), is not "verified" (green)
    # whatever its hash and chain say: it is "suspect".
    if (
        result["source_verified"]
        and result["chain_verified"]
        and "value_unchecked" not in result
        and "child_processes" not in result
        and "unrecorded_reads" not in result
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

    claims = list_claims(file_path=file_path, claim_type=claim_type, limit=10_000)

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
    require_support: Iterable[str] | None = None,
) -> VerificationResult:
    """Verify every registered claim and reduce to a fail-loud result.

    This is the reusable core behind ``clew verify`` (claim-set mode). It
    re-verifies each claim (re-hashing its source and, in ``strict`` mode,
    checking upstream ``@stx.session`` lineage), then the claims it rests on
    (its ``supports``, upstream first, each verified once per pass), updates
    each claim's stored status as a side effect (via :func:`verify_claim`),
    and reduces the per-claim outcomes to a single :class:`VerificationResult`.

    Parameters
    ----------
    file_path : str, optional
        Restrict to claims registered against this manuscript path. The
        claims they rest on are verified whatever their path, but are
        reported (and counted) only when they match.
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
    require_support : iterable of str, optional
        Claim types that must rest on supports (e.g. ``["text"]``): such a
        claim with none is ``UNSUPPORTED`` (an error). ``None`` (default)
        reads ``verify.require_support`` from the config; off when unset.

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
        KEY_BY_CODE,
        NO_CLAIMS,
        OK,
        classify_exit,
        name_of,
        reason_of,
        resolve_severity,
    )
    from ._support_pass import VerifyPass, resolve_require_support

    severities = resolve_severity(
        explicit=config, strict=strict, overrides=severity_overrides
    )
    severity_view = {KEY_BY_CODE[code]: lvl.value for code, lvl in severities.items()}
    required = resolve_require_support(require_support, config)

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

    # One pass: per-pass hash / chain / environment / store-read caches, the
    # registered-source gate loaded once, and the memo that verifies each
    # claim (a reported one or an upstream support) exactly once.
    verify_pass = VerifyPass(
        strict=strict, severities=severities, require_support=required
    )

    per_claim: list[ClaimVerification] = []
    per_codes: list[int] = []
    verified = 0
    counts: dict[str, int] = {}

    for c in claims:
        o = verify_pass.outcome(c.claim_id, c)
        per_codes.extend(o.warnings)
        per_codes.append(o.code)
        cname = name_of(o.code)
        counts[cname] = counts.get(cname, 0) + 1
        if o.code == OK:
            verified += 1
        result = o.result
        rclaim = result.get("claim", {})
        per_claim.append(
            ClaimVerification(
                claim_id=c.claim_id,
                location=c.location,
                claim_value=c.claim_value,
                status=o.status or rclaim.get("status", c.status),
                source_file=rclaim.get("source_file", c.source_file),
                source_session=rclaim.get("source_session", c.source_session),
                source_verified=result.get("source_verified", False),
                chain_verified=result.get("chain_verified", False),
                outcome=cname,
                severity="ok" if o.code == OK else severities[o.code].value,
                details=result.get("details", []),
                environment=result.get("environment_findings") or [],
                exceptions=result.get("exceptions") or [],
                child_processes=result.get("child_processes") or [],
                unrecorded_reads=result.get("unrecorded_reads") or [],
                changed_files=result.get("changed_files") or [],
                source_change=result.get("source_change"),
                source_references=result.get("source_references", []),
                supports=result.get("supports", []),
                facts=result.get("facts"),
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
