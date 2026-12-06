#!/usr/bin/env python3
"""`clew export-tex` — write the manuscript's provenance marks (clew_rendered.tex).

scitex-writer runs this at every compile; its ``clew_presentation.tex`` turns
the file into the "Provenance marks" box, the claims badge and the coloured
underlines. See :mod:`scitex_clew._claim._manuscript_tex` for the contract.
"""

from __future__ import annotations

import json as _json

import click
from scitex_dev.ecosystem import CliHelp, Example, SpecCommand


@click.command(
    "export-tex",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Write the manuscript's provenance marks (00_shared/clew_rendered.tex).",
        description=(
            "Re-verifies every claim (unless --no-verify), then writes the TeX "
            "include scitex-writer renders as the 'Provenance marks' box: the "
            "explanation, the claim counts, and each claim's value, status, "
            "colour and source. Writer runs this at every compile."
        ),
        examples=(
            Example("{prog} export-tex"),
            Example("{prog} export-tex --path paper/00_shared/clew_rendered.tex"),
            Example("{prog} export-tex --no-verify --json"),
        ),
    ),
)
@click.option(
    "--path",
    "path",
    default=None,
    help="Output file (default: <project>/00_shared/clew_rendered.tex).",
)
@click.option(
    "--verify/--no-verify",
    "verify",
    default=True,
    help="Re-verify every claim first so the marks show this compile's state.",
)
@click.option("--strict", is_flag=True, help="Verify in strict mode (needs lineage).")
@click.option(
    "--dry-run", "dry_run", is_flag=True, help="Print the target; write nothing."
)
@click.option(
    "-y",
    "--yes",
    "yes",
    is_flag=True,
    help="Confirmation flag retained for audit-cli compliance (never prompts).",
)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON.")
@click.pass_context
def export_tex(
    ctx: click.Context,
    path,
    verify: bool,
    strict: bool,
    dry_run: bool,
    yes: bool,
    as_json: bool,
) -> None:
    """Write clew_rendered.tex for scitex-writer's provenance marks."""
    del yes
    json_mode = as_json or bool(ctx.obj and ctx.obj.get("json"))
    if dry_run:
        target = path or "<project>/00_shared/clew_rendered.tex"
        if json_mode:
            click.echo(_json.dumps({"dry_run": True, "path": str(target)}))
        else:
            click.echo(f"DRY RUN — would write provenance marks -> {target}")
        return
    from scitex_clew import export_manuscript_tex

    out = export_manuscript_tex(path=path, verify=verify, strict=strict)
    if json_mode:
        click.echo(_json.dumps({"path": str(out), "verified": verify}))
    else:
        click.echo(f"[EXPORTED] provenance marks -> {out}")


# EOF
