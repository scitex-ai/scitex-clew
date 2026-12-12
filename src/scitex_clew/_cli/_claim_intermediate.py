#!/usr/bin/env python3
"""Intermediate-value claim CLI — `clew claim {register-intermediate,migrate-supports}`.

Extracted from ``_claim.py`` (512-line limit) and registered on the ``claim``
group there via :func:`register_intermediate_commands`, like
``_claim_mutate.py``.
"""

from __future__ import annotations

import json as _json

import click
from scitex_dev.ecosystem import CliHelp, Example, SpecCommand

from ._help_specs import CLI_HELP

_MIGRATE_HELP = CliHelp(
    summary="Move legacy JSON-in-value supports into each claim's supports.",
    description=(
        "Claims registered by older register-intermediate kept their supports\n"
        "inside claim_value. This stores them as the claim's supports (in the\n"
        "existing metadata column: no schema change), resolving a legacy\n"
        "intermediate's name to its claim id. Unresolved entries are kept and\n"
        "verify as SUPPORT_MISSING.",
    ),
    examples=(
        Example("{prog} claim migrate-supports --dry-run", ""),
        Example("{prog} claim migrate-supports --json", ""),
    ),
)


def register_intermediate_commands(claim) -> None:
    """Attach ``register-intermediate`` and ``migrate-supports`` onto *claim*."""
    from ._claim import _emit, _json_mode

    @claim.command(
        "register-intermediate",
        cls=SpecCommand,
        help_spec=CLI_HELP["claim_register_intermediate"],
    )
    @click.option(
        "--name",
        required=True,
        help="Descriptive identifier for the intermediate (e.g. 'n_sig_pathways').",
    )
    @click.option(
        "--value",
        "value",
        required=True,
        help="The computed value (stored as its repr for hashing).",
    )
    @click.option(
        "--supports",
        "supports",
        multiple=True,
        help=(
            "What this value rests on: a claim id, cite:<key> or file:<path>. "
            "Repeat for multiple."
        ),
    )
    @click.option(
        "--session-id",
        "session_id",
        default=None,
        help="Session ID this value belongs to (defaults to $SCITEX_SESSION_ID).",
    )
    @click.option(
        "--type",
        "claim_type",
        default="value",
        type=click.Choice(["statistic", "figure", "table", "text", "value"]),
        help="Claim type (default: value).",
    )
    @click.option(
        "--dry-run",
        is_flag=True,
        help="Validate inputs and print the claim that would be registered; do not write.",
    )
    @click.option(
        "-y",
        "--yes",
        "yes",
        is_flag=True,
        help="Confirmation flag retained for §2 audit-cli compliance (no-op here).",
    )
    @click.option(
        "--json",
        "as_json",
        is_flag=True,
        help="Emit JSON (also accepted at top level).",
    )
    @click.pass_context
    def claim_register_intermediate(
        ctx: click.Context,
        name: str,
        value: str,
        supports,
        session_id,
        claim_type: str,
        dry_run: bool,
        yes: bool,
        as_json: bool,
    ) -> None:
        """Register a computed intermediate value as a claim in the DAG."""
        from scitex_clew import register_intermediate

        del yes  # accepted for §2 compliance
        if as_json:
            ctx.obj = ctx.obj or {}
            ctx.obj["json"] = True

        if dry_run:
            preview = {
                "name": name,
                "value": value,
                "supports": list(supports),
                "session_id": session_id,
                "claim_type": claim_type,
            }
            if _json_mode(ctx):
                click.echo(_json.dumps({"dry_run": True, "claim": preview}, indent=2))
            else:
                click.echo("DRY RUN — would register intermediate:")
                for k, v in preview.items():
                    click.echo(f"  {k}: {v if v not in (None, []) else '(none)'}")
            return

        try:
            c = register_intermediate(
                name=name,
                value=value,
                supports=list(supports) or None,
                session_id=session_id,
                claim_type=claim_type,
            )
        except ValueError as exc:
            if _json_mode(ctx):
                click.echo(_json.dumps({"error": str(exc), "claim": None}, indent=2))
            else:
                click.echo(f"ERROR: {exc}", err=True)
            ctx.exit(1)

        payload = c.to_dict()
        human = (
            f"[REGISTERED] intermediate '{name}' as claim {c.claim_id}\n"
            f"  type:     {c.claim_type}\n"
            f"  supports: {', '.join(supports) if supports else '(none)'}\n"
            f"  session:  {session_id or '$SCITEX_SESSION_ID'}"
        )
        _emit(ctx, payload, human)

    @claim.command(
        "migrate-supports", cls=SpecCommand, help_spec=_MIGRATE_HELP
    )
    @click.option(
        "--dry-run", is_flag=True, help="Report what would move; do not write."
    )
    @click.option(
        "--json", "as_json", is_flag=True, help="Emit JSON (also accepted at top level)."
    )
    @click.pass_context
    def claim_migrate_supports(ctx: click.Context, dry_run: bool, as_json: bool) -> None:
        """Move legacy JSON-in-value supports into the claims' supports (no DDL)."""
        from scitex_clew._claim._supports import migrate_claim_supports

        if as_json:
            ctx.obj = ctx.obj or {}
            ctx.obj["json"] = True
        report = migrate_claim_supports(dry_run=dry_run)
        lines = [
            f"{'WOULD MIGRATE' if dry_run else 'MIGRATED'} {len(report['migrated'])} claim(s)"
        ]
        for cid, entries in report["unresolved"].items():
            lines.append(f"  {cid}: unresolved {', '.join(entries)} (SUPPORT_MISSING)")
        _emit(ctx, report, "\n".join(lines))


# EOF
