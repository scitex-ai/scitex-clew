#!/usr/bin/env python3
r"""The citation check: a bib entry against the work its DOI names.

A citation claim's source is the cited work. This module records the two
pieces of evidence for it:

1. **The entry.** Which bibliography file holds it and a SHA-256 over its
   fields (:func:`entry_sha256`), so a later edit or removal is seen.
2. **The resolution.** Whether the DOI resolves (through an offline resolver,
   :mod:`._resolve`) and, field by field, whether the record's title, first
   author and year match the entry (:func:`compare_fields`).

Outcomes (:data:`OUTCOME_GROUP` maps each to a reader state)::

    matched     verified  the DOI resolves and title, author and year match
    manual      exception no DOI; an author declared it real by hand (reason shown)
    no_doi      suspect   the entry has no DOI, so nothing can be looked up
    unchecked   suspect   no offline resolver could answer for this DOI
    incomplete  suspect   the DOI resolves but the title cannot be compared
    unresolved  failed    the DOI does not resolve to any record
    mismatch    failed    the record's title, author or year differs
    missing     failed    the key is cited but the bibliography has no entry
    changed     failed    the entry changed after it was checked

A real reference may have no DOI (a conference paper missing from Crossref,
a book, a report). The author can then vouch for it in the bib entry::

    manually_verified = {Checked against the proceedings page https://...}

The reason is required and shown wherever the citation's state is shown; the
check never invents metadata for it and never calls it resolved (outcome
``manual``, not ``matched``). Such a citation is a declared EXCEPTION (the
same reader state as a hand-declared analysis step), never "verified": only a
lookup verifies, and a hand-written note is visibly the author's word. The field is part of the entry hash, so editing
it, or anything else in the entry, re-opens the check. A DOI, when present,
is always looked up instead: the manual flag never overrides a lookup.

Everything here is pure (no store); :mod:`._claims` stores the results.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import unicodedata
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ._resolve import Resolver, ResolverUnavailable, normalize_doi

#: Check outcome -> the reader state (display bucket) it is shown in.
OUTCOME_GROUP: dict[str, str] = {
    "matched": "verified",
    "manual": "exception",
    "no_doi": "suspect",
    "unchecked": "suspect",
    "incomplete": "suspect",
    "unresolved": "failed",
    "mismatch": "failed",
    "missing": "failed",
    "changed": "failed",
}

#: Outcomes for which the DOI was actually looked up and compared.
CHECKED_OUTCOMES = frozenset({"matched", "mismatch", "unresolved", "incomplete"})

#: Bib field in which an author vouches for a reference with no DOI; its
#: value is the (required) reason.
MANUAL_FIELD = "manually_verified"

#: Fields compared against the resolved record, in display order.
COMPARED_FIELDS = ("title", "authors", "year")

#: Schema of the resolution record stored with each citation claim.
CHECK_SCHEMA = "scitex-clew.citation-check/1"


# -- BibTeX -------------------------------------------------------------------

_ENTRY_START = re.compile(r"@\s*([A-Za-z]+)\s*([{(])")
_SKIPPED_TYPES = {"comment", "string", "preamble"}


def _read_value(text: str, i: int) -> tuple[str, int]:
    """One field value starting at ``text[i]`` (braced, quoted or bare)."""
    n = len(text)
    while i < n and text[i].isspace():
        i += 1
    if i >= n:
        return "", i
    if text[i] == "{":
        depth, j = 0, i
        while j < n:
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
                if depth == 0:
                    return text[i + 1 : j], j + 1
            j += 1
        return text[i + 1 :], n
    if text[i] == '"':
        depth, j = 0, i + 1
        while j < n:
            ch = text[j]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            elif ch == '"' and depth == 0:
                return text[i + 1 : j], j + 1
            j += 1
        return text[i + 1 :], n
    j = i
    while j < n and text[j] not in ",}\n)":
        j += 1
    return text[i:j].strip(), j


def iter_bib_entries(text: str) -> Iterator[tuple[str, str, dict[str, str]]]:
    """``(key, entry_type, fields)`` for every entry in BibTeX ``text``.

    Field names are lowercased; values keep their LaTeX (``#`` concatenation
    and ``@string`` macros are not expanded). Stdlib only, tolerant of the
    usual formatting; a malformed entry is skipped, never fatal.
    """
    pos = 0
    while True:
        match = _ENTRY_START.search(text, pos)
        if not match:
            return
        entry_type = match.group(1).lower()
        close = "}" if match.group(2) == "{" else ")"
        i = match.end()
        if entry_type in _SKIPPED_TYPES:
            pos = i
            continue
        comma = text.find(",", i)
        end_brace = text.find(close, i)
        if comma < 0 or (0 <= end_brace < comma):
            pos = i
            continue
        key = text[i:comma].strip()
        i = comma + 1
        fields: dict[str, str] = {}
        n = len(text)
        while i < n:
            while i < n and (text[i].isspace() or text[i] == ","):
                i += 1
            if i >= n or text[i] == close:
                i += 1
                break
            eq = text.find("=", i)
            if eq < 0:
                break
            name = text[i:eq].strip().lower()
            value, i = _read_value(text, eq + 1)
            # ``a # b`` concatenation: keep the parts joined, unexpanded.
            while True:
                k = i
                while k < n and text[k].isspace():
                    k += 1
                if k < n and text[k] == "#":
                    more, i = _read_value(text, k + 1)
                    value += more
                else:
                    break
            if name and re.fullmatch(r"[a-z0-9_\-:.]+", name):
                fields[name] = " ".join(value.split())
        pos = i
        if key:
            yield key, entry_type, fields


@dataclass(frozen=True)
class BibEntry:
    """One bibliography entry and where it was found."""

    key: str
    entry_type: str
    fields: dict[str, str]
    bib_file: str
    sha256: str


def entry_sha256(entry_type: str, fields: dict[str, str]) -> str:
    """SHA-256 over the entry's type and fields (whitespace-normalised, sorted).

    Reformatting the file (indentation, field order, line breaks) keeps the
    hash; changing any field's text changes it.
    """
    canonical = {
        "type": entry_type.lower(),
        "fields": {k.lower(): " ".join(str(v).split()) for k, v in fields.items()},
    }
    payload = json.dumps(canonical, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_bib_entries(bib_files) -> dict[str, BibEntry]:
    """Every entry of ``bib_files``, keyed by cite key (the first file wins)."""
    entries: dict[str, BibEntry] = {}
    for bib_file in bib_files:
        path = Path(bib_file)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for key, entry_type, fields in iter_bib_entries(text):
            entries.setdefault(
                key,
                BibEntry(
                    key=key,
                    entry_type=entry_type,
                    fields=fields,
                    bib_file=str(path.resolve()),
                    sha256=entry_sha256(entry_type, fields),
                ),
            )
    return entries


# -- LaTeX text -> plain text ---------------------------------------------------

_ACCENT_CMD = re.compile(r"\\([`'^\"~=.uvHtcdbkr])\s*\{?\s*([A-Za-z])\s*\}?")
#: LaTeX accent command -> Unicode combining mark (``M\\"{u}ller`` -> ``Müller``).
_COMBINING = {
    "`": "\u0300", "'": "\u0301", "^": "\u0302", "~": "\u0303", "=": "\u0304",
    "u": "\u0306", ".": "\u0307", '"': "\u0308", "r": "\u030a", "H": "\u030b",
    "v": "\u030c", "d": "\u0323", "c": "\u0327", "k": "\u0328", "b": "\u0331",
    "t": "\u0361",
}
_NAMED = {
    r"\&": "&",
    r"\%": "%",
    r"\$": "$",
    r"\_": "_",
    r"\#": "#",
    r"\ss": "ss",
    r"\o": "o",
    r"\O": "O",
    r"\ae": "ae",
    r"\AE": "AE",
    r"\aa": "a",
    r"\AA": "A",
    r"\l": "l",
    r"\L": "L",
    r"\i": "i",
}


def plain_text(value: str | None) -> str:
    """LaTeX field text as plain Unicode text (accents kept, braces and commands removed)."""
    text = str(value or "")
    for cmd, repl in _NAMED.items():
        text = text.replace(cmd + "{}", repl).replace(cmd, repl)
    text = _ACCENT_CMD.sub(lambda m: m.group(2) + _COMBINING[m.group(1)], text)
    text = re.sub(r"\\[A-Za-z]+\*?\s*", " ", text)  # remaining commands
    text = text.replace("~", " ").replace("--", "–")
    text = text.replace("{", "").replace("}", "").replace("\\", "")
    return unicodedata.normalize("NFC", " ".join(text.split()))


def _fold(text: str) -> str:
    """Accent-free, lowercase, alphanumeric-only form for comparison."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^0-9a-z]+", " ", stripped.lower()).strip()


def split_bib_authors(value: str | None) -> list[str]:
    """BibTeX ``author`` -> list of names (``and``-separated, ``others`` dropped)."""
    text = plain_text(value)
    if not text:
        return []
    names = [part.strip() for part in re.split(r"\s+and\s+", text) if part.strip()]
    return [name for name in names if name.lower() != "others"]


def family_name(name: str) -> str:
    """``"Smith, J."`` / ``"J. Smith"`` / ``"van der Berg, A."`` -> folded family name."""
    text = name.strip()
    if "," in text:
        family = text.split(",", 1)[0]
    else:
        parts = text.split()
        family = parts[-1] if parts else ""
    return _fold(family)


def format_reference(fields: dict[str, str]) -> str:
    """A short plain-text reference: ``Authors (Year). Title. Venue.``"""
    authors = split_bib_authors(fields.get("author"))
    if len(authors) > 3:
        who = f"{authors[0]} et al."
    else:
        who = ", ".join(authors)
    year = plain_text(fields.get("year"))
    title = plain_text(fields.get("title")).rstrip(".")
    venue = plain_text(
        fields.get("journal") or fields.get("booktitle") or fields.get("publisher")
    ).rstrip(".")
    parts = []
    if who or year:
        parts.append(f"{who} ({year})" if year else who)
    if title:
        parts.append(title)
    if venue:
        parts.append(venue)
    text = ". ".join(p for p in parts if p)
    return f"{text}." if text else ""


# -- comparison -------------------------------------------------------------------


def _title_match(entry_title: str, source_title: str) -> bool:
    a, b = _fold(entry_title), _fold(source_title)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    # A subtitle left out on one side ("Title" vs "Title: subtitle").
    if long_.startswith(short) and len(short) >= 0.6 * len(long_):
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.9


def _year_of(value: Any) -> int | None:
    match = re.search(r"\d{4}", str(value or ""))
    return int(match.group(0)) if match else None


def compare_fields(fields: dict[str, str], record: dict[str, Any]) -> dict[str, dict]:
    """Field-by-field comparison of a bib entry with a resolved record.

    Returns ``{field: {"entry", "source", "match", "note"}}`` for
    :data:`COMPARED_FIELDS`. ``match`` is True/False, or None when either side
    lacks the field (not compared). Authors compare the first author's family
    name; years may differ by one (online-first vs issue year).
    """
    out: dict[str, dict] = {}

    entry_title = plain_text(fields.get("title"))
    source_title = plain_text(record.get("title"))
    out["title"] = {
        "entry": entry_title or None,
        "source": source_title or None,
        "match": _title_match(entry_title, source_title)
        if entry_title and source_title
        else None,
    }

    entry_authors = split_bib_authors(fields.get("author"))
    source_authors = [str(a) for a in (record.get("authors") or []) if str(a).strip()]
    author_match: bool | None = None
    if entry_authors and source_authors:
        author_match = family_name(entry_authors[0]) == family_name(source_authors[0])
    out["authors"] = {
        "entry": entry_authors[0] if entry_authors else None,
        "source": source_authors[0] if source_authors else None,
        "match": author_match,
        "note": "first author's family name",
    }

    entry_year, source_year = _year_of(fields.get("year")), _year_of(record.get("year"))
    year_match: bool | None = None
    note = None
    if entry_year is not None and source_year is not None:
        year_match = abs(entry_year - source_year) <= 1
        if year_match and entry_year != source_year:
            note = "within one year (online and print years can differ)"
    out["year"] = {
        "entry": entry_year,
        "source": source_year,
        "match": year_match,
        **({"note": note} if note else {}),
    }
    return out


# -- the check ----------------------------------------------------------------------


@dataclass
class CitationCheck:
    """The resolution record of one citation claim."""

    cite_key: str
    outcome: str
    reason: str
    doi: str | None = None
    bib_file: str | None = None
    bib_entry_sha256: str | None = None
    entry_type: str | None = None
    reference: str | None = None
    resolver: str | None = None
    fields: dict[str, dict] = field(default_factory=dict)
    source: dict[str, Any] | None = None
    checked_at: str = ""

    @property
    def group(self) -> str:
        """Reader state: verified / suspect / failed."""
        return OUTCOME_GROUP[self.outcome]

    @property
    def checked(self) -> bool:
        """True when the DOI was actually looked up and compared."""
        return self.outcome in CHECKED_OUTCOMES

    def to_dict(self) -> dict[str, Any]:
        out = {"schema": CHECK_SCHEMA, **asdict(self)}
        out["group"] = self.group
        return out


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def check_entry(
    cite_key: str,
    entry: BibEntry | None,
    resolver: Resolver | None,
) -> CitationCheck:
    """Check one cited key: entry present, DOI resolves, record matches."""
    from .._claim._legend import CITATION_OUTCOME_REASONS as reasons

    if entry is None:
        return CitationCheck(cite_key, "missing", reasons["missing"], checked_at=_now())
    base = dict(
        cite_key=cite_key,
        bib_file=entry.bib_file,
        bib_entry_sha256=entry.sha256,
        entry_type=entry.entry_type,
        reference=format_reference(entry.fields) or None,
        checked_at=_now(),
    )
    doi = normalize_doi(entry.fields.get("doi")) or None
    if not doi:
        if MANUAL_FIELD in entry.fields:
            why = plain_text(entry.fields.get(MANUAL_FIELD))
            if why:
                return CitationCheck(
                    outcome="manual", reason=f"{reasons['manual']}: {why}", **base
                )
            return CitationCheck(
                outcome="no_doi", reason=reasons["manual_no_reason"], **base
            )
        return CitationCheck(outcome="no_doi", reason=reasons["no_doi"], **base)
    base["doi"] = doi
    if resolver is None:
        return CitationCheck(outcome="unchecked", reason=reasons["unchecked"], **base)
    try:
        record = resolver.lookup(doi)
    except ResolverUnavailable as exc:
        return CitationCheck(
            outcome="unchecked",
            reason=f"{reasons['unchecked']} ({exc})",
            resolver=getattr(resolver, "name", None),
            **base,
        )
    base["resolver"] = (record or {}).get("resolver") or getattr(resolver, "name", None)
    if record is None:
        return CitationCheck(outcome="unresolved", reason=reasons["unresolved"], **base)
    compared = compare_fields(entry.fields, record)
    source = {k: record.get(k) for k in ("doi", "title", "authors", "year", "journal")}
    if compared["title"]["match"] is None:
        outcome = "incomplete"
    elif any(v["match"] is False for v in compared.values()):
        outcome = "mismatch"
    else:
        outcome = "matched"
    reason = reasons[outcome]
    if outcome == "mismatch":
        bad = [name for name, v in compared.items() if v["match"] is False]
        reason = f"{reason} ({', '.join(bad)})"
    return CitationCheck(
        outcome=outcome, reason=reason, fields=compared, source=source, **base
    )


def check_citations(
    cite_keys,
    bib_files,
    resolver: Resolver | None = None,
) -> list[CitationCheck]:
    """Check every key in ``cite_keys`` against ``bib_files`` (order kept, deduped)."""
    entries = load_bib_entries(bib_files)
    seen, out = set(), []
    for key in cite_keys:
        if key in seen:
            continue
        seen.add(key)
        out.append(check_entry(key, entries.get(key), resolver))
    return out


def entry_state(check: dict[str, Any]) -> tuple[str, str | None]:
    """Re-read a stored check's bib entry: ``(outcome, reason_override)``.

    An entry that is gone becomes ``missing``, one whose fields changed
    becomes ``changed``; otherwise the stored outcome stands.
    """
    from .._claim._legend import CITATION_OUTCOME_REASONS as reasons

    outcome = check.get("outcome") or "unchecked"
    bib_file, sha = check.get("bib_file"), check.get("bib_entry_sha256")
    if not bib_file or not sha:
        return outcome, None
    entry = load_bib_entries([bib_file]).get(check.get("cite_key") or "")
    if entry is None:
        return "missing", reasons["missing_since"]
    if entry.sha256 != sha:
        return "changed", reasons["changed"]
    return outcome, None


__all__ = [
    "CHECKED_OUTCOMES",
    "CHECK_SCHEMA",
    "COMPARED_FIELDS",
    "MANUAL_FIELD",
    "OUTCOME_GROUP",
    "BibEntry",
    "CitationCheck",
    "check_citations",
    "check_entry",
    "compare_fields",
    "entry_sha256",
    "entry_state",
    "format_reference",
    "iter_bib_entries",
    "load_bib_entries",
    "plain_text",
]

# EOF
