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

Every surface that explains the marks also says, in one small line, what
provided them (:func:`attribution_text`): a credit, not part of the verdict.
It is generic -- the tool, its version and its project page -- and says
nothing about the manuscript.
"""

from __future__ import annotations

import base64
from pathlib import Path

#: Display bucket -> one plain line saying what it means to a reader.
STATUS_MEANINGS: dict[str, str] = {
    "verified": "matches its source; the analysis behind it still checks out.",
    "suspect": "not confirmed: never checked, or its analysis trail is broken.",
    "failed": "differs from its source, or the source changed or is gone.",
    "exception": "matches its source, but a hand-declared step is not checked.",
}

#: Bucket order every surface lists them in.
STATUS_ORDER: tuple[str, ...] = ("verified", "suspect", "failed", "exception")


#: The project page the attribution line links to: the package's declared
#: Homepage (pyproject ``[project.urls]``). A plain URL, no tracking query.
PROJECT_URL = "https://github.com/ywatanabe1989/scitex-clew"

#: The attribution line without a version.
ATTRIBUTION_BASE = "Provenance marks provided by SciTeX Clew"


def _known_version(version) -> str:
    """``version`` as shown, or ``""`` when unknown (unset or a dev placeholder)."""
    text = str(version or "").strip()
    return "" if not text or text.startswith("0.0.0") else text


def attribution_text(version=None) -> str:
    """``"Provenance marks provided by SciTeX Clew vX.Y.Z"``.

    Without a known version (unset, or the ``0.0.0`` placeholder of an
    uninstalled checkout) the line ends at ``"SciTeX Clew"``.
    """
    known = _known_version(version)
    return f"{ATTRIBUTION_BASE} v{known}" if known else ATTRIBUTION_BASE


#: Clew's official mark: the ball-of-yarn icon of the SciTeX package icon set
#: (an original SciTeX drawing, not a Font Awesome icon), vendored unchanged.
#: The one source for every surface.
ICON_SVG = Path(__file__).resolve().parent / "_assets" / "clew.svg"

#: The same mark as a vector PDF for LaTeX, in SciTeX navy. Converted once from
#: :data:`ICON_SVG` (cairosvg, ink ``#111111`` -> ``#1a2a40``); the sidecar
#: ``clew.pdf.source.json`` records the SVG's SHA-256 so a test catches a mark
#: that changed without its PDF. Nothing is converted at compile time.
ICON_PDF = Path(__file__).resolve().parent / "_assets" / "clew.pdf"


def icon_data_uri() -> str | None:
    """:data:`ICON_SVG` as ``data:image/svg+xml;base64,...``, or None if absent."""
    try:
        raw = ICON_SVG.read_bytes()
    except OSError:
        return None
    return "data:image/svg+xml;base64," + base64.b64encode(raw).decode("ascii")


def legend_attribution(version=None) -> dict:
    """The ``legend.attribution`` block of ``claims.json``.

    Returns
    -------
    dict
        ``text`` (the line a host shows as-is, in small type), ``url``
        (:data:`PROJECT_URL`), ``icon`` (Clew's mark as an inline SVG data
        URI, for a host to draw at text height), ``tool``, and ``version``
        (``None`` when unknown).
    """
    return {
        "text": attribution_text(version),
        "url": PROJECT_URL,
        "icon": icon_data_uri(),
        "tool": "scitex-clew",
        "version": _known_version(version) or None,
    }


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


__all__ = [
    "ATTRIBUTION_BASE",
    "ICON_PDF",
    "ICON_SVG",
    "PROJECT_URL",
    "STATUS_MEANINGS",
    "STATUS_ORDER",
    "attribution_text",
    "icon_data_uri",
    "legend_attribution",
    "legend_line",
    "legend_statuses",
]

# EOF
