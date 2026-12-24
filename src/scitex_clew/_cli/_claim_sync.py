#!/usr/bin/env python3
"""``clew claim sync`` — make a claims file the current claim set of one registrar.

Mirrors :func:`scitex_clew.sync_claims`. Registered on the ``claim`` group in
``_claim.py``. Respects the top-level ``--json`` flag.
"""

from __future__ import annotations

import click
from scitex_dev.ecosystem import CliHelp, Example, SpecCommand

from ._claim_mutate import _emit

CLAIM_SYNC_HELP = CliHelp(
    summary="Register a claims file as one registrar's current claim set.",
    description=(
        "Registers or updates every claim in --from, then withdraws the claims\n"
        "the same --registrar registered for the same --document that are no\n"
        "longer in the file. Claims of other registrars or documents, and claims\n"
        "registered without a registrar, are never changed.",
        "A withdrawn claim keeps its history (status 'withdrawn', row hidden) and\n"
        "drops out of claims.json and the totals; syncing it again restores it.",
        "--from is YAML or JSON: a list of claims, or a mapping with a 'claims'\n"
        "list. Each claim takes add_claim's keys (file_path, claim_type,\n"
        "claim_id, line_number, claim_value, source_file, value, source_keys,\n"
        "tolerance, metadata, source_references, supports). Give each claim a stable claim_id. Relative paths\n"
        "resolve against --project-root (default: the current directory).",
        "Exit code 1 when a claim id in the file belongs to another owner\n"
        "(reported under conflicts, left untouched).",
    ),
    examples=(
        Example(
            "{prog} claim sync --registrar my-paper --document manuscript "
            "--from claims.yaml",
            "",
        ),
        Example(
            "{prog} claim sync --registrar my-paper --document manuscript "
            "--from claims.yaml --dry-run",
            "",
        ),
    ),
)


def register_sync_command(claim_group) -> None:
    """Attach ``sync`` onto *claim_group*."""

    @claim_group.command("sync", cls=SpecCommand, help_spec=CLAIM_SYNC_HELP)
    @click.option("--registrar", required=True, help="Who registers this claim set.")
    @click.option(
        "--document", required=True, help="The document the claims belong to."
    )
    @click.option(
        "--from",
        "from_file",
        required=True,
        type=click.Path(exists=True, dir_okay=False),
        help="YAML/JSON file holding the current claims.",
    )
    @click.option(
        "--project-root",
        default=None,
        type=click.Path(file_okay=False),
        help="Project to sync (default: resolved from the current directory).",
    )
    @click.option(
        "--dry-run", is_flag=True, help="Report what would change; write nothing."
    )
    @click.option(
        "-y",
        "--yes",
        "yes",
        is_flag=True,
        help="Confirmation flag retained for audit-cli compliance (never prompts; "
        "withdrawal is reversible).",
    )
    @click.pass_context
    def claim_sync(ctx, registrar, document, from_file, project_root, dry_run, yes):
        """Register a claims file as one registrar's current claim set."""
        from scitex_clew._claim import load_claim_specs, sync_claims

        try:
            report = sync_claims(
                registrar,
                document,
                load_claim_specs(from_file),
                dry_run=dry_run,
                project_root=project_root,
            )
        except ValueError as exc:
            click.echo(f"ERROR: {exc}", err=True)
            ctx.exit(2)
            return
        lines = [report.summary()]
        for name in ("added", "updated", "withdrawn"):
            lines += [f"  {name}: {cid}" for cid in getattr(report, name)]
        lines += [
            f"  conflict: {c['claim_id']} ({c['reason']})" for c in report.conflicts
        ]
        _emit(ctx, report.to_dict(), "\n".join(lines))
        if report.conflicts:
            ctx.exit(1)


# EOF
