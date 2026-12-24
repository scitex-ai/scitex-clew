#!/usr/bin/env python3
"""The exit code and the closing sentence of a check over the provenance graph.

Shared by ``clew chain``, ``dag``, ``rerun-dag`` and ``rerun-claims``:

* passed: ``0``;
* failed: ``10`` (``UNVERIFIED``);
* nothing was checked or run: never ``0``. ``20`` (``NO_CLAIMS``) when there is
  no claim to start from, otherwise ``10``, with a sentence that says so and
  what to do.
"""

from __future__ import annotations

import click

from ._exit_codes import NO_CLAIMS, OK, UNVERIFIED

_RECORD = (
    "run the script that writes it under @stx.session (or clew.session), then "
    "repeat this command"
)


def _few(items: list[str], limit: int = 3) -> str:
    more = f" and {len(items) - limit} more" if len(items) > limit else ""
    return ", ".join(items[:limit]) + more


def unrecorded(files) -> list[str]:
    """Those of ``files`` that no recorded run wrote."""
    from scitex_clew._db import get_db

    files = [str(f) for f in files]
    producers = get_db().find_producer_records(files)
    return [f for f in files if not producers.get(f)]


def count_claims(file_path=None, claim_type=None) -> int:
    """How many claims (at most one is read) a claims check would start from."""
    from scitex_clew._claim import list_claims

    return len(list_claims(file_path=file_path, claim_type=claim_type, limit=1))


def judge(
    verified: bool,
    num_runs: int,
    *,
    named=(),
    claims: int | None = None,
    rerun: bool = False,
    runs=(),
) -> tuple[int, str | None]:
    """``(exit code, sentence or None)`` of a finished check.

    ``named`` are the files the check started from by request (targets, or the
    sources of the claims), ``claims`` the number of claims (None: not a claims
    check), ``runs`` the re-executed runs.
    """
    nothing = "nothing was run" if rerun else "nothing was checked"
    if claims == 0:
        return NO_CLAIMS, (
            f"{nothing}: no claim is registered for this selection; register one "
            "with `clew claim add`"
        )
    left_out = unrecorded(named) if named else []
    if num_runs == 0:
        if claims:
            why = "no claim rests on a file that a recorded run wrote"
        elif named:
            why = f"no recorded run wrote {_few(left_out or list(named))}"
        else:
            why = "no output is recorded in this project"
        return UNVERIFIED, f"{nothing}: {why}; {_RECORD}"
    if rerun:
        idle = [_why_not_run(r) for r in runs]
        if all(idle):
            return (
                UNVERIFIED,
                f"{nothing} to its end: {_few(list(dict.fromkeys(idle)))}",
            )
    sentence = None
    if left_out:
        sentence = (
            f"not {'run' if rerun else 'checked'}: no recorded run wrote "
            f"{_few(left_out)}; {_RECORD}"
        )
        if claims is None:  # the user named this file
            return UNVERIFIED, sentence
    return (OK if verified else UNVERIFIED), sentence


def _why_not_run(run) -> str | None:
    """Why ``run`` was not re-executed to its end, or None when it was."""
    if run.provenance == "exception":
        return (
            f"{run.session_id} is a hand-declared step, which is never "
            "re-executed (`clew verify` checks its files)"
        )
    if run.status.value in ("unknown", "missing"):
        return run.reason
    return None


def finish(
    ctx: click.Context, code: int, sentence: str | None, json_mode: bool
) -> None:
    """Say ``sentence`` (in JSON it is already the field ``message``) and exit."""
    if sentence and not json_mode:
        click.echo(sentence, err=True)
    ctx.exit(code)


# EOF
