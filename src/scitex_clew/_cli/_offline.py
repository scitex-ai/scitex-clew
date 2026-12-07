#!/usr/bin/env python3
"""`clew offline-run {write,validate,ingest}` — steps computed where no store was reachable.

See :mod:`scitex_clew._offline`. ``write`` and ``validate`` never open a store,
so they run on the remote host; ``ingest`` records the run in this host's
store as an ``exception`` node.

Exit codes: ``0`` = ok; ``1`` = the manifest is malformed or inconsistent;
``2`` = usage error.
"""

from __future__ import annotations

import json as _json

import click
from scitex_dev.ecosystem import CliHelp, Example, SpecCommand, SpecGroup

_FORMAT_NOTE = (
    "manifest.yaml: step, reason (required); strictness: exception; "
    "project_root; host/job/partition; started_at/finished_at; status; "
    "code {script, script_sha256, script_last_commit, repo_head, "
    "script_dirty}; config [{path, sha256}]; n_<inputs|outputs|role> "
    "counts (checked); files_csv (default files.csv). files.csv columns: "
    "role, kind (input|output), path (project-relative; absolute = outside "
    "the project), size, mtime (epoch or ISO), sha256 (empty = identified "
    "by size only, reported as weaker)."
)


_YES_OPTION = click.option(
    "-y",
    "--yes",
    "yes",
    is_flag=True,
    help="Confirmation flag retained for audit-cli compliance (never prompts).",
)


def _json_mode(ctx: click.Context, as_json: bool) -> bool:
    while ctx is not None:
        if ctx.obj and ctx.obj.get("json"):
            return True
        ctx = ctx.parent
    return as_json


def _echo_json(payload) -> None:
    click.echo(_json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def _pairs(values: tuple[str, ...], option: str) -> dict[str, list[str]]:
    """``ROLE=PATH`` options -> ``{role: [paths]}``."""
    out: dict[str, list[str]] = {}
    for item in values:
        role, sep, path = item.partition("=")
        if not sep or not role or not path:
            raise click.UsageError(f"{option} expects ROLE=PATH, got {item!r}")
        out.setdefault(role, []).append(path)
    return out


@click.group(
    "offline-run",
    cls=SpecGroup,
    help_spec=CliHelp(
        summary="Record steps computed where no Clew store was reachable (HPC, other hosts).",
        description=(
            "An offline run is linked into the claim graph as an 'exception' node "
            "with its declared reason: raw data -> offline step -> local sessions "
            "-> claims. Verification checks the hashes of its declared files that "
            "are present here and never re-runs it; claims downstream of it verify "
            "as 'exception' (the lowest passing level), not 'verified'.",
            _FORMAT_NOTE,
        ),
        examples=(
            Example(
                "{prog} offline-run write --out run_manifest --step calc_pac "
                "--reason 'GPU job on the cluster' --script scripts/calc_pac.py "
                "--input raw=data/raw --output pac=data/pac"
            ),
            Example("{prog} offline-run validate run_manifest/manifest.yaml"),
            Example("{prog} offline-run ingest run_manifest/manifest.yaml --json"),
        ),
    ),
)
def offline_run() -> None:
    """Offline runs: write a manifest remotely, validate it, ingest it here."""


@offline_run.command(
    "write",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Hash the declared files and write manifest.yaml + files.csv (no store).",
        description=(
            "Run at the end of the job, on the host where it ran. Directories "
            "contribute every file under them. Outputs are always hashed (their "
            "sha256 links downstream sessions to this run); --no-hash-inputs "
            "records inputs by size and mtime only.",
        ),
        examples=(
            Example(
                "{prog} offline-run write --out run_manifest --step calc_pac "
                "--reason 'GPU PAC on the cluster; no store there' "
                "--script scripts/calc_pac.py --config config/PAC.yaml "
                "--input raw_ecog=data/raw --output pac_db=data/pac_db --no-hash-inputs"
            ),
        ),
    ),
)
@click.option("--out", "out", required=True, type=click.Path(file_okay=False),
              help="Directory to write manifest.yaml and files.csv into.")  # fmt: skip
@click.option("--step", required=True, help="Name of the step.")
@click.option(
    "--reason", required=True, help="Why it cannot be re-run where claims are verified."
)
@click.option(
    "--input",
    "inputs",
    multiple=True,
    help="ROLE=PATH (file or directory); repeatable.",
)
@click.option(
    "--output",
    "outputs",
    multiple=True,
    help="ROLE=PATH (file or directory); repeatable.",
)
@click.option("--script", type=click.Path(dir_okay=False), default=None,
              help="The script that ran (sha256 and git commit recorded).")  # fmt: skip
@click.option("--config", "configs", multiple=True, type=click.Path(dir_okay=False),
              help="A config file the step read; repeatable.")  # fmt: skip
@click.option("--project-root", type=click.Path(file_okay=False), default=None,
              help="Root the paths are written relative to (default: cwd).")  # fmt: skip
@click.option(
    "--no-hash-inputs", is_flag=True, help="Record inputs by size/mtime only."
)
@click.option("--started-at", default=None, help="ISO start time of the computation.")
@click.option(
    "--status", default="success", show_default=True, help="success or failed."
)
@click.option(
    "--dry-run", is_flag=True, help="List what would be declared; hash and write nothing."
)
@_YES_OPTION
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def write(
    ctx,
    out,
    step,
    reason,
    inputs,
    outputs,
    script,
    configs,
    project_root,
    no_hash_inputs,
    started_at,
    status,
    dry_run,
    yes,
    as_json,
) -> None:
    """Write an offline-run manifest for the files of a finished job."""
    del yes
    from .._offline import read_offline_manifest, write_offline_manifest

    if not outputs:
        raise click.UsageError("declare at least one --output ROLE=PATH")
    if dry_run:
        _echo_dry_run(ctx, as_json, out, project_root, inputs, outputs)
        return
    try:
        manifest = write_offline_manifest(
            out,
            step=step,
            reason=reason,
            inputs=_pairs(inputs, "--input"),
            outputs=_pairs(outputs, "--output"),
            script=script,
            config=configs,
            project_root=project_root,
            hash_inputs=not no_hash_inputs,
            started_at=started_at,
            status=status,
        )
    except FileNotFoundError as exc:
        raise click.ClickException(str(exc)) from exc
    run = read_offline_manifest(manifest)
    payload = {
        "manifest": str(manifest),
        "counts": run.counts(),
        "warnings": run.warnings,
    }
    if _json_mode(ctx, as_json):
        _echo_json(payload)
        return
    click.echo(f"[WRITTEN] {manifest} ({run.counts()['input']} input(s), "
               f"{run.counts()['output']} output(s))")  # fmt: skip
    for w in run.warnings:
        click.echo(f"  warning: {w}")


def _echo_dry_run(ctx, as_json, out, project_root, inputs, outputs) -> None:
    """``write --dry-run``: the files that would be declared, per role."""
    import os
    from pathlib import Path

    from .._offline._write import _expand

    root = Path(project_root or os.getcwd()).resolve()
    counts: dict[str, int] = {}
    try:
        for kind, values in (("input", inputs), ("output", outputs)):
            for role, paths in _pairs(values, f"--{kind}").items():
                n = len(_expand(paths, root))
                counts[kind] = counts.get(kind, 0) + n
                counts[role] = counts.get(role, 0) + n
    except FileNotFoundError as exc:
        raise click.ClickException(str(exc)) from exc
    payload = {"manifest": str(Path(out) / "manifest.yaml"), "counts": counts, "dry_run": True}
    if _json_mode(ctx, as_json):
        _echo_json(payload)
        return
    click.echo(f"DRY RUN — would write {payload['manifest']}")
    for name, n in counts.items():
        click.echo(f"  {name}: {n}")


@offline_run.command(
    "validate",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Parse and check an offline-run manifest without touching any store.",
        description=(_FORMAT_NOTE,),
        examples=(
            Example("{prog} offline-run validate run_manifest/manifest.yaml --json"),
        ),
    ),
)
@click.argument("manifest", type=click.Path(exists=True))
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def validate(ctx, manifest, as_json) -> None:
    """Validate a manifest: required fields, sha256 format, n_* counts."""
    from .._offline import OfflineManifestError, read_offline_manifest

    try:
        run = read_offline_manifest(manifest)
    except OfflineManifestError as exc:
        if _json_mode(ctx, as_json):
            _echo_json({"ok": False, "error": str(exc)})
        else:
            click.echo(f"[INVALID] {exc}", err=True)
        ctx.exit(1)
    payload = {
        "ok": True,
        "session_id": run.session_id,
        "step": run.step,
        "exception_reason": run.exception_reason(),
        "counts": run.counts(),
        "weak_inputs": sum(1 for f in run.inputs if f.weak),
        "warnings": run.warnings,
    }
    if _json_mode(ctx, as_json):
        _echo_json(payload)
        return
    click.echo(f"[OK] {run.step} -> {run.session_id}")
    click.echo(f"  reason: {payload['exception_reason']}")
    for name, n in payload["counts"].items():
        click.echo(f"  {name}: {n}")
    for w in run.warnings:
        click.echo(f"  warning: {w}")


@offline_run.command(
    "ingest",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Record an offline run in this host's store as an 'exception' run node.",
        description=(
            "Paths are resolved against THIS host's project root. Re-ingesting the "
            "same manifest + file list updates the same node (its id is derived from "
            "their content). Lineage to downstream sessions is resolved when "
            "verifying, so ingest order does not matter.",
        ),
        examples=(
            Example("{prog} offline-run ingest run_manifest/manifest.yaml"),
            Example("{prog} offline-run ingest run_manifest --dry-run --json"),
        ),
    ),
)
@click.argument("manifest", type=click.Path(exists=True))
@click.option("--project-root", type=click.Path(file_okay=False, exists=True), default=None,
              help="This host's project root (default: resolved from cwd).")  # fmt: skip
@click.option("--dry-run", is_flag=True, help="Check and summarise; write nothing.")
@_YES_OPTION
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def ingest(ctx, manifest, project_root, dry_run, yes, as_json) -> None:
    """Ingest an offline-run manifest."""
    del yes
    from .._offline import OfflineManifestError, ingest_offline_run

    try:
        summary = ingest_offline_run(
            manifest, project_root=project_root, dry_run=dry_run
        )
    except OfflineManifestError as exc:
        if _json_mode(ctx, as_json):
            _echo_json({"ok": False, "error": str(exc)})
        else:
            click.echo(f"[INVALID] {exc}", err=True)
        ctx.exit(1)
    if _json_mode(ctx, as_json):
        _echo_json(summary)
        return
    verb = "DRY RUN — would ingest" if dry_run else "[INGESTED]"
    click.echo(f"{verb} {summary['step']} as {summary['session_id']} (exception)")
    click.echo(f"  reason: {summary['exception_reason']}")
    counts = summary["counts"]
    click.echo(
        f"  {counts['input']} input(s), {counts['output']} output(s); "
        f"{summary['present_here']} present here, {summary['absent_here']} not "
        f"on this host (taken as declared)"
    )
    if summary["weak_inputs"]:
        click.echo(f"  {summary['weak_inputs']} input(s) identified by size only")
    if summary["external_files"]:
        click.echo(f"  {summary['external_files']} file(s) outside the project root")
    for w in summary["warnings"]:
        click.echo(f"  warning: {w}")


@click.command(
    "declare-exception",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Declare a recorded run a step that is not re-run, with a reason (exception).",
        description=(
            "For a run in this project's store — recorded on another machine into the "
            "same store, or merged in with `clew records import --rebase` — that cannot "
            "be re-run where claims are verified. Its files present here are still "
            "hash-checked; files not on this host stand as declared; `clew rerun` never "
            "executes it; claims downstream read 'exception' with the reason.",
        ),
        examples=(
            Example(
                "{prog} declare-exception 2026Y-12M-01D-10h00m00s_GPU1 "
                "--reason 'GPU computation is heavy; rerunning it under Clew is impractical'"
            ),
            Example("{prog} declare-exception <session_id> --reason '...' --dry-run --json"),
        ),
    ),
)
@click.argument("session_id")
@click.option("--reason", required=True, help="Why this step is not re-run where claims are verified.")
@click.option("--dry-run", is_flag=True, help="Report what would change; write nothing.")
@_YES_OPTION
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def declare_exception_cmd(ctx, session_id, reason, dry_run, yes, as_json) -> None:
    """Declare a recorded run an exception (not re-run), with a reason."""
    del yes
    from .._offline import declare_exception

    try:
        result = declare_exception(session_id, reason, dry_run=dry_run)
    except (ValueError, LookupError) as exc:
        raise click.ClickException(str(exc)) from exc
    if _json_mode(ctx, as_json):
        _echo_json(result)
        return
    verb = "DRY RUN — would declare" if dry_run else "[DECLARED]"
    click.echo(f"{verb} {session_id} an exception (was {result['previous_provenance']})")
    click.echo(f"  reason: {reason}")


@click.command(
    "declare-withheld",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Declare an input withheld: real content private, a stand-in published.",
        description=(
            "Run where the real file is (its sha256 is computed), or pass --sha256 of "
            "the real content. Every recorded run that read exactly those bytes is "
            "marked. Where the real file is present it is hash-checked as usual; where "
            "it is absent or a stand-in, the run reads as an exception with the reason "
            "and claims downstream read 'exception' instead of failing.",
        ),
        examples=(
            Example(
                "{prog} declare-withheld config/recordings.yaml "
                "--reason 'withheld for privacy (data agreement)'"
            ),
            Example("{prog} declare-withheld config/recordings.yaml --reason '...' --dry-run --json"),
        ),
    ),
)
@click.argument("path", type=click.Path(dir_okay=False))
@click.option("--reason", required=True, help="Why the real content is withheld.")
@click.option("--sha256", default=None, help="sha256 of the real content (default: computed from PATH).")
@click.option("--dry-run", is_flag=True, help="List the runs that would be marked; write nothing.")
@_YES_OPTION
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def declare_withheld_cmd(ctx, path, reason, sha256, dry_run, yes, as_json) -> None:
    """Declare an input withheld (real content kept private), with a reason."""
    del yes
    from .._offline import declare_withheld

    try:
        result = declare_withheld(path, reason, sha256=sha256, dry_run=dry_run)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    if _json_mode(ctx, as_json):
        _echo_json(result)
        return
    verb = "DRY RUN — would declare" if dry_run else "[DECLARED]"
    click.echo(f"{verb} {result['path']} withheld ({len(result['runs'])} run(s))")
    click.echo(f"  reason: {reason}")
    if result["skipped"]:
        click.echo(f"  {len(result['skipped'])} run(s) read other content there: not marked")


__all__ = ["declare_exception_cmd", "declare_withheld_cmd", "offline_run"]

# EOF
