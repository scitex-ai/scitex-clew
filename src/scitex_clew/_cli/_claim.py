#!/usr/bin/env python3
"""Claim CLI subcommands — `clew claim {add,list,verify,remove,supersede}`.

Mirrors the Python API in ``scitex_clew._claim`` one-for-one. Each command
respects the top-level ``--json`` flag (set on ``ctx.obj['json']``) and
emits human-readable text by default.

Mutation commands (``remove`` / ``supersede``) live in ``_claim_mutate.py``
and are registered here via ``register_mutate_commands``.
"""

from __future__ import annotations

import json as _json

import click
from scitex_dev.ecosystem import SpecCommand, SpecGroup

from ._help_specs import CLI_HELP

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _json_mode(ctx: click.Context) -> bool:
    """Return True if the user requested JSON output (--json at any level)."""
    if ctx.obj and ctx.obj.get("json"):
        return True
    # Walk parents to find a --json flag set somewhere.
    parent = ctx.parent
    while parent is not None:
        if parent.obj and parent.obj.get("json"):
            return True
        parent = parent.parent
    return False


def _emit(ctx: click.Context, payload, human_text: str) -> None:
    """Emit ``payload`` as JSON or ``human_text`` depending on output mode."""
    if _json_mode(ctx):
        click.echo(_json.dumps(payload, indent=2, default=str))
    else:
        click.echo(human_text)


# ---------------------------------------------------------------------------
# `clew claim` group
# ---------------------------------------------------------------------------


@click.group("claim", cls=SpecGroup, help_spec=CLI_HELP["claim"])
def claim() -> None:
    """Manuscript-claim operations (add / list / verify / remove / supersede)."""


@claim.command("add", cls=SpecCommand, help_spec=CLI_HELP["claim_add"])
@click.option(
    "--file-path",
    "file_path",
    required=True,
    help="Path to the manuscript file (e.g., paper.tex).",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Validate inputs and print the claim that would be added; do not write.",
)
@click.option(
    "-y",
    "--yes",
    "yes",
    is_flag=True,
    help="Confirmation flag retained for §2 audit-cli compliance (no-op for `claim add`).",
)
@click.option(
    "--type",
    "claim_type",
    required=True,
    type=click.Choice(["statistic", "figure", "table", "text", "value"]),
    help="Claim type.",
)
@click.option(
    "--line-number",
    "line_number",
    type=int,
    default=None,
    help="Line number in the manuscript.",
)
@click.option(
    "--value",
    "claim_value",
    default=None,
    help="The asserted value (e.g., 'p = 0.003').",
)
@click.option(
    "--source-file",
    "source_file",
    default=None,
    help="Path to the source file that produced this claim.",
)
@click.option(
    "--source-session",
    "source_session",
    default=None,
    help="Session ID that produced the source.",
)
@click.option(
    "--claim-id",
    "claim_id",
    default=None,
    help=(
        "Explicit, stable claim id used verbatim (e.g. a figure save-path or a "
        "semantic key). When omitted the id is derived from "
        "file/line/type/value so distinct values never collapse."
    ),
)
@click.option(
    "--structured-value",
    "structured_value",
    default=None,
    help=(
        "JSON claimed value checked against the source (e.g. '0.91' or "
        "'{\"auc\": 0.91}'). Default: the --value display string."
    ),
)
@click.option(
    "--source-keys",
    "source_keys",
    default=None,
    help=(
        "JSON locator(s) into --source-file (scitex-writer shape): "
        '\'{"pointer": "/test/auc"}\' for json/yaml, '
        '\'{"row": {"split": "test"}, "column": "auc"}\' for csv/tsv, or '
        "{field: locator}. Enables the value-vs-source check."
    ),
)
@click.option(
    "--tolerance",
    "tolerance",
    default=None,
    help=(
        "JSON claim-level tolerance, e.g. '{\"abs_tol\": 0.01}'. Default: "
        "implied by the written precision (0.91 -> +/-0.005)."
    ),
)
@click.option(
    "--metadata",
    "metadata",
    default=None,
    help="JSON object stored verbatim with the claim.",
)
@click.option(
    "--source-references",
    default=None,
    help="JSON array of project artifact references with spatial or temporal selectors.",
)
@click.option(
    "--project-root",
    "project_root",
    default=None,
    type=click.Path(file_okay=False),
    help="Register into this project (relative paths resolve against it).",
)
@click.pass_context
def claim_add(
    ctx: click.Context,
    file_path: str,
    claim_type: str,
    line_number,
    claim_value,
    source_file,
    source_session,
    claim_id,
    structured_value,
    source_keys,
    tolerance,
    metadata,
    source_references,
    project_root,
    dry_run: bool,
    yes: bool,
) -> None:
    """Register a claim linking a manuscript assertion to the verification chain."""
    from scitex_clew import add_claim

    del yes  # accepted for §2 compliance
    try:
        parsed = {
            name: (_json.loads(raw) if raw is not None else None)
            for name, raw in (
                ("value", structured_value),
                ("source_keys", source_keys),
                ("tolerance", tolerance),
                ("metadata", metadata),
            )
        }
        if source_references is not None:
            references = _json.loads(source_references)
            if not isinstance(references, list):
                raise click.BadParameter("--source-references must be a JSON array")
            parsed["source_references"] = references
    except _json.JSONDecodeError as exc:
        raise click.BadParameter(f"not valid JSON: {exc}") from exc
    if parsed["source_keys"] is not None and not isinstance(
        parsed["source_keys"], dict
    ):
        raise click.BadParameter("--source-keys must be a JSON object")
    if parsed["source_keys"] is not None and (
        "pointer" in parsed["source_keys"] or "column" in parsed["source_keys"]
    ):
        # A single locator applies to the whole claimed value.
        parsed["source_keys"] = {".": parsed["source_keys"]}
    if dry_run:
        preview = {
            "file_path": file_path,
            "claim_type": claim_type,
            "line_number": line_number,
            "claim_value": claim_value,
            "source_file": source_file,
            "source_session": source_session,
            "claim_id": claim_id,
            **parsed,
            "project_root": project_root,
        }
        if _json_mode(ctx):
            click.echo(_json.dumps({"dry_run": True, "claim": preview}, indent=2))
        else:
            click.echo("DRY RUN — would add claim:")
            for k, v in preview.items():
                click.echo(f"  {k}: {v if v is not None else '(none)'}")
        return

    try:
        c = add_claim(
            file_path=file_path,
            claim_type=claim_type,
            line_number=line_number,
            claim_value=claim_value,
            source_file=source_file,
            source_session=source_session,
            claim_id=claim_id,
            project_root=project_root,
            **parsed,
        )
    except ValueError as exc:
        msg = {"error": str(exc), "claim": None}
        if _json_mode(ctx):
            click.echo(_json.dumps(msg, indent=2))
        else:
            click.echo(f"ERROR: {exc}", err=True)
        ctx.exit(1)

    payload = c.to_dict()
    human = (
        f"[ADDED] claim {c.claim_id}\n"
        f"  type:     {c.claim_type}\n"
        f"  location: {c.location}\n"
        f"  value:    {c.claim_value or '(none)'}\n"
        f"  source:   {c.source_file or '(none)'}"
    )
    _emit(ctx, payload, human)


@claim.command("list", cls=SpecCommand, help_spec=CLI_HELP["claim_list"])
@click.option(
    "--file-path", "file_path", default=None, help="Filter by manuscript path (exact)."
)
@click.option(
    "--file-path-prefix",
    "file_path_prefix",
    default=None,
    help="Filter claims whose file_path starts with this prefix (directory root).",
)
@click.option(
    "--type",
    "claim_type",
    default=None,
    type=click.Choice(["statistic", "figure", "table", "text", "value"]),
    help="Filter by claim type.",
)
@click.option(
    "--status",
    "status",
    default=None,
    help="Filter by verification status (registered/verified/mismatch/missing/suspect/superseded).",
)
@click.option("--limit", type=int, default=100, help="Maximum claims to list.")
@click.option(
    "--include-superseded",
    "include_superseded",
    is_flag=True,
    default=False,
    help="Include superseded claims (excluded by default).",
)
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    help="Emit JSON (also accepted at top level).",
)
@click.pass_context
def claim_list(
    ctx: click.Context,
    file_path,
    file_path_prefix,
    claim_type,
    status,
    limit: int,
    include_superseded: bool,
    as_json: bool,
) -> None:
    """List registered claims with optional filters."""
    if as_json:
        ctx.obj = ctx.obj or {}
        ctx.obj["json"] = True
    from scitex_clew import list_claims
    from scitex_clew._claim import format_claims

    claims = list_claims(
        file_path=file_path,
        claim_type=claim_type,
        status=status,
        limit=limit,
        include_superseded=include_superseded,
        file_path_prefix=file_path_prefix,
    )

    payload = {
        "count": len(claims),
        "claims": [c.to_dict() for c in claims],
    }
    human = format_claims(claims, verbose=False) or "No claims registered."
    _emit(ctx, payload, human)


@claim.command("verify", cls=SpecCommand, help_spec=CLI_HELP["claim_verify"])
@click.argument("claim_id_or_location")
@click.option(
    "--project-root",
    "project_root",
    default=None,
    type=click.Path(file_okay=False),
    help="Verify within this project instead of the cwd's.",
)
@click.pass_context
def claim_verify(
    ctx: click.Context, claim_id_or_location: str, project_root: str | None
) -> None:
    """Verify a specific claim (by claim_id or 'file.tex:L42')."""
    from scitex_clew import verify_claim

    result = verify_claim(claim_id_or_location, project_root=project_root)

    if result.get("status") == "not_found":
        if _json_mode(ctx):
            click.echo(_json.dumps(result, indent=2, default=str))
        else:
            click.echo(f"ERROR: {result.get('message', 'claim not found')}", err=True)
        ctx.exit(1)

    if _json_mode(ctx):
        click.echo(_json.dumps(result, indent=2, default=str))
    else:
        c = result.get("claim", {})
        click.echo(f"claim_id:        {c.get('claim_id')}")
        click.echo(f"status:          {c.get('status')}")
        click.echo(f"source_verified: {result.get('source_verified')}")
        click.echo(f"chain_verified:  {result.get('chain_verified')}")
        if "value_checks" in result:
            click.echo(f"value_verified:  {result.get('value_verified')}")
        for d in result.get("details", []):
            click.echo(f"  - {d}")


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
    help="Upstream claim/session id this value depends on. Repeat for multiple.",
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


# ---------------------------------------------------------------------------
# Register mutation subcommands (remove / supersede) from _claim_mutate.py
# ---------------------------------------------------------------------------
from ._claim_mutate import register_mutate_commands as _reg

_reg(claim)
del _reg


# EOF
