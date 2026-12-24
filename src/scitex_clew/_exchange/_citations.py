#!/usr/bin/env python3
"""A bundle's cited references: exported with it, re-checked at rerun.

Export (:func:`bundle_citations`) copies the project's citation claims from
the citation store into the bundle (evidence-bundle 1.1.0 ``citations``):
the key, the DOI, the check outcome and its reader group, when it was
checked, which resolver answered, and the record it resolved to.

Rerun (:func:`recheck_citations`) asks a resolver again for every cited DOI
-- "is the cited work STILL in the database?", not only "was it found
once?". States:

=============  ================================================================
present        the DOI still resolves, to the same DOI, and the record's title,
               first author and year still match the exported record
present_online the same, but the record came from an online registry or
               index (Crossref, PubMed, DataCite) because no offline corpus
               holds the DOI (typically a recent one); the report names the
               source and never says the offline corpus had it
absent         the resolver answered, but the DOI no longer resolves, resolves
               to another DOI, or its record changed since the export
unavailable    the resolver could not answer (none configured, not installed,
               unreachable, or it failed), or only an offline corpus answered
               and it lacks the DOI; never counted as absent
exception      declared by hand (no DOI): kept as declared, with its reason,
               and not looked up
no_doi         no DOI and no declared exception: nothing to look up
=============  ================================================================

The re-check is its own result: it never changes whether the bundle's runs
were executable. Plain ``clew verify`` never looks anything up.
"""

from __future__ import annotations

import datetime as _dt
from pathlib import Path
from typing import Any

__all__ = ["RECHECK_STATES", "bundle_citations", "citation_line", "recheck_citations"]

#: Re-check states, in summary order.
RECHECK_STATES = (
    "present",
    "present_online",
    "absent",
    "unavailable",
    "exception",
    "no_doi",
)

#: Exported record fields kept for the "record changed" comparison.
_SOURCE_FIELDS = ("doi", "title", "authors", "year", "journal")


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def bundle_citations(root: Path) -> list[dict]:
    """The project's citation claims as bundle entries, sorted by key.

    ``[]`` when the project has none (the citation store is optional).
    """
    from .._citation import citation_entries
    from .._citation._resolve import normalize_doi

    out = []
    for entry in citation_entries(root):
        check = entry.get("check") or {}
        source = check.get("source")
        out.append({
            "cite_key": entry["cite_key"],
            "doi": normalize_doi(entry.get("doi")) or None,
            "outcome": entry.get("outcome"),
            "group": entry.get("status"),
            "reason": entry.get("reason") or None,
            "checked_at": check.get("checked_at"),
            "resolver": check.get("resolver"),
            "source": {k: source.get(k) for k in _SOURCE_FIELDS}
            if isinstance(source, dict) else None,
        })  # fmt: skip
    return sorted(out, key=lambda c: c["cite_key"])


def _as_bib_fields(source: dict) -> dict[str, str]:
    """An exported record in bib-field form, for :func:`compare_fields`."""
    fields = {}
    if source.get("title"):
        fields["title"] = str(source["title"])
    authors = [str(a) for a in source.get("authors") or [] if str(a).strip()]
    if authors:
        fields["author"] = " and ".join(authors)
    if source.get("year") not in (None, ""):
        fields["year"] = str(source["year"])
    return fields


def _changed_fields(exported: dict | None, record: dict) -> list[str]:
    """Fields whose value differs between the exported and the current record."""
    from .._citation._check import compare_fields

    if not exported:
        return []
    compared = compare_fields(_as_bib_fields(exported), record)
    return [name for name, v in compared.items() if v["match"] is False]


def _lookup(resolver, doi: str) -> tuple[str, str | None, dict | None]:
    """``(state, reason, record)`` of one DOI lookup (absent/unavailable/None)."""
    from .._citation._resolve import ResolverUnavailable

    if resolver is None:
        return "unavailable", "no DOI resolver is configured", None
    try:
        record = resolver.lookup(doi)
    except ResolverUnavailable as exc:
        return "unavailable", f"the resolver could not answer ({exc})", None
    except Exception as exc:  # noqa: BLE001 - a failing resolver is not an absence
        return "unavailable", f"the resolver failed ({type(exc).__name__}: {exc})", None
    if record is None:
        return "absent", "the DOI no longer resolves", None
    return "", None, record


def _recheck_one(citation: dict, resolver) -> dict:
    from .._citation._resolve import normalize_doi

    doi = normalize_doi(citation.get("doi")) or None
    out = {"cite_key": citation.get("cite_key"), "doi": doi,
           "exported_outcome": citation.get("outcome"), "state": "",
           "reason": None, "resolver": None, "resolver_kind": None,
           "checked_at": None}  # fmt: skip
    if citation.get("outcome") == "manual" or citation.get("group") == "exception":
        return {**out, "state": "exception", "reason": citation.get("reason")}
    if not doi:
        return {**out, "state": "no_doi", "reason": "the reference has no DOI"}
    out["checked_at"] = _now()
    out["resolver"] = getattr(resolver, "name", None)
    state, reason, record = _lookup(resolver, doi)
    if record is None:
        return {**out, "state": state, "reason": reason}
    from .._citation._resolve import KIND_ONLINE

    out["resolver"] = record.get("resolver") or out["resolver"]
    out["resolver_kind"] = record.get("resolver_kind") or getattr(
        resolver, "kind", None
    )
    answered = normalize_doi(record.get("doi"))
    if answered and answered != doi:
        return {**out, "state": "absent",
                "reason": f"the DOI now resolves to {answered}"}  # fmt: skip
    changed = _changed_fields(citation.get("source"), record)
    if changed:
        return {**out, "state": "absent",
                "reason": f"the record changed since export ({', '.join(changed)})"}  # fmt: skip
    if out["resolver_kind"] == KIND_ONLINE:
        return {**out, "state": "present_online",
                "reason": f"verified online by {out['resolver']}; "
                          "no offline corpus holds this DOI"}  # fmt: skip
    return {**out, "state": "present", "reason": None}


def _needs_lookup(citation: dict) -> bool:
    from .._citation._resolve import normalize_doi

    declared = (
        citation.get("outcome") == "manual" or citation.get("group") == "exception"
    )
    return bool(normalize_doi(citation.get("doi"))) and not declared


def recheck_citations(citations: list[Any], resolver: Any = None) -> dict:
    """Re-check a bundle's ``citations`` (see module doc).

    ``resolver``: a resolver object (``name`` + ``lookup(doi)``), a setting
    string as ``SCITEX_CLEW_CITATION_RESOLVER`` takes, or None for the
    setting clew is configured with. It is only built when a DOI needs a
    lookup. Returns ``{"citations", "summary", "resolver"}``; ``resolver``
    names the sources asked (``[]`` when none was needed or configured).
    """
    from .._citation._resolve import (
        ResolverUnavailable,
        default_resolver,
        describe_resolver,
    )

    entries = [c for c in citations or [] if isinstance(c, dict)]
    chosen, setup_error = None, None
    if any(_needs_lookup(c) for c in entries):
        if resolver is None or isinstance(resolver, str):
            try:
                chosen = default_resolver(resolver)
            except ResolverUnavailable as exc:
                setup_error = str(exc)
        else:
            chosen = resolver
    results = []
    for citation in entries:
        result = _recheck_one(citation, chosen)
        if setup_error and result["state"] == "unavailable":
            result["reason"] = f"the resolver could not be set up ({setup_error})"
        results.append(result)
    summary = {
        state: sum(r["state"] == state for r in results) for state in RECHECK_STATES
    }
    return {"citations": results, "summary": summary,
            "resolver": describe_resolver(chosen)}  # fmt: skip


def citation_line(report: dict) -> str:
    """The rerun report's citation re-check as one line of text."""
    summary = report.get("citation_summary")
    if summary is None:
        return "citations: not re-checked (--no-recheck-citations)"
    if not report.get("citations"):
        return "citations: none in the bundle"
    labels = {"no_doi": "no DOI", "present_online": "present (online)"}
    shown = [s for s in RECHECK_STATES
             if s != "present_online" or summary.get(s)]  # fmt: skip
    counts = ", ".join(f"{summary.get(s, 0)} {labels.get(s, s)}" for s in shown)
    absent = [c["cite_key"] for c in report["citations"] if c["state"] == "absent"]
    if absent:
        counts += f" [absent: {', '.join(absent)}]"
    sources = [_source_label(src) for src in report.get("citation_resolver") or []]
    asked = f" (resolver: {' + '.join(sources)})" if sources else ""
    return f"citations: {counts}{asked}"


def _source_label(source: dict) -> str:
    """``name version`` (a content hash shortened to 12 hex), else ``name date``."""
    edition = source.get("version") or source.get("date")
    if edition and str(edition).startswith("sha256:"):
        edition = str(edition)[: len("sha256:") + 12]
    return " ".join(str(x) for x in (source["name"], edition) if x)


# EOF
