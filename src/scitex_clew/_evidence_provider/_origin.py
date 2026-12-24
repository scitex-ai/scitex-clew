#!/usr/bin/env python3
"""Where a number comes from: the registered claims that hold it, or "not known".

One question, one answer, for a person or an assistant asked about a number in
a text. The verdict is the evidence report's, so it is the one a reader of the
Live Paper sees. A number that no registered claim holds is ``known: False``;
nothing here guesses, computes or registers. The check it reads is the report's,
which stores each claim's verdict as every check does.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from pathlib import Path

__all__ = ["format_origin", "origin"]


def _number(text) -> Decimal | None:
    """``text`` as a finite number (``31.9`` and ``31.90`` are the same one)."""
    try:
        number = Decimal(str(text).strip().replace(",", "").replace("\u2212", "-"))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _parts(value) -> Iterable:
    """The single values in a claim's value (a statistic holds several)."""
    if isinstance(value, dict):
        for part in value.values():
            yield from _parts(part)
    elif isinstance(value, (list, tuple)):
        for part in value:
            yield from _parts(part)
    elif value is not None and not isinstance(value, bool):
        yield value


def _holds(claim, asked: str) -> bool:
    """Whether the claim is the one named, or states the number asked about."""
    if claim.claim_id == asked:
        return True
    number = _number(asked)
    for part in (*_parts(claim.checked_value), claim.claim_value):
        if part is None:
            continue
        if str(part).strip() == asked:
            return True
        if number is not None and _number(part) == number:
            return True
    return False


def _run_of(claim) -> str | None:
    """The run that computed the claim's source file, when one is recorded."""
    if claim.source_session or not claim.source_file:
        return claim.source_session
    from .._chain._routes import resolve_producer
    from .._db import get_db

    return resolve_producer(get_db(), claim.source_file, claim.source_hash)


def _script_of(run_id: str | None, root: Path) -> str | None:
    if not run_id:
        return None
    from .._db import get_db
    from ._graph import relative_to_root

    script = (get_db().get_run(run_id) or {}).get("script_path")
    return relative_to_root(script, root) if script else None


def origin(
    asked: str,
    document: str | Path | None = None,
    project_root: str | Path | None = None,
) -> dict:
    """The registered claims behind ``asked``: a claim id or a number as written.

    Parameters
    ----------
    asked
        A claim id, or the number as the text has it (``"31.9"``). Numbers are
        compared by value, never rounded.
    document
        Only claims placed in this file.
    project_root
        The project; the current one when omitted.

    Returns
    -------
    dict
        ``known`` is False when no registered claim holds it; the origin is then
        not known. ``matches`` lists every claim that does: ``claim_id``,
        ``stated_text``, ``location``, ``source`` (file, locator, value there
        now), ``run``, ``script``, ``state`` and ``reason`` of the evidence
        report. Several matches mean that equal digits occur more than once.
    """
    from .._claim import list_claims
    from .._core._project_root import resolve_project_root
    from .._db._paths import project_root as project_root_cm
    from ._report import _CLAIM_LIMIT, build_evidence_report

    asked = str(asked).strip()
    if not asked:
        raise ValueError("name a claim or give a number")
    root = Path(resolve_project_root(explicit=project_root)["project_root"]).resolve()
    where = (root / document).resolve() if document is not None else None
    with project_root_cm(root):
        found = {
            claim.claim_id: claim
            for claim in list_claims(limit=_CLAIM_LIMIT)
            if _holds(claim, asked)
            and (where is None or (root / claim.file_path).resolve() == where)
        }
        if not found:
            return {"asked": asked, "known": False, "matches": []}
        report = build_evidence_report(root, found, {"with_graphs": False})
        matches = []
        for entry in report["claims"]:
            run_id = _run_of(found[entry["claim_id"]])
            matches.append(
                {
                    **{
                        name: entry[name]
                        for name in ("claim_id", "stated_text", "location", "source")
                    },
                    "run": run_id,
                    "script": _script_of(run_id, root),
                    "state": entry["state"],
                    "reason": entry["reason"],
                }
            )
    return {"asked": asked, "known": bool(matches), "matches": matches}


def format_origin(found: dict) -> str:
    """:func:`origin`'s answer as text."""
    if not found["known"]:
        return f"{found['asked']}: not known. No registered claim holds it."
    lines = []
    if len(found["matches"]) > 1:
        lines.append(f"{found['asked']}: {len(found['matches'])} registered claims hold it")
    for match in found["matches"]:
        lines.append(f"{match['claim_id']}: {match['stated_text']}")
        lines.append(f"  in the text:  {match['location']['label'] or 'not recorded'}")
        lines.append(f"  source file:  {match['source']['file'] or 'none'}")
        lines.append(f"  computed by:  {match['script'] or 'no recorded run'}")
        lines.append(f"  state:        {match['state']} ({match['reason']})")
    return "\n".join(lines)


# EOF
