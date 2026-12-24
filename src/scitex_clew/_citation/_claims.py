#!/usr/bin/env python3
r"""Citation claims: register each cited entry, and export it for readers.

A citation is its own kind of claim (``claim_type: "citation"``). Its
identity is the bib key (plus the DOI when the entry has one); its source is
the cited work; its evidence is the bib entry (file + SHA-256) and the
resolution record of :mod:`._check`. It is never counted among the data
claims: every surface shows "N claims" and, separately, "K citations".

:func:`register_citations` is what a manuscript compiler calls (scitex-writer
does, for every ``\cite``'d key). :func:`citation_entries` and
:func:`citation_counts` are what the exporters read (``claims.json``'s
``citations`` list, the manuscript render feed, ``clew_rendered.tex``).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from scitex_dev.store import ANY_REVISION

from ._check import (
    CHECKED_OUTCOMES,
    OUTCOME_GROUP,
    CitationCheck,
    check_citations,
    entry_state,
)
from ._model import Citation, citations_store, resolve_link
from ._resolve import Resolver, default_resolver

#: Marker in ``check_json`` naming who registered the citation claim.
REGISTERED_BY = "scitex_clew.register_citations"

# Stored (scholar-push) status -> reader state, for citations Clew did not check.
_LEGACY_GROUP: dict[str, str] = {
    "verified": "verified",
    "stub": "failed",
    "unverified": "suspect",
}


def _citing_documents(check: dict | None) -> list[str]:
    """The documents :func:`register_citations` recorded as citing the key."""
    if not check or check.get("registered_by") != REGISTERED_BY:
        return []
    # Up to 0.70 only the document compiled last was recorded.
    return list(check.get("documents") or filter(None, [check.get("document")]))


def register_citations(
    cite_keys: Iterable,
    bib_files: Iterable,
    *,
    manuscript_file: str | None = None,
    resolver: Resolver | None = "default",  # type: ignore[assignment]
    withdraw_absent: bool = True,
) -> list[CitationCheck]:
    r"""Check and register a citation claim for every cited key.

    Parameters
    ----------
    cite_keys
        The keys the manuscript cites, in reading order. Each item is a key,
        or a ``{"key", "line_number", "file"}`` mapping giving where it is
        first cited (``file`` defaults to ``manuscript_file``).
    bib_files
        The bibliography files the manuscript reads (the first holding a key wins).
    manuscript_file
        The manuscript (document) the keys are cited from; also what groups
        the citation claims for ``withdraw_absent``.
    resolver
        The DOI resolver (:mod:`._resolve`). Default: :func:`default_resolver`
        (``SCITEX_CLEW_CITATION_RESOLVER``; the installed offline corpora).
        ``None`` checks nothing: every DOI is reported as not checked.
    withdraw_absent
        Take back the citations this function registered earlier for the same
        manuscript whose key it no longer cites. The claim is hidden once no
        document cites the key; a main text and its supplement often share one
        (rows are never deleted).

    Returns
    -------
    list of CitationCheck
        One resolution record per distinct key, in reading order.
    """
    if resolver == "default":
        resolver = default_resolver()
    manuscript = str(Path(manuscript_file).resolve()) if manuscript_file else None
    lines: dict[str, int | None] = {}
    files: dict[str, str | None] = {}
    keys: list[str] = []
    for item in cite_keys:
        if isinstance(item, dict):
            key, line = str(item.get("key") or "").strip(), item.get("line_number")
            where = item.get("file")
        else:
            key, line, where = str(item or "").strip(), None, None
        if key and key not in lines:
            keys.append(key)
            lines[key] = int(line) if line else None
            files[key] = str(Path(where).resolve()) if where else manuscript
    checks = check_citations(keys, list(bib_files), resolver)
    now = datetime.now().isoformat()
    with citations_store() as store:
        for check in checks:
            key = {"cite_key": check.cite_key}
            stored = store.get(key, include_hidden=True)
            citing = {manuscript} if manuscript else set()
            if stored is not None:
                if store.is_hidden(key):
                    store.unhide(key, expected_revision=ANY_REVISION)
                else:
                    citing.update(_citing_documents(stored.values.get("check_json")))
            payload = {
                **check.to_dict(),
                "registered_by": REGISTERED_BY,
                "document": manuscript,
                "documents": sorted(citing),
            }
            store.put(
                {
                    "cite_key": check.cite_key,
                    "manuscript_file": files.get(check.cite_key),
                    "line_number": lines.get(check.cite_key),
                    "doi": check.doi,
                    "source_id": check.resolver,
                    "resolved": check.outcome in ("matched", "mismatch", "incomplete"),
                    "is_stub": False,
                    "status": "verified"
                    if check.outcome == "matched"
                    else "unverified",
                    "metadata_json": None,
                    "metadata_hash": check.bib_entry_sha256,
                    "url": None,
                    "registered_at": now,
                    "verified_at": now if check.outcome == "matched" else None,
                    "check_json": payload,
                },
                expected_revision=ANY_REVISION,
            )
        if withdraw_absent and manuscript:
            current = {c.cite_key for c in checks}
            for row in store.rows(include_hidden=False):
                values = row.values
                check = values.get("check_json") or {}
                citing = _citing_documents(check)
                if manuscript not in citing or values.get("cite_key") in current:
                    continue
                key = {"cite_key": values["cite_key"]}
                # A document that is gone cites nothing any more.
                others = [d for d in citing if d != manuscript and Path(d).is_file()]
                if not others:
                    store.hide(key, expected_revision=ANY_REVISION)
                    continue
                where = {}
                if check.get("document") == manuscript:
                    # Where the other document cites it is told by its next compile.
                    where = {"manuscript_file": others[0], "line_number": None}
                store.put(
                    {
                        **values,
                        **where,
                        "check_json": {
                            **check,
                            "document": others[0] if where else check["document"],
                            "documents": others,
                        },
                    },
                    expected_revision=ANY_REVISION,
                )
    return checks


def citation_state(citation: Citation) -> dict:
    """The current state of one stored citation: ``{group, outcome, reason, checked}``.

    A Clew-checked citation is re-read against its bib file (an entry that is
    gone or changed fails); a scholar-pushed one maps its stored status.
    """
    check = citation.check or {}
    if check.get("schema"):
        outcome, override = entry_state(check)
        return {
            "group": OUTCOME_GROUP.get(outcome, "suspect"),
            "outcome": outcome,
            "reason": override or check.get("reason") or "",
            "checked": outcome in CHECKED_OUTCOMES,
        }
    group = _LEGACY_GROUP.get(citation.status, "failed")
    return {
        "group": group,
        "outcome": f"scholar:{citation.status}",
        "reason": "",
        "checked": citation.status == "verified",
    }


def citation_entry(citation: Citation, root: Path | None = None) -> dict:
    """One citation claim as a reader sees it (the ``claims.json`` entry).

    Keys: ``claim_id`` (the bib key), ``claim_type`` ``"citation"``,
    ``cite_key``, ``doi``, ``link``, ``status`` / ``display_group`` (verified /
    suspect / failed), ``display_color``, ``reference`` (formatted), ``reason``,
    ``outcome``, ``checked``, ``file_path`` / ``line_number`` (where it is
    cited), ``bib_file`` / ``bib_entry_sha256`` and ``check`` (the resolution
    record: ``resolver``, ``checked_at``, ``fields`` compared one by one, and
    the resolved ``source`` metadata).
    """
    from .._claim._model import _DISPLAY_PALETTE

    state = citation_state(citation)
    check = citation.check or {}
    group = state["group"]
    entry = {
        "claim_id": citation.cite_key,
        "claim_type": "citation",
        "cite_key": citation.cite_key,
        "doi": citation.doi,
        "link": resolve_link(citation.url, citation.doi),
        "status": group,
        "display_group": group,
        "display_color": _DISPLAY_PALETTE[group],
        "outcome": state["outcome"],
        "checked": state["checked"],
        "reason": state["reason"],
        "reference": check.get("reference"),
        "file_path": citation.manuscript_file,
        "line_number": citation.line_number,
        "bib_file": check.get("bib_file"),
        "bib_entry_sha256": check.get("bib_entry_sha256"),
        "check": {
            k: check.get(k)
            for k in ("schema", "resolver", "checked_at", "fields", "source")
        }
        if check.get("schema")
        else None,
        "raw_status": citation.status,
    }
    if root is not None:
        from .._claim._portable import portable_fields

        portable_fields(entry, ("file_path", "bib_file"), root)
    return entry


def citation_entries(root: Path | None = None) -> list[dict]:
    """Every current citation claim of the project (:func:`citation_entry`).

    Empty when the citation ledger cannot be read (no citations registered,
    no store): citations are optional and never break a claims export.
    """
    try:
        from ._api import list_citations

        citations = list_citations(limit=100_000)
    except Exception:  # noqa: BLE001 - the citation ledger is optional
        return []
    return [citation_entry(c, root) for c in citations]


def citation_counts(entries: list[dict]) -> dict:
    """``{total, verified, suspect, failed, checked, unverified, text}`` for citation entries.

    ``checked`` counts citations whose DOI was looked up and compared;
    ``text`` is the one-line summary (:func:`._legend.citation_summary_text`).
    """
    from .._claim._legend import citation_summary_text

    buckets = {
        bucket: sum(1 for e in entries if e.get("status") == bucket)
        for bucket in ("verified", "suspect", "failed")
    }
    total = len(entries)
    checked = sum(1 for e in entries if e.get("checked"))
    return {
        "total": total,
        **buckets,
        "checked": checked,
        "unverified": total - buckets["verified"],
        "text": citation_summary_text(total, checked, buckets["failed"]),
    }


__all__ = [
    "REGISTERED_BY",
    "citation_counts",
    "citation_entries",
    "citation_entry",
    "citation_state",
    "register_citations",
]

# EOF
