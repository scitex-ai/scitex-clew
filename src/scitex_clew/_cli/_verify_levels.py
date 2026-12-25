#!/usr/bin/env python3
"""`clew verify --level N`: one honest verdict per claim, with the level reached."""

from __future__ import annotations

import json

import click

from scitex_clew._core._times import shown


def _exit_code(result: dict) -> int:
    """The gate's own code when it fails (never weaker than ``clew verify``);
    else 0 when every claim is ``verified`` and 1 otherwise."""
    gate = result["gate"]
    if not gate["ok"]:
        return gate["exit_code"]
    return 0 if result["ok"] else 1


def emit_levels(
    level: int,
    *,
    strict: bool,
    json_mode: bool,
    config=None,
    severity_overrides=None,
    require_support=None,
) -> int:
    """Run :func:`scitex_clew.verify_levels`, print it; return the exit code.

    With the same options, plain ``clew verify``'s failing exit code is kept
    (e.g. 24 VALUE_UNCHECKED under ``--strict``); when that gate passes, 0
    when every claim is ``verified`` and 1 otherwise.
    """
    from scitex_clew import verify_levels

    result = verify_levels(
        level,
        strict=strict,
        config=config,
        severity_overrides=severity_overrides,
        require_support=require_support,
    )
    if json_mode:
        click.echo(json.dumps(result, indent=2, ensure_ascii=False, default=str))
        return _exit_code(result)
    premium = " (premium)" if result["levels"][level]["premium"] else ""
    click.echo(
        f"Verification up to level {level}{premium} at {shown(result['verified_at'])}"
    )
    for entry in result["claims"]:
        click.echo(
            f"  [{entry['verdict'].upper()} L{entry['achieved_level']}] "
            f"{entry['claim_id']}: {entry['label']['en']}"
        )
        for step in entry["steps"]:
            if step["status"] in ("unavailable", "not_run", "not_checkable"):
                click.echo(f"      level {step['level']}: {step['status']} - {step['reason']}")
    counts = ", ".join(f"{k}={v}" for k, v in result["counts"].items())
    click.echo(f"claims: {counts}" if result["claims"] else "No claims registered.")
    gate = result["gate"]
    if not gate["ok"]:
        click.echo(f"gate: clew verify fails with {gate['exit_code']} {gate['exit_name']}")
    return _exit_code(result)


# EOF
