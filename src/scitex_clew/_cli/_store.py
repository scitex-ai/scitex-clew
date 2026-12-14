#!/usr/bin/env python3
"""`clew store {list-roots,rebase,adopt,provision}` — where Clew's records live.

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
        summary="Where this project's records live: provision, list roots, rebase.",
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
                "and reported as external. Idempotent. When --to already records "
                "the same output files with different bytes, the rebase is refused "
                "and the conflicts are listed (claims, sessions, timestamps, "
                "hashes); --resolve-by-disk keeps the rows that recorded the bytes "
                "now on disk and reports every row it hides."
            ),
        ),
        examples=(
            Example("{prog} store rebase --from /old/path/paper --dry-run"),
            Example("{prog} store rebase --from /old/path/paper --to /new/path/paper"),
            Example("{prog} store rebase --from /work/run-1234 --json"),
            Example("{prog} store rebase --from /old/path/paper --resolve-by-disk"),
        ),
    ),
)
@click.option("--from", "old_root", required=True, metavar="OLD_ROOT",
              help="The root the records were written at (need not exist any more).")  # fmt: skip
@click.option("--to", "new_root", default=None, metavar="NEW_ROOT",
              type=click.Path(file_okay=False),
              help="The root to point them at (default: the current project root).")  # fmt: skip
@click.option("--dry-run", "dry_run", is_flag=True,
              help="Count the records that would move and list conflicts; write nothing.")  # fmt: skip
@click.option("--resolve-by-disk", "resolve_by_disk", is_flag=True,
              help="On a conflict keep the rows whose recorded hash is the bytes "
                   "now on disk at --to; hide (and report) the others.")  # fmt: skip
@_YES_OPTION
@_JSON_OPTION
@click.pass_context
def rebase(
    ctx,
    old_root: str,
    new_root,
    dry_run: bool,
    resolve_by_disk: bool,
    yes: bool,
    as_json: bool,
) -> None:
    """Rebase recorded paths from OLD_ROOT onto NEW_ROOT."""
    del yes
    from .._db._rebase_store import (
        ProjectRebaseError,
        RebaseConflictError,
        rebase_store,
    )

    try:
        report = rebase_store(
            old_root,
            new_root,
            dry_run=dry_run,
            resolve_by_disk_bytes=resolve_by_disk,
        )
    except RebaseConflictError as exc:
        if _json_mode(ctx, as_json):
            _echo_json(
                {"refused": True, "error": str(exc).split("\n")[0],
                 "conflicts": exc.conflicts}
            )  # fmt: skip
            ctx.exit(1)
        raise click.ClickException(str(exc)) from exc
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
    _echo_conflicts(report)


def _echo_conflicts(report: dict) -> None:
    from .._db._rebase_conflicts import format_conflicts

    if not report["conflicts"]:
        return
    click.echo(f"  conflicts: {len(report['conflicts'])}")
    for line in format_conflicts(report["conflicts"]):
        click.echo(f"  {line}")
    for row in report["dropped"]:
        click.echo(
            f"  dropped (hidden): session {row['session_id']} {row['file_path']} "
            f"hash {row['hash']}"
        )
    for claim in report["rebound"]:
        click.echo(
            f"  rebound claim {claim['claim_id']}: {claim['source_session']} "
            f"-> {claim['rebind_to']}"
        )


@store.command(
    "adopt",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Copy a linked worktree's records into the main checkout's scope.",
        description=(
            (
                "A linked git worktree has its own provenance scope. After its branch "
                "is merged, adopt copies the worktree's runs, file hashes, claims and "
                "citations into the main checkout's scope, re-keying paths from the "
                "worktree root to the main root. The worktree's scope is left as it "
                "is. A row that cannot coexist with the main scope's (one claim id or "
                "output file with two producers, one session id with two scripts, one "
                "cite key with two DOIs) refuses the whole adoption and lists each "
                "conflict; --resolve-by-disk keeps, for claim and file conflicts, the "
                "side that recorded the bytes now on disk and reports what it drops."
            ),
        ),
        examples=(
            Example("{prog} store adopt --from-worktree .worktrees/feature --dry-run"),
            Example("{prog} store adopt --from-worktree /repo/.worktrees/feature"),
            Example(
                "{prog} store adopt --from-worktree /repo/.worktrees/feature "
                "--into /repo --resolve-by-disk"
            ),
        ),
    ),
)
@click.option("--from-worktree", "worktree", required=True, metavar="WORKTREE",
              help="The linked worktree's root (need not exist with --into).")  # fmt: skip
@click.option("--into", "into", default=None, metavar="MAIN",
              type=click.Path(file_okay=False),
              help="The main checkout (default: the worktree's main worktree).")  # fmt: skip
@click.option("--dry-run", "dry_run", is_flag=True,
              help="Show what would be copied and every conflict; write nothing.")  # fmt: skip
@click.option("--resolve-by-disk", "resolve_by_disk", is_flag=True,
              help="Decide claim/file conflicts by the bytes on disk under MAIN.")  # fmt: skip
@_YES_OPTION
@_JSON_OPTION
@click.pass_context
def adopt(
    ctx,
    worktree: str,
    into,
    dry_run: bool,
    resolve_by_disk: bool,
    yes: bool,
    as_json: bool,
) -> None:
    """Adopt WORKTREE's records into the main checkout's scope."""
    del yes
    from .._db._adopt_worktree import (
        AdoptError,
        adopt_worktree,
        format_adopt_conflicts,
    )

    try:
        report = adopt_worktree(
            worktree, into, dry_run=dry_run, resolve_by_disk_bytes=resolve_by_disk
        )
    except AdoptError as exc:
        if _json_mode(ctx, as_json):
            _echo_json({"refused": True, "error": str(exc), "conflicts": exc.conflicts})
            ctx.exit(1)
        lines = [str(exc), *format_adopt_conflicts(exc.conflicts)]
        raise click.ClickException("\n".join(lines)) from exc
    if _json_mode(ctx, as_json):
        _echo_json(report)
        return
    verb = "DRY RUN — would adopt" if dry_run else "[ADOPTED]"
    click.echo(f"{verb} {report['from']} ({report['from_project']}) -> "
               f"{report['to']} ({report['to_project']})")  # fmt: skip
    for name in ("runs", "file_hashes", "claims", "citations"):
        click.echo(f"  {name}: {report[name]}")
    for name, ids in report["moved"].items():
        for item in ids:
            click.echo(f"    {name[:-1]}: {item}")
    for line in format_adopt_conflicts(report["conflicts"]):
        click.echo(f"  {line}")
    for row in report["dropped"]:
        click.echo(f"  dropped: [{row['side']}] {row['kind']} {row['key']} "
                   f"session {row['session_id']} hash {row['hash']}")  # fmt: skip


@store.command(
    "provision",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Create every Clew store (runs, claims, ...) in one database.",
        description=(
            "Clew keeps eight stores in one database; a claim verifies only when "
            "its run lineage is in the same database. A database with scitex-dev's "
            "managed roles (scitex_store_owner / scitex_rw) refuses to let an "
            "application login create tables, so run this once as the database's "
            "migration identity. On any other database each store is opened once, "
            "which creates it. Idempotent."
        ),
        examples=(
            Example("{prog} store provision --dry-run"),
            Example(
                "{prog} store provision --dsn postgresql://admin@/paper?host=/run/pg&port=55999"
            ),
            Example(
                "{prog} store provision --dsn $ADMIN_DSN --owner-role paper_owner --writer-role paper_rw"
            ),
        ),
    ),
)
@click.option("--dsn", default=None, metavar="DSN",
              help="Database to provision, as a login that may create tables "
                   "(default: the store Clew uses here).")  # fmt: skip
@click.option("--owner-role", default=None,
              help="NOLOGIN owner role (default on a managed DB: scitex_store_owner).")  # fmt: skip
@click.option("--writer-role", default=None,
              help="DML role (default on a managed DB: scitex_rw).")  # fmt: skip
@click.option("--dry-run", "dry_run", is_flag=True,
              help="List the stores and the mode; create nothing.")  # fmt: skip
@_YES_OPTION
@_JSON_OPTION
@click.pass_context
def provision(
    ctx, dsn, owner_role, writer_role, dry_run: bool, yes: bool, as_json: bool
) -> None:
    """Provision all of Clew's stores in one database."""
    del yes
    from .._db._stores import provision_stores

    report = provision_stores(
        dsn, owner_role=owner_role, writer_role=writer_role, dry_run=dry_run
    )
    if _json_mode(ctx, as_json):
        _echo_json(report)
        return
    verb = "DRY RUN — would provision" if dry_run else "[PROVISIONED]"
    mode = report[0]["mode"] if report else "-"
    click.echo(f"{verb} {len(report)} Clew store(s) (mode: {mode})")
    for entry in report:
        state = (
            ""
            if entry["ready"] is None
            else ("  ready" if entry["ready"] else "  NOT READY")
        )
        click.echo(f"  {entry['store']}{state}")
    if any(entry["ready"] is False for entry in report):
        raise click.ClickException("some stores are not ready (see above)")


# EOF
