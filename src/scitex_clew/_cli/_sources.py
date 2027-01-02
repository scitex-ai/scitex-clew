#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CLI for the registered-source whitelist: register / list / unregister.

``clew register-source`` is the ONE sanctioned, human-run WRITE path for the
manifest (verify/export only ever read it). See :mod:`scitex_clew._sources`.
"""

from __future__ import annotations

import json

import click

from scitex_dev.ecosystem import SpecCommand, SpecGroup
from ._help_specs import CLI_HELP

from ._claim import _json_mode


@click.command("register-source", cls=SpecCommand, help_spec=CLI_HELP['register_source_cmd'])
@click.argument("files", nargs=-1, required=False, type=click.Path(exists=True))
@click.option(
    "--from-list",
    "from_list",
    type=click.Path(exists=True, dir_okay=False),
    help="Read source paths from a file (one path per line; # comments + blank lines skipped).",
)
@click.option(
    "--sources-path",
    "sources_path",
    type=click.Path(),
    help="Manifest path to write (default: the resolved signed/sources.json).",
)
@click.option(
    "--every-start/--any-start",
    "every_start",
    default=None,
    help="Ask that EVERY file a claim's chain starts from is in the list and "
    "unchanged (--every-start), or only one of them (--any-start, the default). "
    "Without either, the list keeps its rule.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what WOULD be pinned without writing the manifest.",
)
@click.option(
    "--yes",
    "-y",
    "assume_yes",
    is_flag=True,
    help="Skip the confirmation prompt (non-interactive).",
)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def register_source_cmd(
    ctx: click.Context,
    files,
    from_list,
    sources_path,
    every_start,
    dry_run: bool,
    assume_yes: bool,
    as_json: bool,
):
    """Register FILE(s) as trusted sources (idempotent; hash-pinned).

    Computes each file's sha256 and writes/updates a {path, sha256} entry in the
    manifest (default: the resolved signed/sources.json). Re-registering a path
    updates its hash. Paths may be given as arguments and/or via
    --from-list <file> (one path per line; # comments + blank lines skipped) —
    so a human-editable path list compiles straight into the signable JSON
    manifest. The sanctioned human WRITE path — verify/export never write it.
    """
    from pathlib import Path

    from .._sources import full_sha256, list_sources, register_source

    paths = [str(f) for f in files]
    if from_list:
        for line in Path(from_list).read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                paths.append(line)
    if not paths:
        raise click.ClickException(
            "no sources given — pass FILE(s) and/or --from-list <file>."
        )
    missing = [p for p in paths if not Path(p).exists()]
    if missing:
        raise click.ClickException(
            "source path(s) not found: " + ", ".join(missing)
        )

    if as_json:
        ctx.obj = ctx.obj or {}
        ctx.obj["json"] = True

    if dry_run:
        planned = [{"path": p, "sha256": full_sha256(p)} for p in paths]
        if _json_mode(ctx):
            plan = {"dry_run": True, "would_register": planned}
            if every_start is not None:
                plan["every_start"] = every_start
            click.echo(json.dumps(plan, indent=2))
            return
        click.echo(f"[DRY-RUN] would register {len(paths)} source(s):")
        if every_start is not None:
            asked = "every start" if every_start else "only one start"
            click.echo(f"  the list would ask that {asked} of a chain is registered")
        for p in planned:
            click.echo(f"  {p['path']}  {p['sha256'][:12]}...")
        return

    path = register_source(
        paths, sources_path=sources_path, every_start=every_start
    )
    entries = list_sources(sources_path=sources_path)

    if _json_mode(ctx):
        click.echo(
            json.dumps(
                {"manifest": str(path), "registered": len(paths), "sources": entries},
                indent=2,
                default=str,
            )
        )
        return
    click.secho(f"[OK] registered {len(paths)} source(s) -> {path}", fg="green")
    _say_unsigned(path)
    for e in entries:
        click.echo(f"  {e['reason']:<9} {e['path']}  {e['sha256'][:12]}...")


def _say_unsigned(path) -> None:
    """A changed list lost its signature; under a signing.pub nothing counts then."""
    from .._sources import load_sources_manifest

    manifest = load_sources_manifest(path)
    if manifest is not None and manifest.signing_enforced and not manifest.trusted:
        click.secho(
            "[!] The list is no longer signed, so every claim is unsourced until "
            "its author signs it again: clew sign",
            fg="yellow",
            err=True,
        )


@click.command("list-sources", cls=SpecCommand, help_spec=CLI_HELP['list_sources_cmd'])
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def list_sources_cmd(ctx: click.Context, as_json: bool):
    """List registered sources with a validity check (OK / TAMPERED / MISSING)."""
    from .._sources import load_sources_manifest

    if as_json:
        ctx.obj = ctx.obj or {}
        ctx.obj["json"] = True

    manifest = load_sources_manifest()
    entries = [e.to_dict() for e in manifest.entries] if manifest is not None else []
    strict = manifest is not None and manifest.every_start
    if _json_mode(ctx):
        listing = {"count": len(entries), "sources": entries}
        if strict:
            listing["every_start"] = True
        click.echo(json.dumps(listing, indent=2))
        return
    if not entries:
        why = manifest.problem if manifest is not None else ""
        click.echo(why or "no registered sources (gate inactive)")
        return
    if strict:
        click.echo("every start of a chain must be one of these:")
    for e in entries:
        click.echo(f"  {e['reason']:<9} {e['path']}  {e['sha256'][:12]}...")


@click.command("unregister-source", cls=SpecCommand, help_spec=CLI_HELP['unregister_source_cmd'])
@click.argument("files", nargs=-1, required=True)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what WOULD be removed without writing the manifest.",
)
@click.option(
    "--yes",
    "-y",
    "assume_yes",
    is_flag=True,
    help="Skip the confirmation prompt (non-interactive).",
)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def unregister_source_cmd(
    ctx: click.Context, files, dry_run: bool, assume_yes: bool, as_json: bool
):
    """Remove FILE(s) from the registered-source manifest (idempotent)."""
    from .._sources import list_sources, unregister_source

    if as_json:
        ctx.obj = ctx.obj or {}
        ctx.obj["json"] = True

    if dry_run:
        if _json_mode(ctx):
            click.echo(
                json.dumps({"dry_run": True, "would_unregister": list(files)}, indent=2)
            )
            return
        click.echo(f"[DRY-RUN] would unregister {len(files)} source(s):")
        for f in files:
            click.echo(f"  {f}")
        return

    path = unregister_source(list(files))
    entries = list_sources()
    if _json_mode(ctx):
        click.echo(
            json.dumps(
                {"manifest": str(path), "sources": entries}, indent=2, default=str
            )
        )
        return
    click.echo(f"[OK] unregistered {len(files)} source(s) -> {path}")


@click.command("grounding", cls=SpecCommand, help_spec=CLI_HELP['grounding_cmd'])
@click.argument("claim_location")
@click.option(
    "--workdir",
    "workdir",
    default=".",
    show_default=True,
    help="Directory the clew DB + sources manifest are resolved under.",
)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def grounding_cmd(ctx: click.Context, claim_location: str, workdir: str, as_json: bool):
    """Per-claim grounding verdict for CLAIM_LOCATION (claim_id or file.tex:L42).

    Thin CLI wrapper around ``scitex_clew.is_claim_grounded`` — richer than a
    bare pass/fail bit: reports WHY (``reason``), the matched registered
    source (if any), and an actionable ``fix_hint``. This is the primitive a
    live inline editor (e.g. scitex-writer's SSOT paper editor) polls per
    claim.
    """
    from .._sources import is_claim_grounded

    verdict = is_claim_grounded(claim_location, workdir=workdir)

    if as_json:
        ctx.obj = ctx.obj or {}
        ctx.obj["json"] = True
    if _json_mode(ctx):
        click.echo(json.dumps(verdict, indent=2))
        return

    color = "green" if verdict["grounded"] else "red"
    if verdict["reason"] == "no_manifest":
        color = "yellow"
    click.secho(
        f"[{'GROUNDED' if verdict['grounded'] else 'NOT GROUNDED'}] "
        f"{verdict['claim_id']} — {verdict['reason']}",
        fg=color,
    )
    if verdict["matched_source"]:
        click.echo(
            f"  matched: {verdict['matched_source']['path']}  "
            f"{verdict['matched_source']['sha256'][:12]}..."
        )
    if verdict["fix_hint"]:
        click.echo(f"  fix: {verdict['fix_hint']}")
    if verdict.get("unlisted_settings"):
        named = ", ".join(verdict["unlisted_settings"])
        click.echo(f"  settings read and not in the list (no data, look at them): {named}")


# EOF
