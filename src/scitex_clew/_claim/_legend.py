#!/usr/bin/env python3
"""The reader's status legend: one definition for every surface.

A reader sees a claim in one of four colours (the display buckets of
``_model._DISPLAY_GROUPS``). What each colour means is written here once and
reused wherever Clew explains it: the manuscript's "Provenance marks" box
(``clew export-tex``, :mod:`._manuscript_tex`) and the ``legend`` block of
``claims.json`` (:mod:`._export`), which a Live Paper bundle carries and the
reader's Key shows. Hosts read the wording from those outputs; none of them
should keep its own copy.

The meanings follow what ``clew verify`` actually decides
(:func:`._verify.verify_claim` and :func:`._model._resolve_status`):

* ``verified``  -- the source file is unchanged since the claim was
  registered, the stated value matches it, and the recorded runs that
  produced the source still hold (a frozen input counts as holding).
* ``suspect``   -- not confirmed: never verified, saved without a record,
  a lineage that no longer holds or was never recorded (an upstream input
  changed, a run failed), a value that could not be located in its source,
  or (with a source manifest) no registered source reached.
* ``failed``    -- the value differs from its source, the source file
  changed since registration, or it is missing.
* ``exception`` -- a verified claim whose lineage passes through a node the
  author declared by hand, which the automatic check does not cover.
"""

from __future__ import annotations

#: Display bucket -> one plain line saying what it means to a reader.
STATUS_MEANINGS: dict[str, str] = {
    "verified": (
        "matches its source, and the recorded analysis behind that source "
        "still checks out."
    ),
    "suspect": (
        "not confirmed: never checked, or it could not be traced fully back "
        "to its recorded analysis."
    ),
    "failed": "differs from its source, or the source file changed or is gone.",
    "exception": (
        "matches its source, but one step behind it was declared by hand and "
        "is not checked automatically."
    ),
}

#: Bucket order every surface lists them in.
STATUS_ORDER: tuple[str, ...] = ("verified", "suspect", "failed", "exception")


def legend_line(status: str) -> str:
    """``"<status> — <meaning>"``: the one-line form a host shows as-is."""
    return f"{status} — {STATUS_MEANINGS[status]}"


def legend_statuses(palette: dict[str, str]) -> list[dict]:
    """The ``legend.statuses`` entries of ``claims.json``.

    Parameters
    ----------
    palette : dict
        Display bucket -> 6-hex colour (no ``#``).

    Returns
    -------
    list of dict
        One entry per bucket, in :data:`STATUS_ORDER`: ``status``, ``color``,
        ``marker``, ``meaning`` (the plain line) and ``label`` (status and
        meaning in one line, the field hosts have always shown).
    """
    return [
        {
            "status": status,
            "color": palette[status],
            "marker": "wavy-underline",
            "label": legend_line(status),
            "meaning": STATUS_MEANINGS[status],
        }
        for status in STATUS_ORDER
    ]


__all__ = ["STATUS_MEANINGS", "STATUS_ORDER", "legend_line", "legend_statuses"]

# EOF
