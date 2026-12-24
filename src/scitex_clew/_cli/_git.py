#!/usr/bin/env python3
"""`clew git {state,verify}` — the git version facts in clew's records.

``state`` shows the repository a path is in, as clew records it with a run,
a claim or a stamp. ``verify`` rechecks recorded runs: per file, whether its
bytes and its last commit are still the recorded ones (``unchanged``), only
its commit moved (``recommitted``: rebased, amended or committed after the
run, same bytes) or its content changed / it is gone.

Exit codes (``verify``): ``0`` = no file changed or missing (``recommitted``
is reported, not failed); ``1`` = a file changed, went missing, or a named
session does not exist.
"""

from __future__ import annotations

import json as _json

import click
from scitex_dev.ecosystem import CliHelp, Example, SpecCommand, SpecGroup

from ._exit_codes import UNVERIFIED

_JSON_OPTION = click.option(
    "--json", "as_json", is_flag=True, help="Emit JSON (also accepted at top level)."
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
    "git",
    cls=SpecGroup,
    help_spec=CliHelp(
        summary="Git version facts of runs, claims and stamps: state / verify.",
        examples=(
            Example("{prog} git state"),
            Example("{prog} git verify"),
            Example("{prog} git verify 2026Y-12M-17D-01h38m00s_AbCd --json"),
        ),
    ),
)
def git() -> None:
    """Git provenance: the commit a run's files came from."""


@git.command(
    "state",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Show the git repository a path is in (root, HEAD, branch, dirty, links).",
        examples=(
            Example("{prog} git state"),
            Example("{prog} git state data/results.csv --json"),
        ),
    ),
)
@click.argument("path", required=False, default=".")
@_JSON_OPTION
@click.pass_context
def state(ctx: click.Context, path: str, as_json: bool) -> None:
    """Show the repository holding PATH (default: the working directory)."""
    from scitex_clew import git_state

    info = git_state(path)
    if _json_mode(ctx, as_json):
        _echo_json(info)
        return
    if info is None:
        click.echo(f"Not in a git work tree (or SCITEX_CLEW_GIT=0): {path}")
        return
    click.echo(f"root:       {info['root']}")
    click.echo(f"commit:     {info['head'] or '(no commit yet)'}")
    click.echo(f"branch:     {info['branch'] or '(detached)'}")
    click.echo(f"committed:  {info['committed_at'] or '-'}")
    click.echo(f"dirty:      {info['dirty']}  (untracked files: {info['untracked']})")
    if info.get("history_url"):
        click.echo(f"history:    {info['history_url']}")


@git.command(
    "verify",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Recheck runs' files against their recorded commits and hashes.",
        examples=(
            Example("{prog} git verify"),
            Example("{prog} git verify SESSION_ID --json"),
            Example("{prog} git verify --limit 50"),
        ),
    ),
)
@click.argument("session_ids", nargs=-1)
@click.option(
    "--limit",
    type=int,
    default=20,
    show_default=True,
    help="Recent runs to check when no SESSION_IDS are given.",
)
@_JSON_OPTION
@click.pass_context
def verify(ctx: click.Context, session_ids: tuple, limit: int, as_json: bool) -> None:
    """Verify SESSION_IDS (default: the most recent runs) against git.

    Exit 0: every recorded file holds. 1: a file changed or is missing, or a
    session is not recorded. 10: no run, or no run with a git record.
    """
    from scitex_clew import verify_git

    result = verify_git(list(session_ids) or None, limit=limit)
    checked = sum(n for k, n in result["counts"].items() if k != "not_recorded")
    result["message"] = None
    if result["ok"] and not checked:
        what = "has a git record" if result["sessions"] else "is recorded here"
        result["message"] = (
            f"nothing was checked: no run {what}; run the script under "
            "@stx.session (or clew.session) inside a git work tree"
        )
    if _json_mode(ctx, as_json):
        _echo_json(result)
    else:
        for session in result["sessions"]:
            if not session["found"]:
                click.echo(f"[NOT FOUND] {session['session_id']}")
                continue
            head = (session.get("recorded") or {}).get("head")
            label = f"commit {head[:7]}" if head else "no git record"
            click.echo(f"[{session['status'].upper()}] {session['session_id']} ({label})")
            for item in session["files"]:
                if item["status"] == "unchanged":
                    continue
                shown = item["relative_path"] or item["path"]
                click.echo(f"  {item['status']:<16} {item['role'] or '':<7} {shown}")
        counts = ", ".join(f"{k}={v}" for k, v in result["counts"].items() if v)
        click.echo(f"files: {counts or 'none'}")
        if result["message"]:
            click.echo(result["message"], err=True)
    if not result["ok"]:
        ctx.exit(1)
    if result["message"]:
        ctx.exit(UNVERIFIED)


# EOF
