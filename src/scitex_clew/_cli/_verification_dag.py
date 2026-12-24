#!/usr/bin/env python3
"""DAG-related CLI subcommands: dag, chain, rerun-dag, rerun-claims.

Extracted from ``_verification.py`` to keep each module under 512 lines.
"""

from __future__ import annotations

import json

import click
from scitex_dev.ecosystem import SpecCommand

from ._claim import _json_mode
from ._dag_verdict import count_claims, finish, judge
from ._help_specs import CLI_HELP

# ---------------------------------------------------------------------------
# Shared DAG serialization helpers
# ---------------------------------------------------------------------------


def _dag_payload(result) -> dict:
    """Serialize a DAGVerification to the canonical CLI/MCP JSON shape."""
    return {
        "target_files": result.target_files,
        "status": result.status.value,
        "is_verified": result.is_verified,
        "num_runs": len(result.runs),
        "num_edges": len(result.edges),
        "topological_order": result.topological_order,
        "runs": [
            {
                "session_id": r.session_id,
                "script_path": r.script_path,
                "status": r.status.value,
                "is_verified": r.is_verified,
                "reason": r.reason,
            }
            for r in result.runs
        ],
        "edges": [{"parent": p, "child": c} for p, c in result.edges],
        **_pruned_payload(getattr(result, "pruned", None)),
    }


def _pruned_payload(pruned) -> dict:
    """``{"pruned": {...}}`` when the result was verified over a pruned graph.

    The same object is also emitted under the deprecated key ``"slice"``
    (the 0.38 name) so JSON consumers keep working; it goes away in 1.0.0.
    """
    if pruned is None:
        return {}
    summary = {"level": pruned.level, "counts": pruned.counts()}
    return {"pruned": summary, "slice": dict(summary)}


def _echo_dag_human(result, label: str = "DAG") -> None:
    """Print a one-line-per-run human summary of a DAGVerification."""
    icon = "OK" if result.is_verified else "FAIL"
    click.echo(
        f"[{icon}] {label} status={result.status.value} "
        f"runs={len(result.runs)} edges={len(result.edges)}"
    )
    for r in result.runs:
        ficon = "OK" if r.is_verified else "!!"
        click.echo(
            f"  [{ficon}] {r.session_id} ({r.status.value})  {r.script_path or ''}"
        )
        if getattr(r, "provenance", "tracked") == "exception":
            reason = getattr(r, "exception_reason", None) or "no reason given"
            click.echo(f"       EXCEPTION (reason: {reason})")
        if r.reason:
            click.echo(f"       {r.reason}")
        for f in getattr(r, "files", []):
            if getattr(f, "frozen", False):
                click.echo(f"       FROZEN (trusted hash, not re-read): {f.path}")
            _echo_external(f)


def _report(ctx: click.Context, result, label: str, **judged) -> None:
    """Print ``result`` whole, then exit with its code (see ``_dag_verdict``)."""
    code, message = judge(
        result.is_verified, len(result.runs), runs=result.runs, **judged
    )
    if _json_mode(ctx):
        payload = {**_dag_payload(result), "message": message}
        click.echo(json.dumps(payload, indent=2, default=str))
    else:
        _echo_dag_human(result, label=label)
    finish(ctx, code, message, json_mode=_json_mode(ctx))


def _echo_external(f) -> None:
    """One line for an input read from outside the project (if ``f`` is one)."""
    if not getattr(f, "external", False):
        return
    state = "MISSING on this machine" if f.status.value == "missing" else f.status.value
    click.echo(f"       EXTERNAL input ({state}, not bundled): {f.path}")


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


@click.command(cls=SpecCommand, help_spec=CLI_HELP["dag"])
@click.option(
    "--target",
    "targets",
    multiple=True,
    help="Target file(s). Repeat for multiple targets.",
)
@click.option(
    "--claims",
    is_flag=True,
    help="Build DAG from all registered claims (instead of explicit targets).",
)
@click.option(
    "--strict",
    is_flag=True,
    help="On hash mismatch, return failure-attribution payload (F2).",
)
@click.option(
    "--minimal",
    is_flag=True,
    help="Verify only the file-level pruned graph (see `clew prune`).",
)
@click.option(
    "--level",
    default=1,
    show_default=True,
    type=click.IntRange(1, 2),
    help="Prune level with --minimal (1 on-path, 2 declared deps).",
)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def dag(
    ctx: click.Context,
    targets,
    claims: bool,
    strict: bool,
    minimal: bool,
    level: int,
    as_json: bool,
):
    """Verify the DAG for one or more targets, every claim, or the whole project.

    Without --target and --claims, every output recorded in the project is
    checked. Exit 0: the check passed. 10: it failed, or there was no recorded
    run to check. 20: --claims without a registered claim.

    \b
    Examples:
      clew dag
      clew dag --target results/foo.csv --json
      clew dag --claims --strict --json
    """
    from scitex_clew._chain import verify_dag, verify_dag_strict
    from scitex_clew._claim import verify_claims_dag

    if as_json:
        ctx.obj = ctx.obj or {}
        ctx.obj["json"] = True

    # F2: strict mode → failure-attribution dict (always JSON-shaped).
    if strict:
        payload = verify_dag_strict(
            targets=list(targets) or None,
            claims=claims,
        )
        code, payload["message"] = judge(
            payload["is_verified"],
            len(payload["topological_order"]),
            named=payload["target_files"] if targets or claims else (),
            claims=count_claims() if claims else None,
        )
        # Compact JSON when --json explicit, else indent=2 for readability.
        indent = None if _json_mode(ctx) else 2
        click.echo(json.dumps(payload, indent=indent, default=str))
        finish(ctx, code, payload["message"], json_mode=True)

    # Non-strict: existing DAGVerification surface.
    if claims:
        result = verify_claims_dag(minimal=minimal, level=level)
    else:
        result = verify_dag(list(targets) or None, minimal=minimal, level=level)

    _report(
        ctx,
        result,
        "DAG",
        named=result.target_files if targets or claims else (),
        claims=count_claims() if claims else None,
    )


@click.command(cls=SpecCommand, help_spec=CLI_HELP["chain"])
@click.argument("target_file")
@click.option(
    "--minimal",
    is_flag=True,
    help="Verify only the file-level pruned graph (see `clew prune`).",
)
@click.option(
    "--level",
    default=1,
    show_default=True,
    type=click.IntRange(1, 2),
    help="Prune level with --minimal (1 on-path, 2 declared deps).",
)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def chain(
    ctx: click.Context, target_file: str, minimal: bool, level: int, as_json: bool
):
    """Verify the provenance chain that produced a target file.

    Walks backwards through every upstream session that contributed to
    TARGET_FILE and re-hashes each one. Exit 0: every run holds. 10: one does
    not, or no recorded run wrote the file. 1: the file does not exist.
    """
    from pathlib import Path

    import scitex_clew as clew

    if as_json:
        ctx.obj = ctx.obj or {}
        ctx.obj["json"] = True

    path = Path(target_file)
    if not path.exists():
        payload = {
            "error": f"File not found: {target_file}",
            "target_file": target_file,
        }
        if _json_mode(ctx):
            click.echo(json.dumps(payload, indent=2, default=str))
        else:
            click.echo(f"ERROR: file not found: {target_file}", err=True)
        ctx.exit(1)

    result = clew.chain(str(path.resolve()), minimal=minimal, level=level)
    code, message = judge(
        result.is_verified, len(result.runs), named=[result.target_file]
    )

    payload = {
        "message": message,
        "target_file": result.target_file,
        "status": result.status.value,
        "is_verified": result.is_verified,
        "chain_length": len(result.runs),
        "failed_runs_count": len(result.failed_runs),
        "runs": [
            {
                "session_id": r.session_id,
                "script_path": r.script_path,
                "status": r.status.value,
                "is_verified": r.is_verified,
                "mismatched_files": [f.path for f in r.mismatched_files],
                "missing_files": [f.path for f in r.missing_files],
                "external_inputs": [f.path for f in r.files if f.external],
                "missing_external_files": [f.path for f in r.missing_external_files],
            }
            for r in result.runs
        ],
        **_pruned_payload(result.pruned),
    }

    if _json_mode(ctx):
        click.echo(json.dumps(payload, indent=2, default=str))
        ctx.exit(code)

    icon = "OK" if result.is_verified else "FAIL"
    click.echo(
        f"[{icon}] chain target={result.target_file} "
        f"status={result.status.value} length={len(result.runs)}"
    )
    for r in result.runs:
        ficon = "OK" if r.is_verified else "!!"
        click.echo(
            f"  [{ficon}] {r.session_id} ({r.status.value})  {r.script_path or ''}"
        )
        if getattr(r, "provenance", "tracked") == "exception":
            reason = getattr(r, "exception_reason", None) or "no reason given"
            click.echo(f"       EXCEPTION (reason: {reason})")
        for f in getattr(r, "files", []):
            if getattr(f, "frozen", False):
                click.echo(f"       FROZEN (trusted hash, not re-read): {f.path}")
            _echo_external(f)
    finish(ctx, code, message, json_mode=False)


@click.command("prune", cls=SpecCommand, help_spec=CLI_HELP["prune"])
@click.argument("targets", nargs=-1)
@click.option(
    "--all-claims",
    is_flag=True,
    help="Prune to every current claim of the project (same as '*').",
)
@click.option(
    "--exclude",
    multiple=True,
    metavar="CLAIM",
    help="Leave out a claim id or pattern such as 's_*'. Repeatable.",
)
@click.option(
    "--timeout",
    type=click.FloatRange(min=0),
    default=600.0,
    show_default=True,
    help="Stop after this many seconds; 0 means no limit.",
)
@click.option(
    "--level",
    default=1,
    show_default=True,
    type=click.IntRange(0, 2),
    help="0 run-level closure, 1 on-path, 2 declared per-output deps.",
)
@click.option(
    "--compare",
    is_flag=True,
    help="Report node/edge counts at every level (0, 1, 2) instead.",
)
@click.option(
    "--keep-unread-config",
    is_flag=True,
    help="Keep config files a run loaded but never read (conservative graph).",
)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def prune_cmd(
    ctx: click.Context,
    targets,
    all_claims: bool,
    exclude,
    timeout: float,
    level: int,
    compare: bool,
    keep_unread_config: bool,
    as_json: bool,
):
    """Prune the provenance graph to the runs and files on a path to TARGETS.

    TARGETS are files, claim ids, id patterns, or ``paper.tex:L42`` locations.
    """
    from scitex_clew._cli._time_limit import time_limit

    if all_claims == bool(targets):
        raise click.UsageError("give TARGETS or --all-claims (one of the two)")
    with time_limit(timeout, "clew prune"):
        _prune(
            ctx,
            ["*"] if all_claims else list(targets),
            list(exclude),
            level,
            compare,
            keep_unread_config,
            as_json,
        )


def _prune(ctx, targets, exclude, level, compare, keep_unread_config, as_json):
    from scitex_clew._chain._prune import build_pruned_graph, compare_levels
    from scitex_clew._chain._prune_targets import _is_pattern, select_claim_targets

    if exclude or any(_is_pattern(t) for t in targets):
        try:
            targets, untraceable = select_claim_targets(targets, exclude)
        except ValueError as e:
            raise click.ClickException(str(e)) from e
        if not targets:
            raise click.ClickException("no selected claim can be traced")
        note = f"{len(targets)} targets"
        if untraceable:
            note += (
                f"; {len(untraceable)} left out, they rest on nothing that can be "
                f"traced: {', '.join(untraceable)}"
            )
        click.echo(note, err=True)

    if as_json:
        ctx.obj = ctx.obj or {}
        ctx.obj["json"] = True

    if compare:
        counts = compare_levels(list(targets), keep_unread_config=keep_unread_config)
        if _json_mode(ctx):
            click.echo(json.dumps({str(k): v for k, v in counts.items()}, indent=2))
            return
        for lvl, c in counts.items():
            click.echo(
                f"level {lvl}: runs={c['runs']} files={c['files']} "
                f"nodes={c['nodes']} edges={c['edges']}"
            )
        return

    sl = build_pruned_graph(
        list(targets), level=level, keep_unread_config=keep_unread_config
    )
    if _json_mode(ctx):
        click.echo(json.dumps(sl.to_dict(), indent=2, default=str))
        return
    c = sl.counts()
    click.echo(
        f"prune level={sl.level} runs={c['runs']} files={c['files']} "
        f"nodes={c['nodes']} edges={c['edges']}"
    )
    from scitex_clew._chain._prune_records import describe_script

    for sid in sl.runs:
        click.echo(f"  run {sid}  {describe_script(sl.scripts.get(sid))}")
        for p in sl.run_inputs.get(sid, []):
            tag = "  [EXTERNAL: outside the project, not bundled]"
            click.echo(f"    <- {p}{tag if p in sl.external else ''}")
        for p in sl.run_outputs.get(sid, []):
            click.echo(f"    -> {p}")
    for sid, paths in sl.dropped_outputs.items():
        click.echo(f"  dropped outputs of {sid}: {len(paths)}")
    for sid, paths in sl.dropped_inputs.items():
        click.echo(f"  dropped inputs of {sid}: {len(paths)}")
    for sid, paths in sl.unread_config.items():
        click.echo(f"  unread config of {sid} (left out): {len(paths)}")
    for sid, reason in sl.fallback_runs.items():
        click.echo(f"  level-2 fallback for {sid}: {reason}")
    env = sl.requirements()
    if env["packages"] or env["conflicts"]:
        click.echo(
            f"  ENVIRONMENT: {len(env['packages'])} package(s) to install: "
            + ", ".join(f"{d}=={v}" for d, v in env["packages"].items())
        )
    for dist, found in env["conflicts"].items():
        click.echo(f"  VERSION CONFLICT across runs: {dist} {found}")
    if env["unresolved_imports"]:
        click.echo(
            "  UNRESOLVED IMPORTS (no distribution owns them; not installable): "
            + ", ".join(f"{m} ({w})" for m, w in env["unresolved_imports"].items())
        )
    for f in sl.environment_findings():
        click.echo(
            f"  NOT REPRODUCIBLE FROM THE RECORD: {f['distribution']}=="
            f"{f['version']} [{f['kind']}] {f['message']}"
        )
    if env["runs_without_provenance"]:
        click.echo(
            f"  no install provenance for {len(env['runs_without_provenance'])} "
            "run(s) (scitex-session < 0.5.0): their packages cannot be checked: "
            + ", ".join(env["runs_without_provenance"])
        )
    if env["runs_without_environment"]:
        click.echo(
            f"  no package record for {len(env['runs_without_environment'])} run(s): "
            + ", ".join(env["runs_without_environment"])
        )
    required = sl.required_external()
    if required:
        click.echo(
            f"  REQUIRED BUT NOT BUNDLED: {len(required)} external input(s) must "
            "exist at these paths with these hashes to re-run:"
        )
        for item in required:
            via = f"  (via {item['via']})" if item["via"] else ""
            click.echo(f"    {item['path']}  sha256={item['hash']}{via}")
    links = sl.required_links()
    if links:
        click.echo(
            f"  SYMLINKS TO RECREATE: {len(links)} (the run opened these paths):"
        )
        for item in links:
            where = "" if item.get("in_project") else "  [target outside the project]"
            click.echo(f"    {item['link']} -> {item['recreate']}{where}")


@click.command("rerun-dag", cls=SpecCommand, help_spec=CLI_HELP["rerun_dag"])
@click.option(
    "--target",
    "targets",
    multiple=True,
    help="Target file(s). Repeat for multiple. Omit to rerun the whole DAG.",
)
@click.option(
    "--timeout",
    type=int,
    default=300,
    help="Maximum execution time per session in seconds (default: 300).",
)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def rerun_dag(ctx: click.Context, targets, timeout: int, as_json: bool):
    """Re-execute the DAG in a sandbox and compare outputs (slow, thorough).

    Originals are never overwritten. Exit 0: every run was reproduced. 10: one
    was not, or nothing was run.
    """
    import scitex_clew as clew

    if as_json:
        ctx.obj = ctx.obj or {}
        ctx.obj["json"] = True

    result = clew.rerun_dag(list(targets) or None, timeout=timeout)
    _report(
        ctx,
        result,
        "rerun-dag",
        named=result.target_files if targets else (),
        rerun=True,
    )


@click.command("rerun-claims", cls=SpecCommand, help_spec=CLI_HELP["rerun_claims"])
@click.option(
    "--file-path", "file_path", default=None, help="Filter claims by manuscript path."
)
@click.option(
    "--type",
    "claim_type",
    default=None,
    type=click.Choice(["statistic", "figure", "table", "text", "value"]),
    help="Filter claims by type.",
)
@click.option(
    "--timeout",
    type=int,
    default=300,
    help="Maximum execution time per session in seconds (default: 300).",
)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def rerun_claims(
    ctx: click.Context,
    file_path,
    claim_type,
    timeout: int,
    as_json: bool,
):
    """Re-execute every claim-backing session in a sandbox and compare.

    Exit 0: every run was reproduced. 10: one was not, or nothing was run.
    20: no claim is registered (for the given filters).

    \b
    Example:
      clew rerun-claims --type statistic --json
    """
    import scitex_clew as clew

    if as_json:
        ctx.obj = ctx.obj or {}
        ctx.obj["json"] = True

    result = clew.rerun_claims(
        file_path=file_path, claim_type=claim_type, timeout=timeout
    )
    _report(
        ctx,
        result,
        "rerun-claims",
        named=result.target_files,
        claims=count_claims(file_path=file_path, claim_type=claim_type),
        rerun=True,
    )


# EOF
