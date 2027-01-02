#!/usr/bin/env python3
r"""One title normaliser for every SciTeX citation check.

A bib entry's title is LaTeX source; a registry's title is Unicode text,
sometimes with HTML markup (Crossref: ``<i>``, ``<sup>``, ``&amp;``). Two
checks used to compare them with two different normalisers and disagreed on
the same DOI. This module is the single source of truth: clew's citation
check uses it, and scitex-writer passes :func:`title_similarity` to
scitex-scholar's verifier, so both read a title the same way.

What it handles (each case has a test):

* LaTeX: case-protecting braces (``{EEG}``), text commands (``\emph{x}``,
  ``\textit{x}``), accents (``M\"{u}ller``, ``\'{e}``, ``\v{c}``, ``{\'\i}``),
  special letters (``\ss``, ``\o``, ``\ae``) without eating longer commands
  (``\omega``, ``\ldots``, ``\textbf``), escapes (``\&``, ``\%``, ``\_``),
  ties (``~``), math mode (``$\alpha$``, ``$^{13}$C``) with Greek letters
  kept as letters, and ``--`` / ``---`` dashes.
* HTML: entities (``&amp;``, ``&#x2013;``) and tags (``<i>``, ``<sup>``,
  MathML ``<mml:mi>``), leaving ``p < 0.05`` alone.
* Unicode: NFKC (ligatures, full-width forms), case folding (``ß`` ->
  ``ss``), diacritics dropped (``é`` -> ``e``), every dash and punctuation
  mark read as a word break, non-Latin letters kept.
* Subtitles: a title equal to the other's leading part (subtitle omitted on
  one side, any separator) matches; :func:`has_main_title` finds a main title
  that is too short a share of the whole for that.
"""

from __future__ import annotations

import difflib
import html
import re
import unicodedata
from typing import Any

#: Similarity at or above which two titles are the same title (clew's check).
TITLE_MATCH_THRESHOLD = 0.9

#: A title that is the other's leading part (subtitle omitted) must still be
#: at least this share of it, so "Neural" does not match "Neural networks".
SUBTITLE_PREFIX_SHARE = 0.6

# -- LaTeX -> Unicode -------------------------------------------------------------

#: LaTeX accent command -> Unicode combining mark (``M\"{u}ller`` -> ``Müller``).
_COMBINING = {
    "`": "\u0300", "'": "\u0301", "^": "\u0302", "~": "\u0303", "=": "\u0304",
    "u": "\u0306", ".": "\u0307", '"': "\u0308", "r": "\u030a", "H": "\u030b",
    "v": "\u030c", "d": "\u0323", "c": "\u0327", "k": "\u0328", "b": "\u0331",
    "t": "\u0361",
}  # fmt: skip
#: Symbol accents: ``\'e``, ``\'{e}``, ``\' {e}``.
_SYMBOL_ACCENT = re.compile(
    r"\\([`'^\"~=.])\s*(?:\{\s*([A-Za-z])\s*\}|([A-Za-z]))"
)
#: Letter accents need a brace or a space after them, so ``\textbf`` /
#: ``\url`` / ``\cite`` are commands, not ``\t`` / ``\u`` / ``\c`` accents.
_LETTER_ACCENT = re.compile(r"\\([uvHtcdbkr])(?:\s*\{\s*([A-Za-z])\s*\}|\s+([A-Za-z]))")
#: Special letters, only as whole commands (``\o`` but not ``\omega``).
_SPECIAL_LETTERS = {
    "ss": "ss", "o": "ø", "O": "Ø", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ",
    "aa": "å", "AA": "Å", "l": "ł", "L": "Ł", "i": "i", "j": "j",
}  # fmt: skip
_SPECIAL_RE = re.compile(
    r"\\("
    + "|".join(sorted(_SPECIAL_LETTERS, key=len, reverse=True))
    + r")(?![A-Za-z])(?:\{\})?"
)
_ESCAPES = {
    r"\&": "&",
    r"\%": "%",
    r"\$": "$",
    r"\_": "_",
    r"\#": "#",
    r"\{": "",
    r"\}": "",
}
#: Greek letter commands (math mode) -> the letter itself.
_GREEK = dict(
    zip(
        (
            "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta",
            "iota", "kappa", "lambda", "mu", "nu", "xi", "omicron", "pi", "rho",
            "sigma", "tau", "upsilon", "phi", "chi", "psi", "omega",
        ),
        "αβγδεζηθικλμνξοπρστυφχψω",
    )
)  # fmt: skip
_GREEK.update({k.capitalize(): v.upper() for k, v in list(_GREEK.items())})
_GREEK.update({"varepsilon": "ε", "vartheta": "θ", "varphi": "φ",
               "varrho": "ρ", "varsigma": "ς", "varpi": "π"})  # fmt: skip
_GREEK_RE = re.compile(
    r"\\(" + "|".join(sorted(_GREEK, key=len, reverse=True)) + r")(?![A-Za-z])"
)
_COMMAND = re.compile(r"\\[A-Za-z]+\*?\s*")

# -- HTML ---------------------------------------------------------------------------

#: A tag: ``<i>``, ``</sup>``, ``<mml:mi mathvariant="normal">``, ``<br/>``.
#: ``p < 0.05`` is not one (a tag name follows ``<`` immediately).
_TAG = re.compile(r"</?[A-Za-z][\w:.-]*(?:\s[^<>]*)?/?>")


def plain_text(value: str | None) -> str:
    """LaTeX or HTML field text as plain Unicode (accents kept, markup removed).

    For display as well as comparison: ``M\\"{u}ller`` -> ``Müller``,
    ``$\\alpha$-synuclein`` -> ``α-synuclein``, ``A &amp; B`` -> ``A & B``.
    """
    text = str(value or "")
    if "&" in text or "<" in text:
        text = _TAG.sub("", html.unescape(text))  # inline markup: <i>, <sup>
    text = re.sub(r"(?<!\\)\$", "", text)  # math-mode delimiters
    for escape, repl in _ESCAPES.items():
        text = text.replace(escape, repl)
    text = _SPECIAL_RE.sub(lambda m: _SPECIAL_LETTERS[m.group(1)], text)
    text = _SYMBOL_ACCENT.sub(
        lambda m: (m.group(2) or m.group(3)) + _COMBINING[m.group(1)], text
    )
    text = _LETTER_ACCENT.sub(
        lambda m: (m.group(2) or m.group(3)) + _COMBINING[m.group(1)], text
    )
    text = _GREEK_RE.sub(lambda m: _GREEK[m.group(1)], text)
    text = _COMMAND.sub(" ", text)  # remaining commands: \emph, \textit, ...
    text = text.replace("---", "\u2014").replace("--", "\u2013")
    text = text.replace("~", " ")
    text = text.replace("{", "").replace("}", "").replace("\\", "")
    return unicodedata.normalize("NFC", " ".join(text.split()))


def fold(text: str | None) -> str:
    """Comparison form: NFKC, case-folded, accent-free, words only.

    Punctuation, dashes, ``^`` / ``_`` and symbols become word breaks;
    letters of any script and digits are kept.
    """
    text = unicodedata.normalize("NFKC", str(text or "")).casefold()
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[\W_]+", " ", stripped).split())


def normalize_title(value: str | None) -> str:
    """A title (LaTeX, HTML or plain) in comparison form: ``fold(plain_text(v))``."""
    return fold(plain_text(value))


def title_similarity(a: str | None, b: str | None) -> float:
    """Similarity of two titles in [0, 1] after :func:`normalize_title`.

    1.0 when they are equal, or when one is the other's leading part and at
    least :data:`SUBTITLE_PREFIX_SHARE` of it (a subtitle left out); else the
    :class:`difflib.SequenceMatcher` ratio, rounded to 3 places. 0.0 when
    either is empty.
    """
    na, nb = normalize_title(a), normalize_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    short, long_ = sorted((na, nb), key=len)
    if long_.startswith(short + " ") and len(short) >= SUBTITLE_PREFIX_SHARE * len(
        long_
    ):
        return 1.0
    return round(difflib.SequenceMatcher(None, na, nb).ratio(), 3)


#: Where a subtitle can begin in :func:`plain_text`: a colon, a dash between
#: spaces, an em dash. A hyphen inside a word is none.
_SUBTITLE_START = re.compile(r":\s|\s[-\u2013\u2014]\s|\u2014")

#: Titles of parts that many volumes have. One author can write several of them
#: in a year, so such a main title does not tell which work is meant.
_HEADINGS = frozenset(
    "abstract addendum afterword appendix comment commentary conclusion "
    "conclusions correction corrigendum discussion editorial erratum foreword "
    "introduction overview perspective preface reply response review summary "
    "viewpoint".split()
)


def has_main_title(title: str | None, main: str | None) -> bool:
    """True when ``title`` is the whole of ``main`` followed by a subtitle.

    For a record that has no subtitle: what follows in ``title`` can then not
    be checked against it, and the caller has to say so.
    """
    text, whole = plain_text(title), normalize_title(main)
    return bool(whole) and any(
        normalize_title(text[: m.start()]) == whole and fold(text[m.end() :])
        for m in _SUBTITLE_START.finditer(text)
    )


def is_heading(title: str | None) -> bool:
    """True for ``Introduction``, ``Editorial``, ...: no title of one work."""
    return normalize_title(title) in _HEADINGS


def titles_match(
    a: str | None, b: str | None, threshold: float = TITLE_MATCH_THRESHOLD
) -> bool:
    """True when :func:`title_similarity` reaches ``threshold``."""
    return title_similarity(a, b) >= threshold


#: Note of a title whose main part alone could be compared.
SUBTITLE_NOT_CONFIRMED = "subtitle not confirmed: the record has none"


def compare_title(
    title: str | None, record: dict[str, Any], *, same_work: bool
) -> dict[str, Any]:
    """A bib title against a record's, with and without the record's subtitle.

    Returns ``{"entry", "source", "match"}``, ``match`` None when either side
    has no title. ``same_work``: first author and year match. Then an entry
    "its title: a subtitle" matches a record that has no subtitle, and a
    ``note`` says that the subtitle was not confirmed.
    """
    entry, source = plain_text(title), plain_text(record.get("title"))
    main, subtitle = record.get("title"), record.get("subtitle")
    out: dict[str, Any] = {"entry": entry or None, "source": source or None}
    if not entry or not source:
        return {**out, "match": None}
    if subtitle:
        normalized_main = normalize_title(main)
        normalized_entry = normalize_title(entry)
        if normalized_main and normalized_entry.startswith(f"{normalized_main} "):
            # A cited subtitle can be checked against the registry subtitle.
            # The generic prefix match would otherwise accept a different one.
            return {
                **out,
                "match": normalized_entry == normalize_title(f"{main}: {subtitle}"),
            }
    match = titles_match(entry, main) or (
        bool(subtitle) and titles_match(entry, f"{main}: {subtitle}")
    )
    if not subtitle and has_main_title(title, main):
        match = match or (same_work and not is_heading(main))
        if match:
            out["note"] = SUBTITLE_NOT_CONFIRMED
    return {**out, "match": match}


__all__ = [
    "SUBTITLE_NOT_CONFIRMED",
    "SUBTITLE_PREFIX_SHARE",
    "TITLE_MATCH_THRESHOLD",
    "compare_title",
    "fold",
    "has_main_title",
    "is_heading",
    "normalize_title",
    "plain_text",
    "title_similarity",
    "titles_match",
]

# EOF
