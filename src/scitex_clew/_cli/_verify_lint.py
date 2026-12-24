#!/usr/bin/env python3
"""`clew verify --lint`: the linter's section of the output, and its exit code."""

from __future__ import annotations

from dataclasses import replace

import click

_SHOWN_CLAIMS = 3


def with_lint(result, report: dict, *, strict: bool, config=None):
    """The verification ``result`` with the linter's ``report`` counted in.

    A finding on a claim keeps its exit code; ``LINT_ERROR`` ranks below all.
    """
    from ._exit_codes import LINT_ERROR, name_of, reason_of, worst_code
    from ._severity import KEY_BY_CODE, classify_exit, resolve_severity

    severities = resolve_severity(explicit=config, strict=strict, lint=True)
    fired = [] if report["ok"] else [LINT_ERROR]
    code, errors, warnings = classify_exit(fired, severities)
    code = worst_code([result.exit_code, code])
    return replace(
        result,
        exit_code=code,
        exit_name=name_of(code),
        reason=reason_of(code),
        severities={
            **result.severities,
            KEY_BY_CODE[LINT_ERROR]: severities[LINT_ERROR].value,
        },
        errors=[*result.errors, *errors],
        warnings=[*result.warnings, *warnings],
    )


def echo_lint(report: dict) -> None:
    """Print the linter's section: both groups, then the errors behind claims."""
    if report["status"] == "not_checked":
        click.echo(f"lint: NOT CHECKED - {report['reason']}")
        _echo_configuration(report["waived"]["configuration"])
        return
    note = f" - INCOMPLETE: {report['reason']}" if report["reason"] else ""
    click.echo(f"lint (scitex-dev {report['scitex_dev']}){note}")
    for key, title in (("behind_claims", "behind claims:"), ("other_files", "other files:")):
        n = report[key]
        click.echo(
            f"  {title:<14} {n['files']} file(s) checked, "
            f"{n['errors']} error(s), {n['warnings']} warning(s)"
        )
    for e in report["errors"]:
        click.echo(
            f"  [!!] {e['file']}:{e['line']} {e['rule']} {e['message']} "
            f"({_claims(e['claims'])})"
        )
    waived = report["waived"]
    for w in waived["behind_claims"]:
        scope = " in the whole file" if w["whole_file"] else ""
        many = f", {w['findings']} findings" if w["findings"] > 1 else ""
        click.echo(
            f"  [ex] {w['file']}:{w['line']} {w['rule']} waived{scope}{many}: "
            f"{w['reason'] or 'NO REASON GIVEN'} ({_claims(w['claims'])})"
        )
    if waived["other_files"]:
        click.echo(f"  [ex] waived in other files: {waived['other_files']}")
    _echo_configuration(waived["configuration"])
    for u in report["unreadable"]:
        used = f" ({_claims(u['claims'])})" if u["claims"] else ""
        click.echo(f"  [??] not checked: {u['file']}: {u['reason']}{used}")
    for f in report["left_out"]:
        click.echo(
            f"  [--] not checked: {f['file']}: {f['reason']} ({_claims(f['claims'])})"
        )
    if report["claims_without_script"]:
        ids = report["claims_without_script"]
        click.echo(f"  [--] no script on record behind {_claims(ids)}")
    for rule in report["skipped_rules"]:
        click.echo(f"  [--] not all rules ran: {rule['reason']}. Fix: {rule['remedy']}")
    click.echo(f"  all findings: {report['command']}")


def _echo_configuration(waived: dict) -> None:
    """One line for what the project's configuration takes out of the check."""
    parts = []
    for key, what in (("rules_off", "switched off"), ("rules_lowered", "lowered")):
        if waived.get(key):
            parts.append(f"{len(waived[key])} rule(s) {what} ({', '.join(waived[key])})")
    for key, what in (("excluded", "excluded"), ("not_scripts", "not held to script rules")):
        if waived.get(key):
            parts.append(f"{what}: {', '.join(waived[key])}")
    if parts:
        click.echo(f"  [ex] by configuration: {'; '.join(parts)}")


def _claims(ids: list[str]) -> str:
    more = f" and {len(ids) - _SHOWN_CLAIMS} more" if len(ids) > _SHOWN_CLAIMS else ""
    noun = "claim" if len(ids) == 1 else "claims"
    return f"{noun} {', '.join(ids[:_SHOWN_CLAIMS])}{more}"


# EOF
