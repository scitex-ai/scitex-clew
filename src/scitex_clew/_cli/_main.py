#!/usr/bin/env python3
"""Main CLI entry point for scitex-clew.

Universal output mode
---------------------
Every subcommand respects the top-level ``--json`` flag (F5). The flag is
stored on ``ctx.obj['json']`` and read by helpers in ``_claim`` / ``_hash``
/ ``_stamp`` / ``_verification`` and via ``_json_mode(ctx)``.

This module is a thin orchestrator: command families live in their own
modules (``_verification`` / ``_claim`` / ``_hash`` / ``_stamp`` /
``_introspect`` / ``_mcp``) and are registered on the root group below.
"""

from __future__ import annotations

import json
import sys

import click
from scitex_dev.ecosystem import (
    CliHelp,
    Example,
    SpecCommand,
    SpecGroup,
    deprecated_alias,
)

from ._bundle import bundle
from ._citation import citation, verify_citations_cmd
from ._claim import claim
from ._estimate import estimate
from ._export import export_claims as export_claims_cmd
from ._export_evidence import export_evidence as export_evidence_cmd
from ._export_hints import export_hints as export_hints_cmd
from ._export_live_paper import export_live_paper as export_live_paper_cmd
from ._export_tex import export_tex as export_tex_cmd
from ._git import git as git_group
from ._hash import hash_directory, hash_file
from ._help_specs import CLI_HELP
from ._introspect import list_python_apis
from ._mcp import mcp
from ._notebook import execute_notebook_cmd
from ._offline import declare_exception_cmd, declare_withheld_cmd, offline_run
from ._records import records
from ._recover import recover_journals, recover_quietly
from ._change_key import change_key_cmd
from ._signing import keygen_cmd, sign_cmd, verify_signatures_cmd
from ._origin import origin_cmd
from ._sources import (
    grounding_cmd,
    list_sources_cmd,
    register_source_cmd,
    unregister_source_cmd,
)
from ._stamp import check_stamp, list_stamps, stamp
from ._store import store
from ._submission_gate import gate_completeness_cmd
from ._verification import (
    chain,
    dag,
    list_runs,
    mermaid,
    prune_cmd,
    rerun_claims,
    rerun_dag,
    stats,
    status,
    verify,
)

CONTEXT_SETTINGS = {"help_option_names": ["-h", "--help"]}

COMMAND_CATEGORIES = [
    (
        "Verification",
        [
            "status",
            "list-runs",
            "verify",
            "show-stats",
            "dag",
            "chain",
            "prune",
            "rerun-dag",
            "rerun-claims",
            "estimate",
        ],
    ),
    (
        "Claims",
        [
            "claim",
            "export-claims",
            "export-hints",
            "export-evidence",
            "export-live-paper",
        ],
    ),
    (
        "Sources",
        [
            "register-source",
            "list-sources",
            "unregister-source",
            "gate-completeness",
            "grounding",
            "show-origin",
        ],
    ),
    ("Signing", ["keygen", "change-key", "sign", "verify-signatures"]),
    ("Exchange", ["bundle", "records", "store"]),
    ("Citations", ["verify-citations", "citation"]),
    ("Hashing", ["hash-file", "hash-directory"]),
    ("Recording", ["recover-journals"]),
    ("Stamping", ["stamp", "list-stamps", "check-stamp"]),
    ("Visualization", ["print-mermaid"]),
    ("Integration", ["mcp", "list-python-apis", "completion"]),
]


class CategorizedGroup(SpecGroup):
    """Custom Click group that displays commands organized by category."""

    def format_commands(self, ctx, formatter):
        """Write categorized commands to the formatter."""
        commands = {}
        for subcommand in self.list_commands(ctx):
            cmd = self.get_command(ctx, subcommand)
            if cmd is not None and not cmd.hidden:
                commands[subcommand] = cmd

        if not commands:
            return

        displayed = set()

        for category_name, category_commands in COMMAND_CATEGORIES:
            category_items = []
            for name in category_commands:
                if name in commands and name not in displayed:
                    cmd = commands[name]
                    help_text = cmd.get_short_help_str(limit=formatter.width)
                    category_items.append((name, help_text))
                    displayed.add(name)

            if category_items:
                with formatter.section(category_name):
                    formatter.write_dl(category_items)

        uncategorized = [
            (name, commands[name].get_short_help_str(limit=formatter.width))
            for name in sorted(commands.keys())
            if name not in displayed
        ]
        if uncategorized:
            with formatter.section("Other"):
                formatter.write_dl(uncategorized)


def _show_recursive_help(ctx: click.Context) -> None:
    """Recursively show help for all commands."""
    click.echo(ctx.get_help())
    click.echo()
    group = ctx.command
    if isinstance(group, click.Group):
        for name in sorted(group.list_commands(ctx)):
            cmd = group.get_command(ctx, name)
            sub_ctx = click.Context(cmd, parent=ctx, info_name=name)
            click.echo(f"{'=' * 60}")
            click.echo(f"Command: {name}")
            click.echo(f"{'=' * 60}")
            click.echo(sub_ctx.get_help())
            click.echo()
            if isinstance(cmd, click.Group):
                for sub_name in sorted(cmd.list_commands(sub_ctx)):
                    sub_cmd = cmd.get_command(sub_ctx, sub_name)
                    sub_sub_ctx = click.Context(
                        sub_cmd, parent=sub_ctx, info_name=sub_name
                    )
                    click.echo(f"  {'─' * 56}")
                    click.echo(f"  Subcommand: {name} {sub_name}")
                    click.echo(f"  {'─' * 56}")
                    click.echo(sub_sub_ctx.get_help())
                    click.echo()


def _get_version() -> str:
    """Read version from importlib.metadata."""
    try:
        from importlib.metadata import version

        return version("scitex-clew")
    except Exception:
        return "0.0.0-unknown"


@click.group(
    invoke_without_command=True,
    context_settings=CONTEXT_SETTINGS,
    cls=CategorizedGroup,
    help_spec=CLI_HELP["main"],
)
@click.option("--version", "-V", is_flag=True, help="Show version and exit.")
@click.option("--help-recursive", is_flag=True, help="Show help for all commands.")
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    help="Emit machine-parsable JSON for every subcommand (F5).",
)
@click.pass_context
def main(
    ctx: click.Context, version: bool, help_recursive: bool, as_json: bool
) -> None:
    """clew - Hash-based reproducibility verification for scientific pipelines.

    \b
    Configuration precedence (highest -> lowest):
      1. Explicit command-line flags (e.g. --strict, --json)
      2. --config PATH (an explicit config file, or a .scitex/clew scope dir)
      3. Project scope: <git-root>/.scitex/clew/config.yaml
      4. User scope:    ~/.scitex/clew/config.yaml  ($SCITEX_DIR relocates the root)
      5. Built-in defaults
    Within one scope, config.yaml is the base; config/*.yaml deep-merge on top.
    """
    ctx.ensure_object(dict)
    ctx.obj["json"] = bool(as_json)

    if version:
        if as_json:
            click.echo(
                json.dumps({"version": _get_version(), "package": "scitex-clew"})
            )
        else:
            click.echo(f"scitex-clew {_get_version()}")
        ctx.exit(0)

    if help_recursive:
        _show_recursive_help(ctx)
        ctx.exit(0)

    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())
        return
    # Runs killed before they closed: replay their journals first, so the
    # command sees their records (see scitex_clew._journal).
    recover_quietly(ctx.invoked_subcommand)


# Fleet standard completion drop-in v1 (`completion install` / `status`,
# plus `install-shell-completion` / `print-shell-completion` shims) lives in
# `_completion.py`. It never touches `~/.bashrc` / `~/.zshrc`. The legacy
# `completion <SHELL>` positional form is preserved here as a hidden
# deprecated redirect.
@main.command(
    "completion-legacy",
    hidden=True,
    context_settings={"ignore_unknown_options": True, "allow_extra_args": True},
)
@click.pass_context
def completion_legacy(ctx):
    """(deprecated) Use `completion install`."""
    click.echo(
        "error: `clew completion <SHELL>` was replaced by:\n"
        "  clew completion install --shell <bash|zsh|fish>\n"
        "  clew completion status\n"
        "  clew print-shell-completion --shell <bash|zsh|fish>",
        err=True,
    )
    ctx.exit(2)


# -----------------------------------------------------------------------
# Register command families
# -----------------------------------------------------------------------

# Verification (status / list-runs / verify / show-stats / print-mermaid /
# dag / chain / rerun-dag / rerun-claims).
main.add_command(status)
main.add_command(list_runs)
main.add_command(verify)
main.add_command(stats)
main.add_command(mermaid)
main.add_command(dag)
main.add_command(chain)
main.add_command(prune_cmd)
# `clew slice` was renamed `clew prune` in 0.40.0: a hidden forward that
# warns once per shell (no hard break before 1.0.0).
deprecated_alias(main, "slice", target=prune_cmd, phase="warn", remove_in="1.0.0")
main.add_command(rerun_dag)
main.add_command(rerun_claims)

main.add_command(estimate)
main.add_command(list_python_apis)
main.add_command(mcp)

# F1: claim group, hash-file/-directory, stamp / list-stamps / check-stamp.
main.add_command(claim)
main.add_command(export_claims_cmd)
main.add_command(export_hints_cmd)
main.add_command(export_tex_cmd)
main.add_command(export_evidence_cmd)
main.add_command(export_live_paper_cmd)

# Registered-source gate: register-source (human WRITE path) + list/unregister.
main.add_command(register_source_cmd)
main.add_command(list_sources_cmd)
main.add_command(unregister_source_cmd)
main.add_command(gate_completeness_cmd)
main.add_command(grounding_cmd)
main.add_command(origin_cmd)
main.add_command(keygen_cmd)
main.add_command(change_key_cmd)
main.add_command(sign_cmd)
main.add_command(verify_signatures_cmd)

# Evidence exchange format: clew bundle {keygen,export,verify,rerun}.
main.add_command(bundle)

# Project-records transfer between stores: clew records {export,import}.
main.add_command(records)

# Git version facts of runs / claims / stamps: clew git {state,verify}.
main.add_command(git_group)

# Recorded roots + rebase after a project move: clew store {list-roots,rebase}.
main.add_command(store)

# Steps computed where no store was reachable: clew offline-run {write,check,ingest}.
main.add_command(offline_run)
main.add_command(declare_exception_cmd)
main.add_command(declare_withheld_cmd)

# Citation gate: verify-citations (compiler pre-flight) + citation group.
main.add_command(verify_citations_cmd)
main.add_command(citation)
main.add_command(hash_file)
main.add_command(hash_directory)
main.add_command(recover_journals)
main.add_command(execute_notebook_cmd)
main.add_command(stamp)
main.add_command(list_stamps)
main.add_command(check_stamp)

from scitex_dev.cli import docs_click_group, skills_click_group

main.add_command(docs_click_group(package="scitex-clew"))
main.add_command(skills_click_group(package="scitex-clew"))

# Fleet standard completion drop-in v1 (`completion install` / `status`,
# plus `install-shell-completion` / `print-shell-completion` shims) — see
# `_completion.py`. Owns the `completion` name, so scitex-dev's rc-appending
# variant must NOT be attached (it would collide on that name and reintroduce
# the rc-edit path this contract deletes).
from ._completion import register_completion_commands

register_completion_commands(main)


# audit-cli §1a — packages with _skills/ MUST expose
# `<cli> skills {list,get,install}`.
from ._skills import skills_group as _skills_group


@main.group(
    name="dev",
    cls=SpecGroup,
    help_spec=CliHelp(
        summary="Development and maintenance commands.",
        examples=(Example("{prog} dev skills list"),),
    ),
)
def dev_group():
    """Development and maintenance commands."""


dev_group.add_command(_skills_group, name="skills")
# The legacy skills group is a pure forward; the target retains every option.
deprecated_alias(
    main,
    "skills",
    target=_skills_group,
    target_name="dev skills",
    phase="warn",
    remove_in="0.22.0",
)

# EOF
