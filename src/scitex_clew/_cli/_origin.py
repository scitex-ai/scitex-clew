#!/usr/bin/env python3
"""``scitex-clew show-origin``: where a number in the text comes from."""

from __future__ import annotations

import json

import click
from scitex_dev.ecosystem import SpecCommand

from ._claim import _json_mode
from ._help_specs import CLI_HELP


@click.command("show-origin", cls=SpecCommand, help_spec=CLI_HELP["show-origin"])
@click.argument("asked")
@click.option("--document", default=None, help="Only claims placed in this file.")
@click.option("--project-root", default=None, help="The project (default: this one).")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON.")
@click.pass_context
def origin_cmd(ctx: click.Context, asked, document, project_root, as_json):
    """Say where a number in the text comes from, or that it is not known."""
    from .._evidence_provider._origin import format_origin, origin

    try:
        found = origin(asked, document=document, project_root=project_root)
    except ValueError as error:
        raise click.ClickException(str(error)) from error
    if as_json or _json_mode(ctx):
        click.echo(json.dumps(found, indent=2, default=str))
    else:
        click.echo(format_origin(found))
    if not found["known"]:
        ctx.exit(1)


# EOF
