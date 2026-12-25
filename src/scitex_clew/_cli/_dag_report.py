#!/usr/bin/env python3
"""Print a DAG result as JSON or text (dag, chain, rerun-dag, rerun-claims)."""

from __future__ import annotations

import json

import click

from ._claim import _json_mode
from ._dag_verdict import finish, judge

# ---------------------------------------------------------------------------
# Shared DAG serialization helpers
# ---------------------------------------------------------------------------


def _dag_payload(result) -> dict:
    """Serialize a DAGVerification to the canonical CLI/MCP JSON shape."""
    return {
        "target_files": result.target_files,
        "status": result.status.value,
        "is_verified": result.is_verified,
        "num_runs": len(result.runs),
        "num_edges": len(result.edges),
        "topological_order": result.topological_order,
        "superseded": result.superseded,
        **({"order_notes": result.order_notes} if result.order_notes else {}),
        "runs": [
            {
                "session_id": r.session_id,
                "script_path": r.script_path,
                "status": r.status.value,
                "is_verified": r.is_verified,
                "reason": r.reason,
            }
            for r in result.runs
        ],
        "edges": [{"parent": p, "child": c} for p, c in result.edges],
        **_pruned_payload(getattr(result, "pruned", None)),
    }


def _pruned_payload(pruned) -> dict:
    """``{"pruned": {...}}`` when the result was verified over a pruned graph.

    The same object is also emitted under the deprecated key ``"slice"``
    (the 0.38 name) so JSON consumers keep working; it goes away in 1.0.0.
    """
    if pruned is None:
        return {}
    summary = {"level": pruned.level, "counts": pruned.counts()}
    return {"pruned": summary, "slice": dict(summary)}


def _echo_dag_human(result, label: str = "DAG") -> None:
    """Print a one-line-per-run human summary of a DAGVerification."""
    icon = "OK" if result.is_verified else "FAIL"
    click.echo(
        f"[{icon}] {label} status={result.status.value} "
        f"runs={len(result.runs)} edges={len(result.edges)}"
    )
    for r in result.runs:
        ficon = "OK" if r.is_verified else "!!"
        click.echo(
            f"  [{ficon}] {r.session_id} ({r.status.value})  {r.script_path or ''}"
        )
        if getattr(r, "provenance", "tracked") == "exception":
            reason = getattr(r, "exception_reason", None) or "no reason given"
            click.echo(f"       EXCEPTION (reason: {reason})")
        if r.reason:
            click.echo(f"       {r.reason}")
        for f in getattr(r, "files", []):
            if getattr(f, "frozen", False):
                click.echo(f"       FROZEN (trusted hash, not re-read): {f.path}")
            _echo_external(f)


def _echo_superseded(result) -> None:
    """Name the runs a whole-project check left out."""
    for older, later in result.superseded.items():
        click.echo(
            f"  superseded: {older} (left out: its script was changed and run "
            f"again as {later})"
        )


def _report(ctx: click.Context, result, label: str, **judged) -> None:
    """Print ``result`` whole, then exit with its code (see ``_dag_verdict``)."""
    code, message = judge(
        result.is_verified, len(result.runs), runs=result.runs, **judged
    )
    if _json_mode(ctx):
        payload = {**_dag_payload(result), "message": message}
        click.echo(json.dumps(payload, indent=2, default=str))
    else:
        _echo_dag_human(result, label=label)
        _echo_superseded(result)
    finish(ctx, code, message, json_mode=_json_mode(ctx))


def _echo_external(f) -> None:
    """One line for an input read from outside the project (if ``f`` is one)."""
    if not getattr(f, "external", False):
        return
    state = "MISSING on this machine" if f.status.value == "missing" else f.status.value
    click.echo(f"       EXTERNAL input ({state}, not bundled): {f.path}")


# EOF
