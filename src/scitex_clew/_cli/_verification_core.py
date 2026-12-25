#!/usr/bin/env python3
"""Core verification CLI subcommands: status, list-runs, verify, show-stats.

Extracted from ``_verification.py`` to keep each module under 512 lines.
"""

from __future__ import annotations

import json

import click
from scitex_dev.ecosystem import SpecCommand, SpecGroup

from ._claim import _json_mode
from ._help_specs import CLI_HELP


def _run_status_to_exit_code(result) -> int:
    """Map a single-run RunVerification onto the fail-loud exit-code scheme.

    A verified run -> ``OK`` (0). A run whose only failures are inputs from
    outside the project absent here -> ``EXTERNAL_MISSING``. A locally broken
    run -> ``HASH_MISMATCH`` / ``SOURCE_MISSING``; anything else not-verified (e.g. an unknown / missing
    session) -> ``UNVERIFIED``.
    """
    from .._chain import VerificationStatus
    from .._chain._types import only_external_missing
    from ._exit_codes import (
        EXTERNAL_MISSING,
        HASH_MISMATCH,
        OK,
        SOURCE_MISSING,
        UNVERIFIED,
    )

    if result.is_verified:
        return OK
    if only_external_missing([result]):
        return EXTERNAL_MISSING
    if result.status == VerificationStatus.MISMATCH:
        return HASH_MISMATCH
    if result.status == VerificationStatus.MISSING:
        return SOURCE_MISSING
    return UNVERIFIED


def _echo_verify_all_human(result) -> None:
    """Print a git-status-like human summary of a VerificationResult."""
    from ._exit_codes import OK

    icon = "OK" if result.exit_code == OK else "FAIL"
    mode = " (strict)" if result.strict else ""
    click.echo(
        f"[{icon}] verify claims{mode}: "
        f"{result.verified}/{result.total} verified "
        f"-> {result.exit_name} (exit {result.exit_code})"
    )
    if result.reason:
        click.echo(f"  reason: {result.reason}")
    if result.warnings:
        click.echo(f"  warnings (tolerated): {', '.join(result.warnings)}")
    for c in result.claims:
        cicon = "OK" if c.outcome == "OK" else "!!"
        if c.outcome == "OK" and c.status == "exception":
            cicon = "EX"
        val = f" = {c.claim_value}" if c.claim_value else ""
        tag = "" if c.severity in ("ok", "error") else f" [{c.severity}]"
        click.echo(f"  [{cicon}] {c.outcome:<14} {c.location}{val}{tag}")
        if c.outcome != "OK" and getattr(c, "facts", None):
            click.echo(f"      {c.facts['sentence']}")
        for detail in c.details:
            if detail.startswith(("Unsourced: ", "Unsupported: ")):
                click.echo(f"      {detail}")
        for f in getattr(c, "changed_files", None) or []:
            click.echo(f"      {f['change']} since the record: {f['path']}")
        for f in getattr(c, "environment", None) or []:
            click.echo(
                f"      environment: {f['distribution']}=={f['version']} "
                f"[{f['kind']}] {f['message']}"
            )
        for p in getattr(c, "child_processes", None) or []:
            click.echo(f"      child process: {p['message']}")
        for u in getattr(c, "unrecorded_reads", None) or []:
            click.echo(f"      unrecorded read: {u['message']}")
        if getattr(c, "source_change", None):
            click.echo(f"      source changed: {c.source_change['message']}")
        for e in getattr(c, "exceptions", None) or []:
            click.echo(
                f"      exception: {e['session_id']} (not re-run) — {e['reason']}"
            )
    _echo_order_not_certain(result.claims)


def _echo_order_not_certain(claims) -> None:
    """Name each file whose newest run is a guess: once, not once per claim."""
    files: dict[str, tuple[str, set]] = {}
    for c in claims:
        for note in getattr(c, "order_not_certain", None) or []:
            file = note.split(" is not certain", 1)[0]
            files.setdefault(file, (note, set()))[1].add(c.claim_id)
    for note, ids in files.values():
        click.echo(f"  note ({len(ids)} claim{'s'[: len(ids) > 1]}): {note}")


@click.command(cls=SpecCommand, help_spec=CLI_HELP["status"])
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    help="Emit JSON (also accepted at top level).",
)
@click.pass_context
def status(ctx: click.Context, as_json: bool):
    """Git-status-like overview of verification state."""
    import scitex_clew as clew

    if as_json:
        ctx.obj = ctx.obj or {}
        ctx.obj["json"] = True

    result = clew.status()
    # status has historically printed indented JSON; preserve that as the
    # default human output and emit pure JSON when --json is set.
    if _json_mode(ctx):
        click.echo(json.dumps(result, default=str))
    else:
        click.echo(json.dumps(result, indent=2, default=str))


@click.command("list-runs", cls=SpecCommand, help_spec=CLI_HELP["list_runs"])
@click.option("--limit", type=int, default=50, help="Maximum number of runs.")
@click.option(
    "--status",
    "status_filter",
    default=None,
    help="Filter by status (success/failed/running).",
)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def list_runs(ctx: click.Context, limit: int, status_filter, as_json: bool):
    """List tracked runs."""
    import scitex_clew as clew

    if as_json:
        ctx.obj = ctx.obj or {}
        ctx.obj["json"] = True

    runs = clew.list_runs(limit=limit, status=status_filter)
    if _json_mode(ctx):
        click.echo(
            json.dumps({"count": len(runs), "runs": runs}, indent=2, default=str)
        )
        return

    for r in runs:
        sid = r["session_id"]
        run_status = r.get("status", "?")
        script = r.get("script_path", "")
        click.echo(f"  {run_status:<8} {sid}  {script}")


@click.command(cls=SpecCommand, help_spec=CLI_HELP["verify"])
@click.argument("session_id", required=False, default=None)
@click.option(
    "--strict",
    is_flag=True,
    help=(
        "Claim-set mode only: a claim passes only if its source ALSO has "
        "upstream @stx.session lineage (rejects hand-written leaves)."
    ),
)
@click.option(
    "--config",
    "config",
    type=click.Path(exists=True, dir_okay=True, file_okay=True),
    default=None,
    help=(
        "Claim-set mode only: explicit .scitex/clew config file/dir whose "
        "verify.severity map overrides the resolved user/project config."
    ),
)
@click.option(
    "--fail-on-exception",
    "fail_on_exception",
    is_flag=True,
    help=(
        "Claim-set mode only: fail (exit 25 EXCEPTION) when a claim's lineage "
        "passes through a hand-declared step such as an offline run; by "
        "default, also under --strict, it is reported as a warning."
    ),
)
@click.option(
    "--require-support",
    "require_support",
    multiple=True,
    type=click.Choice(["statistic", "figure", "table", "text", "value"]),
    help=(
        "Claim-set mode only: claims of this type must rest on supports "
        "(other claims, cite:, file:); one with none fails (exit 29 "
        "UNSUPPORTED). Repeatable. Default: config verify.require_support, "
        "else off."
    ),
)
@click.option(
    "--level",
    "level",
    type=click.IntRange(1, 4),
    default=None,
    help=(
        "Claim-set mode only: verify up to LEVEL and report one honest verdict "
        "per claim (verified / unverifiable / contradicted) with the level "
        "reached: 1 link, 2 value re-read, 3 re-run (costly, premium), "
        "4 isolated rebuild (premium; unavailable for now). Never more lenient "
        "than plain `clew verify` with the same options: when that gate fails "
        "its exit code is kept; else exit 0 only when every claim is "
        "verified, else 1."
    ),
)
@click.option(
    "--lint",
    is_flag=True,
    help=(
        "Claim-set mode only: also run the SciTeX linter over the project and "
        "name the errors in files behind a claim. With --strict such an error, "
        "or a project that could not be checked, fails (exit 33 LINT_ERROR)."
    ),
)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def verify(
    ctx: click.Context,
    session_id,
    strict: bool,
    config,
    fail_on_exception: bool,
    require_support: tuple,
    level,
    lint: bool,
    as_json: bool,
):
    """Verify registered claims (no arg) or a specific run (SESSION_ID).

    \b
    FAIL-LOUD EXIT CODES (claim-set mode — the agent contract):
      0   OK              every registered claim is source-verified
      10  UNVERIFIED      claim(s) registered but never verified (fabrication)
      11  SOURCE_MISSING  a claim's source file is gone
      12  HASH_MISMATCH   a claim's source changed since registration
      13  NO_LINEAGE      --strict: source has no @stx.session lineage
      17  UNSOURCED       link-verified but ungrounded (no registered source);
                          only when the source gate is active (a manifest exists)
      18  STALE_LINEAGE   recorded lineage no longer holds (upstream input
                          changed / a run in it failed) — default and --strict
      20  NO_CLAIMS       no claims registered — nothing to verify
      22  EXTERNAL_MISSING lineage reads a file outside the project that is
                          absent on this machine (restore it; not stale)
      23  ENV_NOT_REPRODUCIBLE a distribution the lineage imported is not
                          reproducible from the record (local build / edited
                          after install / other content here) — --strict only;
                          a warning otherwise
      24  VALUE_UNCHECKED a stated value has no source_keys and no unique
                          match in its source (warning; error under --strict)
      25  EXCEPTION       the lineage passes through a hand-declared step (an
                          offline run) — warning, also under --strict; an
                          error with --fail-on-exception
      26  SUPPORT_FAILED  a claim this one rests on fails (named, with its path)
      27  SUPPORT_MISSING a support names nothing registered
      28  CLAIM_CYCLE     the claim's supports lead back to itself
      29  UNSUPPORTED     --require-support TYPE: a claim of TYPE has no supports
      31  CHILD_PROCESS_UNRECORDED a run behind the claim started another
                          program and the files it read were not recorded
                          (warning; error under --strict)
      32  READ_UNRECORDED a run behind the claim read a file that could not be
                          recorded (warning; error under --strict)
      33  LINT_ERROR      --lint: the linter found an error in a file behind a
                          claim, or could not check the project (warning;
                          error under --strict)

    A solver MUST run ``clew verify [--strict]`` before signalling DONE.
    DONE is legitimate ONLY on exit 0; any nonzero code means the agent
    must abstain honestly (null + reason) instead of claiming success.
    """
    import scitex_clew as clew

    if as_json:
        ctx.obj = ctx.obj or {}
        ctx.obj["json"] = True

    if lint and (session_id is not None or level is not None):
        raise click.UsageError(
            "--lint checks the project next to all claims; use it without "
            "SESSION_ID and without --level"
        )

    if level is not None and session_id is None:
        from ._verify_levels import emit_levels

        ctx.exit(
            emit_levels(
                level,
                strict=strict,
                config=config,
                severity_overrides={"exception": "error"} if fail_on_exception else None,
                require_support=list(require_support) or None,
                json_mode=_json_mode(ctx),
            )
        )
        return

    # ----- Claim-set mode (no SESSION_ID): the DONE-gate ------------------
    if session_id is None:
        result = clew.verify_all_claims(
            strict=strict,
            config=config,
            severity_overrides={"exception": "error"} if fail_on_exception else None,
            require_support=list(require_support) or None,
        )

        report = None
        if lint:
            from ._verify_lint import with_lint

            report = clew.lint_project()
            result = with_lint(result, report, strict=strict, config=config)

        if _json_mode(ctx):
            payload = result.to_dict()
            if report is not None:
                payload["lint"] = report
            click.echo(json.dumps(payload, indent=2, default=str))
        else:
            _echo_verify_all_human(result)
            if report is not None:
                from ._verify_lint import echo_lint

                echo_lint(report)

        ctx.exit(result.exit_code)

    # ----- Single-run mode (SESSION_ID given): fail loud ------------------
    result = clew.run(session_id)
    code = _run_status_to_exit_code(result)

    if _json_mode(ctx):
        payload = {
            "session_id": result.session_id,
            "script_path": result.script_path,
            "status": result.status.value,
            "is_verified": result.is_verified,
            "provenance": result.provenance,
            "exception_reason": result.exception_reason,
            "exit_code": code,
            "files": [
                {
                    "path": f.path,
                    "role": f.role,
                    "status": f.status.value,
                    "expected_hash": f.expected_hash,
                    "current_hash": f.current_hash,
                    "is_verified": f.is_verified,
                    "frozen": getattr(f, "frozen", False),
                    "external": getattr(f, "external", False),
                    "declared": f.declared,
                    "weak": f.weak,
                }
                for f in result.files
            ],
        }
        click.echo(json.dumps(payload, indent=2, default=str))
        ctx.exit(code)

    icon = "OK" if result.is_verified else "FAIL"
    click.echo(f"[{icon}] {result.session_id} ({result.status.value})")
    if getattr(result, "provenance", "tracked") == "exception":
        reason = getattr(result, "exception_reason", None) or "no reason given"
        click.echo(f"  EXCEPTION (reason: {reason})")
        if result.declared_files:
            click.echo(
                f"  {len(result.declared_files)} declared file(s) not on this "
                "host: taken as declared, not checked"
            )
    for f in result.files:
        ficon = "OK" if f.is_verified else "!!"
        if getattr(f, "withheld", False):
            click.echo(f"  [--] {f.role:<6} WITHHELD (real content not here): {f.path}")
            continue
        if getattr(f, "declared", False):
            click.echo(f"  [--] {f.role:<6} DECLARED (not on this host): {f.path}")
            continue
        if f.weak:
            click.echo(f"  [{ficon}] {f.role:<6} SIZE ONLY (no sha256): {f.path}")
            continue
        if getattr(f, "frozen", False):
            click.echo(
                f"  [{ficon}] {f.role:<6} FROZEN (trusted hash, not re-read): {f.path}"
            )
        elif getattr(f, "external", False):
            click.echo(
                f"  [{ficon}] {f.role:<6} EXTERNAL (outside the project, "
                f"{f.status.value}): {f.path}"
            )
        else:
            click.echo(f"  [{ficon}] {f.role:<6} {f.path}")
    ctx.exit(code)


@click.command("show-stats", cls=SpecCommand, help_spec=CLI_HELP["stats"])
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def stats(ctx: click.Context, as_json: bool):
    """Database statistics."""
    import scitex_clew as clew

    if as_json:
        ctx.obj = ctx.obj or {}
        ctx.obj["json"] = True

    result = clew.stats()
    if _json_mode(ctx):
        click.echo(json.dumps(result, default=str))
    else:
        click.echo(json.dumps(result, indent=2, default=str))


# EOF
