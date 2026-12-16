#!/usr/bin/env python3
"""`clew verify --level N`: one honest verdict per claim, with the level reached."""

from __future__ import annotations

import json

import click


def emit_levels(level: int, *, strict: bool, json_mode: bool) -> int:
    """Run :func:`scitex_clew.verify_levels`, print it; return the exit code.

    0 when every claim is ``verified``; 1 otherwise (or with no claims).
    """
    from scitex_clew import verify_levels

    result = verify_levels(level, strict=strict)
    if json_mode:
        click.echo(json.dumps(result, indent=2, ensure_ascii=False, default=str))
        return 0 if result["ok"] else 1
    premium = " (premium)" if result["levels"][level]["premium"] else ""
    click.echo(f"Verification up to level {level}{premium} at {result['verified_at']}")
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
    return 0 if result["ok"] else 1


# EOF
