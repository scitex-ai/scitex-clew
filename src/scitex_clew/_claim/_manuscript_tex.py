#!/usr/bin/env python3
"""The "Provenance marks" data for a LaTeX manuscript — ``clew_rendered.tex``.

Clew owns WHAT the provenance marks say (which claims, their values, the
verdict of the last verification, the palette, the counts and the reader's
explanation); scitex-writer owns HOW they look (``clew_presentation.tex``:
wavy underlines, the boxed intro, the badge). This module is Clew's half of
that contract: it writes the include ``00_shared/clew_rendered.tex`` that the
writer's style reads.

Contract (every macro inside ``\\makeatletter`` ... ``\\makeatother``; claim ids
sanitized to ``[a-zA-Z0-9]``, the transform the writer applies to
``\\clewval{id}``)::

    \\definecolor{clewVerified|clewSuspect|clewUnverified|clewException}{HTML}{..}
    \\def\\clew@total{N}  \\def\\clew@verified{M}  \\def\\clew@allverified{0|1}
                                          (N, M: claims only, never citations)
    \\def\\clew@exceptions{E}              (claims resting on a hand-declared step)
    \\def\\clew@citations{K}              (citations, counted on their own)
    \\def\\clew@citationschecked{M}       (of those, looked up and compared)
    \\def\\clewCitationSummary{...}        (the citation line, ._legend; empty if K=0)
    \\def\\clew@version{X.Y.Z}
    \\def\\clewExplainerBody{...}          (the reader's explanation)
    \\def\\clewAttributionText{...}        (what provided the marks, ._legend)
    \\def\\clewAttributionURL{<url>}       (its project page)
    \\def\\clewAttributionAddress{...}     (its short address, readable on paper)
    \\def\\clewAttributionIcon{clew.pdf} (Clew's mark, a vector PDF beside it)
    \\@namedef{clew@meaning@<status>}{...} (one line per status, ._legend)
    \\@namedef{clew@val@<id>}{<value>}      (display-ready, verbatim;
                                          escaped when claim_value_format=plain)
    \\@namedef{clew@hex@<id>}{<6hex>}
    \\@namedef{clew@status@<id>}{verified|suspect|failed|exception}
    \\@namedef{clew@link@<id>}{<source>}    (LaTeX-escaped; only when known)

  Sentence claims (only when the manuscript has any; scitex-clew 0.71+):

    \\def\\clew@sentences{N}
    \\def\\clewSentenceLine{sentence --- linked to its evidence by the author; ...}
    \\def\\clewAuthorIcon{author.pdf}      (the author mark, a vector PDF beside it)
    \\def\\clewAuthorMark{...}             (draws that mark at text height, or nothing)
    \\@namedef{clew@kind@<id>}{sentence}   (per sentence claim)

  A sentence is linked to its evidence by the author, not by a deterministic
  check: the writer puts \\clewAuthorMark at the start of its mark, and the
  explanation ends with the sentence line, led by the same mark.

``clewUnverified`` is the writer's historical name for the red (``failed``)
colour; the status text itself uses Clew's four reader buckets.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

from ._legend import (
    AUTHOR_ICON_PDF,
    ICON_PDF,
    KIND_SENTENCE,
    PROJECT_ADDRESS,
    PROJECT_URL,
    STATUS_MEANINGS,
    STATUS_ORDER,
    attribution_text,
    citation_summary_text,
    kind_line,
)

#: Default output, relative to the writer workspace / project root.
DEFAULT_TEX_RELPATH = Path("00_shared") / "clew_rendered.tex"

#: Reader bucket -> the colour name ``clew_presentation.tex`` uses.
_COLOR_NAMES = {
    "verified": "clewVerified",
    "suspect": "clewSuspect",
    "failed": "clewUnverified",
    "exception": "clewException",
}

#: The reader's explanation, shown in the manuscript's "Provenance marks"
#: box. The manuscript is the subject; it says what a mark records and, as
#: plainly, what it does not (provenance, not correctness).
EXPLAINER_BODY = (
    "Underlined values and sentences in this manuscript are claims registered "
    "with SciTeX Clew. Each value is linked to the analysis output it came from, and its colour "
    "shows whether the value still matches that output at compile time "
    "(hover over a value to see its source). A mark records provenance: where "
    "a value came from and that it is unchanged since. It does not show that "
    "the analysis behind it is correct. A mark on a sentence means that the "
    "values and references it rests on passed their checks, not that the "
    "sentence is true."
)

#: scitex-writer registers ``\\vclaim`` values in Clew wrapped in this JSON
#: envelope; its ``display`` member is the string to show.
_WRITER_ENVELOPE = "scitex-writer-claim/1"

#: Prefix of a source outside the project: only the file name follows, the
#: directory belongs to the build host, not to the paper.
EXTERNAL_LINK_PREFIX = "external: "

_LATEX_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def sanitize_claim_id(claim_id) -> str:
    """``[a-zA-Z0-9]`` only: the key ``\\clewval{id}`` looks up."""
    return re.sub(r"[^a-zA-Z0-9]", "", str(claim_id))


def latex_escape(text: str) -> str:
    """Escape LaTeX-special characters of non-display text (paths, URLs)."""
    return "".join(_LATEX_ESCAPES.get(ch, ch) for ch in text)


def _display_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str) and value.lstrip().startswith("{"):
        try:
            payload = json.loads(
                value
            )  # stx-allow: STX-IO006 (an in-memory string, not a file)
        except ValueError:
            return value
        if isinstance(payload, dict) and payload.get("schema") == _WRITER_ENVELOPE:
            return str(payload.get("display") or "")
    return str(value)


#: ``metadata[PLAIN_VALUE_KEY] == "plain"``: the claim's ``claim_value`` is
#: reader text (a sentence as a reader sees it), not a LaTeX-ready display
#: string, so it is escaped before it is written into TeX.
PLAIN_VALUE_KEY = "claim_value_format"


def _tex_value(entry: dict) -> str:
    """The claim's display value as TeX: verbatim, or escaped plain text.

    The format is the feed entry's ``claim_value_format`` (what
    :func:`build_manuscript_feed` carries); a host-built feed may instead
    pass the claim's ``metadata``.
    """
    value = _display_value(entry.get("claim_value"))
    value_format = entry.get(PLAIN_VALUE_KEY)
    metadata = entry.get("metadata")
    if value_format is None and isinstance(metadata, dict):
        value_format = metadata.get(PLAIN_VALUE_KEY)
    if value_format == "plain":
        return latex_escape(value)
    return value


def _hex(value) -> str | None:
    if not value:
        return None
    text = str(value).lstrip("#").strip().upper()
    return text if re.fullmatch(r"[0-9A-F]{6}", text) else None


def _link(entry: dict) -> str:
    link = entry.get("link") or ""
    if not link:
        return ""
    if entry.get("source_file_external") and link == entry.get("source_file"):
        return EXTERNAL_LINK_PREFIX + PurePosixPath(str(link).replace("\\", "/")).name
    return str(link)


def _tex_safe_version(version) -> str:
    return re.sub(r"[^0-9A-Za-z.\-]", "", str(version or ""))


#: ``\\clewAuthorMark``: the author mark at text height, looked up beside the
#: include (``00_shared/`` from the compile workspace) and as given, exactly as
#: the writer finds Clew's attribution mark; nothing when the file is absent.
_AUTHOR_MARK = (
    "\\def\\clewAuthorMark{\\begingroup"
    "\\edef\\clew@authorpath{00_shared/\\clewAuthorIcon}%\n"
    "  \\expandafter\\IfFileExists\\expandafter{\\clew@authorpath}{}"
    "{\\edef\\clew@authorpath{\\clewAuthorIcon}}%\n"
    "  \\expandafter\\IfFileExists\\expandafter{\\clew@authorpath}"
    "{\\raisebox{-0.1em}{\\includegraphics[height=0.85em]{\\clew@authorpath}}"
    "\\kern0.2em}{}%\n"
    "  \\endgroup}"
)


def _sentence_lines(sentences: int, author_icon_file: str | None) -> list[str]:
    """The sentence-kind macros (empty list when there are no sentences)."""
    if not sentences:
        return []
    line = kind_line(KIND_SENTENCE).replace(" — ", " --- ")
    lines = [
        "",
        "%% --- sentence claims: linked to evidence by the author (._legend) ---",
        f"\\def\\clew@sentences{{{int(sentences)}}}",
        f"\\def\\clewSentenceLine{{{latex_escape(line)}}}",
    ]
    if author_icon_file and re.fullmatch(r"[A-Za-z0-9._-]+\.pdf", author_icon_file):
        lines.append(
            f"\\def\\clewAuthorIcon{{{author_icon_file}}}  %% beside this file"
        )
        lines.append(_AUTHOR_MARK)
    else:
        lines.append("\\def\\clewAuthorMark{}")
    return lines


def render_manuscript_tex(
    feed: dict, icon_file: str | None = None, author_icon_file: str | None = None
) -> str:
    """Render the unified feed (:func:`build_manuscript_feed`) as TeX.

    Pure: no store access, so a host can render a feed it received.

    Parameters
    ----------
    feed : dict
        The unified render feed (``schema_version`` ``1.7-unified``).
    icon_file : str, optional
        File name of Clew's mark (a PDF) placed beside ``clew_rendered.tex``;
        emitted as ``\\clewAttributionIcon`` for the attribution line.
    author_icon_file : str, optional
        File name of the author mark (a PDF) placed beside the file; emitted
        as ``\\clewAuthorIcon`` when the manuscript has sentence claims.

    Returns
    -------
    str
        The body of ``clew_rendered.tex``.
    """
    entries: Iterable[dict] = feed.get("claims") or []
    entries = list(entries)
    palette = {k: _hex(v) for k, v in (feed.get("palette") or {}).items()}
    attestation = feed.get("attestation") or {}
    counts = attestation.get("counts") or {}
    # Claims only: a citation gets a mark but is not a claim (see
    # build_manuscript_feed), so "N claims" matches claims.json and the viewer.
    claim_entries = [e for e in entries if e.get("claim_type") != "citation"]
    total = counts.get("total", len(claim_entries))
    verified = counts.get(
        "verified", sum(1 for e in claim_entries if e.get("status") == "verified")
    )
    # Neither verified nor open: the value matches its source, and a step
    # behind it was declared by hand. Counted apart so that a manuscript does
    # not have to call it "unverified".
    exceptions = counts.get(
        "exception", sum(1 for e in claim_entries if e.get("status") == "exception")
    )
    citation_counts = attestation.get("citation_counts") or {}
    citation_entries = [e for e in entries if e.get("claim_type") == "citation"]
    citations = citation_counts.get("total", len(citation_entries))
    checked = citation_counts.get(
        "checked", sum(1 for e in citation_entries if e.get("checked"))
    )
    failed_citations = citation_counts.get(
        "failed", sum(1 for e in citation_entries if e.get("status") == "failed")
    )
    citation_line = citation_summary_text(citations, checked, failed_citations)
    allverified = 1 if total and verified == total else 0

    lines = [
        "%% AUTO-GENERATED by scitex-clew (clew export-tex). Do not edit:",
        "%% re-run `clew export-tex` (scitex-writer does at every compile).",
        "\\makeatletter",
        "",
        "%% --- palette (Clew's colour-blind-safe reader buckets) ---",
    ]
    for bucket, name in _COLOR_NAMES.items():
        if palette.get(bucket):
            lines.append(f"\\definecolor{{{name}}}{{HTML}}{{{palette[bucket]}}}")
    lines += [
        "",
        "%% --- counts (from the last `clew verify`) ---",
        f"\\def\\clew@total{{{int(total)}}}",
        f"\\def\\clew@verified{{{int(verified)}}}",
        f"\\def\\clew@exceptions{{{int(exceptions)}}}",
        f"\\def\\clew@allverified{{{allverified}}}",
        f"\\def\\clew@citations{{{int(citations)}}}",
        f"\\def\\clew@citationschecked{{{int(checked)}}}",
        "",
        "%% --- the citation line (Clew owns the wording; ._legend) ---",
        f"\\def\\clewCitationSummary{{{latex_escape(citation_line)}}}",
    ]
    version = _tex_safe_version(attestation.get("version"))
    if version:
        lines.append(f"\\def\\clew@version{{{version}}}")
    sentences = sum(1 for e in entries if e.get("kind") == KIND_SENTENCE)
    lines += _sentence_lines(sentences, author_icon_file)
    # With sentence claims the explanation ends with the sentence line, led by
    # the author mark the reader will see at the start of each sentence.
    explainer = EXPLAINER_BODY
    if sentences:
        explainer += "\\par\\smallskip\\clewAuthorMark\\clewSentenceLine"
    lines += [
        "",
        "%% --- the reader's explanation (Clew owns the wording) ---",
        f"\\def\\clewExplainerBody{{{explainer}}}",
        "",
        "%% --- what provided the marks (one small credit line; ._legend) ---",
        f"\\def\\clewAttributionText{{{latex_escape(attribution_text(version))}}}",
        f"\\def\\clewAttributionURL{{{PROJECT_URL}}}",
        f"\\def\\clewAttributionAddress{{{latex_escape(PROJECT_ADDRESS)}}}",
    ]
    if icon_file and re.fullmatch(r"[A-Za-z0-9._-]+\.pdf", icon_file):
        lines.append(f"\\def\\clewAttributionIcon{{{icon_file}}}  %% beside this file")
    lines += [
        "",
        "%% --- what each status means (one definition: scitex_clew._claim._legend) ---",
    ]
    for status in STATUS_ORDER:
        lines.append(
            f"\\@namedef{{clew@meaning@{status}}}{{{latex_escape(STATUS_MEANINGS[status])}}}"
        )
    lines += [
        "",
        "%% --- per-claim data ---",
    ]
    for entry in entries:
        key = sanitize_claim_id(entry.get("claim_id") or "")
        if not key:
            continue
        status = str(entry.get("status") or "suspect")
        color = _hex(entry.get("display_color")) or palette.get(status)
        lines.append(f"%% {entry.get('claim_id')} [{status}]")
        lines.append(f"\\@namedef{{clew@val@{key}}}{{{_tex_value(entry)}}}")
        if color:
            lines.append(f"\\@namedef{{clew@hex@{key}}}{{{color}}}")
        lines.append(f"\\@namedef{{clew@status@{key}}}{{{status}}}")
        link = _link(entry)
        if link:
            lines.append(f"\\@namedef{{clew@link@{key}}}{{{latex_escape(link)}}}")
        if entry.get("kind") == KIND_SENTENCE:
            lines.append(f"\\@namedef{{clew@kind@{key}}}{{{KIND_SENTENCE}}}")
        lines.append("")
    lines.append("\\makeatother")
    return "\n".join(lines) + "\n"


def _place_icon(directory: Path, icon: Path = ICON_PDF) -> str | None:
    """Copy a vector mark (Clew's by default) into ``directory``; its name, or None."""
    target = directory / icon.name
    try:
        data = icon.read_bytes()
        if not target.is_file() or target.read_bytes() != data:
            target.write_bytes(data)
    except OSError:
        return None
    return icon.name


def export_manuscript_tex(
    path: str | Path | None = None,
    *,
    verify: bool = True,
    strict: bool = False,
) -> Path:
    """Write ``clew_rendered.tex``: the provenance marks of a LaTeX manuscript.

    scitex-writer calls this at every compile (``clew export-tex``) and its
    ``clew_presentation.tex`` renders the result: a "Provenance marks" box
    with the explanation, a badge "N claims, M unverified", and a coloured
    wavy underline on every ``\\clewval{id}``.

    Parameters
    ----------
    path : str | Path, optional
        Output file. Default ``<project_root>/00_shared/clew_rendered.tex``.
    verify : bool, optional
        Re-verify every claim first (``clew verify``), so the marks show the
        state at this compile, not at the last manual verify. Default True.
    strict : bool, optional
        Verify in strict mode (a claim also needs computation lineage).

    Returns
    -------
    Path
        The file written (absolute).

    Examples
    --------
    >>> import scitex_clew as clew
    >>> clew.export_manuscript_tex("paper/00_shared/clew_rendered.tex")
    PosixPath('.../paper/00_shared/clew_rendered.tex')
    """
    from ._manuscript import build_manuscript_feed

    if path is None:
        from .._db import _core as _db_core

        path = Path(_db_core._find_project_root()) / DEFAULT_TEX_RELPATH
    path = Path(path).resolve()

    if verify:
        from ._verify import verify_all_claims

        # The outcome is written back to each claim's stored status, which
        # the feed below reads; the exit code is the gate's business, not
        # the marks' (a failing claim is shown red, not hidden).
        verify_all_claims(strict=strict)

    path.parent.mkdir(parents=True, exist_ok=True)
    icon_file = _place_icon(path.parent)
    feed = build_manuscript_feed()
    author_icon_file = None
    if any(e.get("kind") == KIND_SENTENCE for e in feed.get("claims") or []):
        author_icon_file = _place_icon(path.parent, AUTHOR_ICON_PDF)
    tex = render_manuscript_tex(
        feed, icon_file=icon_file, author_icon_file=author_icon_file
    )
    path.write_text(tex, encoding="utf-8")
    return path


__all__ = [
    "DEFAULT_TEX_RELPATH",
    "EXPLAINER_BODY",
    "export_manuscript_tex",
    "render_manuscript_tex",
    "sanitize_claim_id",
]

# EOF
