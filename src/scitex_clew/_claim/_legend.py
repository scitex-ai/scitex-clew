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
    # Provenance only: the explainer says a mark does not show the analysis is
    # correct, so this line must not claim it does (two reviews of the TSUBAME
    # paper read the old "the analysis behind it still checks out" that way).
    "verified": "matches its source; the runs that produced it are unchanged.",
    "suspect": "not confirmed: never checked, or its analysis trail is broken.",
    "failed": "differs from its source, or the source changed or is gone.",
    "exception": "matches its source, but a hand-declared step is not checked.",
}

#: Bucket order every surface lists them in.
STATUS_ORDER: tuple[str, ...] = ("verified", "suspect", "failed", "exception")


#: Citations are their own kind of claim: the source is the cited work. They
#: are shown in the same four states, each with its own meaning; a citation is
#: an exception when an author vouches for a reference no lookup can find.
CITATION_STATUS_ORDER: tuple[str, ...] = ("verified", "suspect", "failed", "exception")

#: Citation state -> one plain line saying what it means to a reader.
CITATION_MEANINGS: dict[str, str] = {
    "verified": "its DOI resolves and the title, author and year match the record.",
    "suspect": "not checked against its source: no DOI, or no lookup was available.",
    "failed": "its DOI does not resolve, the record differs, or the entry is gone.",
    "exception": "no DOI and no lookup finds it; an author declared it real by hand "
    "(the reason is shown). The author's word, not a check.",
}

#: Citation check outcome (``scitex_clew._citation._check``) -> the reason a
#: reader sees for that one citation.
CITATION_OUTCOME_REASONS: dict[str, str] = {
    "matched": "The DOI resolves and the record's title, first author and year match the entry.",
    "manual": "Declared exception: verified by hand (no DOI; not resolved by any lookup)",
    "manual_no_reason": (
        "The entry has no DOI and its manually_verified field gives no reason; "
        "write why the reference is real, or add its DOI."
    ),
    "no_doi": "The entry has no DOI or arXiv identifier, so it could not be looked up.",
    "unchecked": "Not checked: no lookup could answer for this DOI.",
    "incomplete": "The DOI resolves, but the title could not be compared.",
    "unresolved": "The DOI does not resolve to any record.",
    "mismatch": "The DOI resolves, but the record differs from the entry",
    "missing": "Cited, but the bibliography has no entry for this key.",
    "missing_since": "The entry was removed from the bibliography after it was checked.",
    "changed": "The entry changed after it was checked; compile again to re-check it.",
}


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def citation_summary_text(total: int, checked: int, failed: int = 0) -> str:
    """``"K citations, M checked against their source"`` (+ how many failed).

    ``checked`` counts citations whose DOI was looked up and compared;
    ``failed`` those in the failed state (not resolving, differing or gone).
    Empty string when there are no citations.
    """
    total, checked, failed = int(total), int(checked), int(failed)
    if total <= 0:
        return ""
    text = f"{_plural(total, 'citation')}, {checked} checked against their source"
    if failed:
        text += f"; {failed} failed"
    return text


def legend_citations(palette: dict[str, str]) -> dict:
    """The ``legend.citations`` block of ``claims.json``: the citation states."""
    return {
        "statuses": [
            {
                "status": status,
                "color": palette[status],
                "marker": "wavy-underline",
                "label": f"{status} — {CITATION_MEANINGS[status]}",
                "meaning": CITATION_MEANINGS[status],
            }
            for status in CITATION_STATUS_ORDER
        ],
    }


#: The project page the attribution line links to: the package's declared
#: Homepage (pyproject ``[project.urls]``). A plain URL, no tracking query.
PROJECT_URL = "https://github.com/scitex-ai/scitex-clew"

#: The same address in its short written form, shown beside the credit line so
#: it can be read (and typed) from paper, where a link cannot be followed.
PROJECT_ADDRESS = PROJECT_URL.removeprefix("https://")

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


def _svg_data_uri(path: Path) -> str | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    return "data:image/svg+xml;base64," + base64.b64encode(raw).decode("ascii")


def icon_data_uri() -> str | None:
    """:data:`ICON_SVG` as ``data:image/svg+xml;base64,...``, or None if absent."""
    return _svg_data_uri(ICON_SVG)


#: Claim kinds a reader must tell apart from a checked value. A sentence is
#: linked to its evidence by its author (or an assistant the author directs),
#: not by a deterministic check, so it may show green yet carries the author's
#: mark: the author is responsible for that link.
KIND_SENTENCE = "sentence"
KIND_LABELS: dict[str, str] = {
    KIND_SENTENCE: "Sentence · author's responsibility",
}
KIND_MEANINGS: dict[str, str] = {
    KIND_SENTENCE: "linked to its evidence by the author; the author is responsible.",
}

#: The author mark: Font Awesome Free 6.7.2 "user-pen" (CC BY 4.0), vendored
#: unchanged with its credit comment. The one source for every surface.
AUTHOR_ICON_SVG = Path(__file__).resolve().parent / "_assets" / "author.svg"

#: The same mark as a vector PDF for LaTeX, in SciTeX navy, converted once from
#: :data:`AUTHOR_ICON_SVG` like :data:`ICON_PDF` (sidecar
#: ``author.pdf.source.json``). Nothing is converted at compile time.
AUTHOR_ICON_PDF = Path(__file__).resolve().parent / "_assets" / "author.pdf"

#: The licence line a host shows wherever it draws the author mark.
AUTHOR_ICON_CREDIT = "Author icon: Font Awesome Free 6.7.2 (user-pen), CC BY 4.0"


def claim_kind(claim_type, metadata=None) -> str | None:
    """``"sentence"`` for a claim the author links to its evidence, else None.

    A scitex-writer sentence claim says so in ``metadata.type``; a plain
    ``text`` claim without a writer type is prose too. A writer citation is
    also stored as ``text`` but is its own kind (``metadata.type``
    ``"citation"``), so it is not a sentence.
    """
    declared = metadata.get("type") if isinstance(metadata, dict) else None
    if declared == KIND_SENTENCE or (claim_type == "text" and declared is None):
        return KIND_SENTENCE
    return None


#: ``evidence_relation`` of a claim whose link to its evidence is the author's
#: reading (evidence-report contract; Live Paper shows no check scope for it).
AUTHOR_INTERPRETATION = "author_interpretation"


def evidence_relation(claim_type, metadata=None) -> str | None:
    """:data:`AUTHOR_INTERPRETATION` for a sentence, else what the caller declared.

    ``metadata["evidence_relation"]`` lets the author say so for a claim of
    another type, too. None: nothing to say beyond Clew's own checks.
    """
    if claim_kind(claim_type, metadata) == KIND_SENTENCE:
        return AUTHOR_INTERPRETATION
    declared = metadata.get("evidence_relation") if isinstance(metadata, dict) else None
    return declared if isinstance(declared, str) and declared else None


def kind_line(kind: str) -> str:
    """``"sentence — <meaning>"``: the one-line form a host shows as-is."""
    return f"{kind} — {KIND_MEANINGS[kind]}"


def legend_kinds() -> dict:
    """The ``legend.kinds`` block of ``claims.json``.

    Returns
    -------
    dict
        ``{"sentence": {kind, label, meaning, line, icon, icon_credit}}``: what
        a host shows beside a sentence claim. ``icon`` is the author mark as an
        inline SVG data URI, ``icon_credit`` its licence line.
    """
    return {
        kind: {
            "kind": kind,
            "label": KIND_LABELS[kind],
            "meaning": KIND_MEANINGS[kind],
            "line": kind_line(kind),
            "icon": _svg_data_uri(AUTHOR_ICON_SVG),
            "icon_credit": AUTHOR_ICON_CREDIT,
        }
        for kind in KIND_LABELS
    }


def legend_attribution(version=None) -> dict:
    """The ``legend.attribution`` block of ``claims.json``.

    Returns
    -------
    dict
        ``text`` (the line a host shows as-is, in small type), ``url``
        (:data:`PROJECT_URL`), ``address`` (:data:`PROJECT_ADDRESS`, the short
        written form a host may show beside the text, in small grey type), ``icon`` (Clew's mark as an inline SVG data
        URI, for a host to draw at text height), ``tool``, and ``version``
        (``None`` when unknown).
    """
    return {
        "text": attribution_text(version),
        "url": PROJECT_URL,
        "address": PROJECT_ADDRESS,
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
    "AUTHOR_ICON_CREDIT",
    "AUTHOR_ICON_PDF",
    "AUTHOR_ICON_SVG",
    "AUTHOR_INTERPRETATION",
    "CITATION_MEANINGS",
    "CITATION_OUTCOME_REASONS",
    "CITATION_STATUS_ORDER",
    "ICON_PDF",
    "ICON_SVG",
    "KIND_LABELS",
    "KIND_MEANINGS",
    "KIND_SENTENCE",
    "PROJECT_ADDRESS",
    "PROJECT_URL",
    "STATUS_MEANINGS",
    "STATUS_ORDER",
    "attribution_text",
    "citation_summary_text",
    "claim_kind",
    "evidence_relation",
    "icon_data_uri",
    "kind_line",
    "legend_attribution",
    "legend_citations",
    "legend_kinds",
    "legend_line",
    "legend_statuses",
]

# EOF
