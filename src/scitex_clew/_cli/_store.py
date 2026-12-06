#!/usr/bin/env python3
"""`clew store {list-roots,rebase}` — keep recorded lineage valid after a move.

See :mod:`scitex_clew._db._rebase_store`. clew re-keys a moved project's
records by itself when the move is unambiguous; these commands cover the rest:
a copy that still has its original beside it, and a store written before the
project-root marker existed.

Exit codes: ``0`` = ok; ``1`` = the rebase was refused; ``2`` = usage error.
"""

from __future__ import annotations

import json as _json

import click
from scitex_dev.ecosystem import CliHelp, Example, SpecCommand, SpecGroup

_JSON_OPTION = click.option(
    "--json", "as_json", is_flag=True, help="Emit JSON (also accepted at top level)."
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


@click.group(
    "store",
    cls=SpecGroup,
    help_spec=CliHelp(
        summary="Where this project's records point: list roots, rebase after a move.",
        examples=(
            Example("{prog} store list-roots"),
            Example("{prog} store rebase --from /old/path/paper --dry-run"),
            Example("{prog} store rebase --from /old/path/paper --to /new/path/paper"),
        ),
    ),
)
def store() -> None:
    """This project's records in the store: list-roots / rebase."""


@store.command(
    "list-roots",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="List the project roots this project's runs were recorded at.",
        examples=(
            Example("{prog} store list-roots"),
            Example("{prog} store list-roots --json"),
        ),
    ),
)
@_YES_OPTION
@_JSON_OPTION
@click.pass_context
def list_roots(ctx, yes: bool, as_json: bool) -> None:
    """Recorded roots, with how many runs each holds and whether it still exists."""
    del yes
    from .._db._rebase_store import recorded_roots

    entries = recorded_roots()
    if _json_mode(ctx, as_json):
        _echo_json(entries)
        return
    if not entries:
        click.echo("no recorded project roots")
        return
    for entry in entries:
        flags = ["current"] if entry["current"] else []
        if not entry["exists"]:
            flags.append("MISSING")
        suffix = f"  [{', '.join(flags)}]" if flags else ""
        click.echo(f"{entry['runs']:6d} run(s)  {entry['root']}{suffix}")


@store.command(
    "rebase",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Point this project's records under --from at --to (default: here).",
        description=(
            (
                "Every run, file-hash, claim and citation record whose path lies under "
                "--from is rewritten to the same relative path under --to. Hashes and "
                "statuses are kept: verify re-hashes the files at their new place. "
                "Paths outside --from (system files, shared datasets) are left absolute "
                "and reported as external. Idempotent."
            ),
        ),
        examples=(
            Example("{prog} store rebase --from /old/path/paper --dry-run"),
            Example("{prog} store rebase --from /old/path/paper --to /new/path/paper"),
            Example("{prog} store rebase --from /work/run-1234 --json"),
        ),
    ),
)
@click.option("--from", "old_root", required=True, metavar="OLD_ROOT",
              help="The root the records were written at (need not exist any more).")  # fmt: skip
@click.option("--to", "new_root", default=None, metavar="NEW_ROOT",
              type=click.Path(file_okay=False),
              help="The root to point them at (default: the current project root).")  # fmt: skip
@click.option("--dry-run", "dry_run", is_flag=True,
              help="Count the records that would move; write nothing.")  # fmt: skip
@_YES_OPTION
@_JSON_OPTION
@click.pass_context
def rebase(
    ctx, old_root: str, new_root, dry_run: bool, yes: bool, as_json: bool
) -> None:
    """Rebase recorded paths from OLD_ROOT onto NEW_ROOT."""
    del yes
    from .._db._rebase_store import ProjectRebaseError, rebase_store

    try:
        report = rebase_store(old_root, new_root, dry_run=dry_run)
    except ProjectRebaseError as exc:
        raise click.ClickException(str(exc)) from exc
    if _json_mode(ctx, as_json):
        _echo_json(report)
        return
    verb = "DRY RUN — would rebase" if dry_run else "[REBASED]"
    click.echo(
        f"{verb} {report['total']} record(s): {report['from']} -> {report['to']}"
    )
    for name in ("runs", "file_hashes", "claims", "citations"):
        click.echo(f"  {name}: {report[name]}")
    click.echo(f"  external (left absolute): {report['external']}")
    for example in report["external_examples"]:
        click.echo(f"    external: {example}")


# EOF
