#!/usr/bin/env python3
"""The identifier a bib entry is looked up by: its DOI, else its arXiv DOI.

A reference with an identifier is always looked up. arXiv registers a DOI
(``10.48550/arXiv.<id>``, DataCite) for every paper, so an entry that names
an arXiv identifier but carries no ``doi`` field -- the shape arXiv's own
"export citation" writes (``eprint`` + ``archivePrefix = {arXiv}``) -- is as
lookupable as one with a DOI. Only an entry with neither has nothing to look
up (outcome ``no_doi``).
"""

from __future__ import annotations

import re

from ._resolve import normalize_doi

#: An arXiv identifier: new style ``2408.06292`` (``YYMM.NNNN[N]``) or old
#: style ``hep-th/9901001`` / ``math.GT/0309136``, with an optional version.
_ARXIV_ID = r"(?:\d{4}\.\d{4,5}|[a-z][a-z\-]*(?:\.[a-z]{2})?/\d{7})(?:v\d+)?"
#: An ``eprint`` value: the bare identifier, optionally ``arXiv:``-prefixed.
_EPRINT_RE = re.compile(rf"(?:arxiv:\s*)?({_ARXIV_ID})", re.IGNORECASE)
#: An identifier in running text: ``arXiv:2408.06292`` (a ``journal =
#: {arXiv preprint arXiv:...}`` field) or an arxiv.org abs/pdf link.
_ARXIV_IN_TEXT = re.compile(
    rf"arxiv(?:\.org/(?:abs|pdf)/|:\s*)({_ARXIV_ID})(?![\w/])", re.IGNORECASE
)
#: Fields that may carry an arXiv identifier in running text, in reading order.
_TEXT_FIELDS = ("url", "journal", "howpublished", "note")


def arxiv_doi(fields: dict[str, str]) -> str | None:
    """The arXiv DOI (``10.48550/arxiv.<id>``, lowercase) an entry names, or None.

    Read from ``eprint`` (skipped when ``archivePrefix`` / ``eprinttype``
    names another archive), else from an arxiv.org link or ``arXiv:<id>``
    text in ``url`` / ``journal`` / ``howpublished`` / ``note``. The version
    suffix is dropped: the DOI names the paper, not one version of it.
    """
    archive = (fields.get("archiveprefix") or fields.get("eprinttype") or "").strip()
    eprint = (fields.get("eprint") or "").strip()
    found = None
    if eprint and archive.lower() in ("", "arxiv"):
        match = _EPRINT_RE.fullmatch(eprint)
        found = match.group(1) if match else None
    if found is None:
        for name in _TEXT_FIELDS:
            match = _ARXIV_IN_TEXT.search(fields.get(name) or "")
            if match:
                found = match.group(1)
                break
    if found is None:
        return None
    return normalize_doi("10.48550/arXiv." + re.sub(r"v\d+$", "", found))


def entry_doi(fields: dict[str, str]) -> str | None:
    """The DOI to look an entry up by: its ``doi`` field, else its arXiv DOI."""
    return normalize_doi(fields.get("doi")) or arxiv_doi(fields)


__all__ = ["arxiv_doi", "entry_doi"]

# EOF
