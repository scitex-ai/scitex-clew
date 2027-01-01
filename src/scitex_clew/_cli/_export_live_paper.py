#!/usr/bin/env python3
"""`clew export-live-paper` — write a Live Paper bundle for a compiled manuscript.

The bundle is the directory scitex-live-paper renders: the manuscript, the
claims (``claims.json``), their evidence report and the figure files of
figure claims (see :mod:`scitex_clew._evidence_provider._live_paper_bundle`). Like
``export-evidence`` this is an export, not a gate: it exits 0 when the bundle
was written, whatever the claims' states are. ``--strict`` makes one thing a
gate: it exits 1 when a figure claim was left without its image in ``figz/``
(the reader would show "Figure unavailable").

A scitex-writer project's compiled supplement
(``02_supplementary/supplementary.pdf`` beside ``01_manuscript/``) is bundled
with its claim positions and citation verdicts; ``--supplementary PATH``
names another one, ``--no-supplementary`` leaves it out.
"""

from __future__ import annotations

import json as _json
from pathlib import Path

import click
from scitex_dev.ecosystem import SpecCommand

from ._help_specs import CLI_HELP


@click.command(
    "export-live-paper", cls=SpecCommand, help_spec=CLI_HELP["export_live_paper"]
)
@click.option(
    "--manuscript",
    "manuscript",
    required=True,
    type=click.Path(dir_okay=False, exists=True),
    help="The compiled manuscript (.pdf, or .tex).",
)
@click.option(
    "--supplementary",
    "supplementary",
    default=None,
    type=click.Path(dir_okay=False, exists=True),
    help="The compiled supplementary PDF (default: a scitex-writer "
    "project's 02_supplementary/supplementary.pdf, when it exists).",
)
@click.option(
    "--no-supplementary",
    "no_supplementary",
    is_flag=True,
    help="Bundle no supplementary PDF.",
)
@click.option(
    "--out",
    "out",
    required=True,
    type=click.Path(file_okay=False),
    help="Bundle directory to write (replaced as a whole when it exists).",
)
@click.option(
    "--project-root",
    "project_root",
    default=".",
    show_default=True,
    type=click.Path(file_okay=False, exists=True),
    help="The clew project whose registered claims the bundle carries.",
)
@click.option(
    "--no-claims",
    "no_claims",
    is_flag=True,
    help="Write the manuscript with no claims and touch no store.",
)
@click.option(
    "--strict",
    "strict",
    is_flag=True,
    help="Exit 1 when a figure claim is left without its image in figz/, or a "
    "claim position or citation file was written for another PDF.",
)
@click.option(
    "--with-drawings",
    "with_drawings",
    is_flag=True,
    help="Also pre-render each claim's graph as SVG in the evidence report "
    "(for offline viewers that cannot draw; makes it much larger).",
)
@click.option(
    "--repository-url",
    "repository_url",
    default=None,
    help="Web address for the commit/history links in source-version.json. "
    "It must match origin (the default). Links require git.public and a "
    "locally known origin branch containing the commit.",
)
@click.option(
    "--dry-run",
    "dry_run",
    is_flag=True,
    help="Print what WOULD be written; write nothing.",
)
@click.option(
    "-y",
    "--yes",
    "yes",
    is_flag=True,
    help="Confirmation flag retained for §2 audit-cli compliance (no-op here).",
)
@click.option(
    "--json", "as_json", is_flag=True, help="Emit JSON (also accepted at top level)."
)
@click.pass_context
def export_live_paper(
    ctx: click.Context,
    manuscript: str,
    supplementary: str | None,
    no_supplementary: bool,
    out: str,
    project_root: str,
    no_claims: bool,
    strict: bool,
    with_drawings: bool,
    repository_url: str | None,
    dry_run: bool,
    yes: bool,
    as_json: bool,
) -> None:
    """Write a Live Paper bundle (manuscript, claims, evidence report, figures)."""
    del yes  # accepted for §2 compliance
    json_mode = as_json or bool(ctx.obj and ctx.obj.get("json"))
    root = str(Path(project_root).resolve())
    if supplementary and no_supplementary:
        raise click.UsageError(
            "--supplementary and --no-supplementary exclude each other"
        )
    supplement = False if no_supplementary else supplementary
    if dry_run:
        preview = {
            "dry_run": True,
            "manuscript": manuscript,
            "supplementary": supplement,
            "out": out,
            "project_root": root,
            "claims": not no_claims,
            "with_drawings": with_drawings,
        }
        if json_mode:
            click.echo(_json.dumps(preview, indent=2))
        else:
            click.echo(f"DRY RUN — would write a Live Paper bundle -> {out}")
        return

    from scitex_clew._evidence_provider._live_paper_bundle import (
        FIGURE_SUFFIXES,
        export_live_paper_bundle,
    )

    result = export_live_paper_bundle(
        out,
        manuscript=manuscript,
        project_root=root,
        claims=not no_claims,
        with_drawings=with_drawings,
        supplementary=supplement,
        repository_url=repository_url,
    )
    missing = result.get("figures_missing") or []
    ignored = result.get("sidecars_ignored") or []
    if json_mode:
        click.echo(_json.dumps(result, indent=2))
    else:
        click.echo(
            f"[EXPORTED] Live Paper bundle: {result['claims']} claim(s), "
            f"{len(result['figures'])} figure(s) -> {result['path']}"
        )
        if result.get("supplementary"):
            click.echo(
                f"[EXPORTED] Supplement: {result['supplementary']} (claim "
                f"positions: {'yes' if result['supplementary_anchors'] else 'no'}, "
                "citation verdicts: "
                f"{'yes' if result['supplementary_citation_verification'] else 'no'})"
            )
        version = result.get("source_version")
        if version:
            click.echo(f"[EXPORTED] Source version: {version['summary']['en']}")
            if version.get("history_url"):
                click.echo(f"           History: {version['history_url']}")
        if missing:
            click.echo(
                f"[WARN] {len(missing)} figure claim(s) without an image in "
                f"figz/ (source missing, outside the project, a link, or not "
                f"{'/'.join(FIGURE_SUFFIXES)}): {', '.join(missing)}",
                err=True,
            )
        if ignored:
            click.echo(
                f"[WARN] left out, not written for this PDF: {', '.join(ignored)}. "
                "The reader will not mark claims or citations from them; "
                "compile again, then export.",
                err=True,
            )
    if strict and (missing or ignored):
        ctx.exit(1)


# EOF
