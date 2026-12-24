#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Citation node model + storage primitives (schema, row I/O, lookup).

Backed by ``scitex_dev.store.Store`` on the target :func:`host_store`
resolves — THE store this host uses (ADR-0006). This module constructs no
DSN and no path of its own; the one switch is ``SCITEX_STORE_DSN``, read by
``host_store()``.

An earlier revision used a local file-backed target, on the argument that
clew's citation ledger is portable per-project product state rather than
fleet coordination state. That is overruled.

WHAT THE PER-PROJECT FILE USED TO DO, AND WHAT DOES IT NOW. ``cite_key`` is
a BibTeX key chosen by the author, and the old per-project file was what
kept two manuscripts' ``smith2020`` apart. One host database would have
made them the SAME row, with ``MergeRule.LAST_WRITER_WINS`` picking a
winner silently — one manuscript's bibliography overwriting another's.

So the identity is ``(project, cite_key)``, not ``cite_key``. The scope is
resolved in one place — :mod:`scitex_clew._db._scope` — and applied by
:class:`~scitex_clew._db._scope.ProjectScopedStore` to reads and writes
alike.
"""

from __future__ import annotations

import socket
from dataclasses import dataclass
from typing import Dict, NamedTuple, Optional

from scitex_dev.store import (
    FieldKind,
    FieldPolicy,
    FieldRole,
    MergeRule,
    Schema,
    Store,
    WriterPolicy,
)

from .._db._explicit import store_target
from .._db._scope import ProjectScopedStore

# Public per-key status vocabulary (matches the writer/compiler contract).
CITATION_STATUSES = ("verified", "stub", "unverified", "unknown")

# Local stub heuristic markers — kept byte-identical to scitex-writer's
# pre-flight fallback so clew and the compiler never disagree on what a stub is.
STUB_NOTE_MARKER = "Auto-generated stub"
STUB_JOURNAL_MARKER = "Pending scitex-scholar metadata lookup"

# Bib fields that carry judgeable metadata. A key with none of these (a bare
# ``\cite`` with no bib entry) is "unknown", not merely "unverified".
METADATA_FIELDS = ("doi", "journal", "title", "author", "year", "note")


def resolve_link(url: Optional[str], doi: Optional[str]) -> Optional[str]:
    """Resolve a citation's source URL for rendering an href.

    Precedence: an explicit scholar-supplied ``url`` (needed for no-DOI cases
    like SemanticScholar CorpusId-only records) wins; otherwise the universal
    DOI resolver ``https://doi.org/<doi>`` (which correctly handles arXiv
    ``10.48550/arXiv.*`` and DataCite DOIs); otherwise None. Kept here so every
    renderer (LaTeX / HTML / notebook) consumes the same link, never
    reconstructs URLs.
    """
    if url and str(url).strip():
        return str(url).strip()
    if doi and str(doi).strip():
        return f"https://doi.org/{str(doi).strip()}"
    return None


@dataclass
class Citation:
    """A manuscript ``\\cite`` key linked to a scholar-resolved source."""

    cite_key: str
    manuscript_file: Optional[str]
    line_number: Optional[int]
    doi: Optional[str]
    source_id: Optional[str]
    resolved: bool
    is_stub: bool
    status: str
    metadata_hash: Optional[str]
    url: Optional[str] = None
    registered_at: Optional[str] = None
    verified_at: Optional[str] = None
    #: Clew's own check (``_check.CitationCheck.to_dict()``): the bib entry's
    #: file + hash and the DOI resolution record. None for a scholar push.
    check: Optional[Dict] = None

    @property
    def location(self) -> str:
        """Human-readable location string."""
        if self.manuscript_file and self.line_number:
            return f"{self.manuscript_file}:L{self.line_number}"
        return self.manuscript_file or self.cite_key

    @property
    def link(self) -> Optional[str]:
        """Resolved source URL for rendering an href (None if unavailable)."""
        return resolve_link(self.url, self.doi)

    def to_dict(self) -> Dict:
        return {
            "cite_key": self.cite_key,
            "manuscript_file": self.manuscript_file,
            "line_number": self.line_number,
            "doi": self.doi,
            "source_id": self.source_id,
            "resolved": self.resolved,
            "is_stub": self.is_stub,
            "status": self.status,
            "metadata_hash": self.metadata_hash,
            "url": self.url,
            "link": self.link,
            "registered_at": self.registered_at,
            "verified_at": self.verified_at,
            "check": self.check,
        }


class Verdict(NamedTuple):
    """Internal per-key classification — single source of truth.

    ``status`` is the public 4-value vocabulary; ``code`` is the aggregate
    exit code the reducer uses (they differ only for drift, where the status
    is ``unverified`` but the code is the more specific ``HASH_MISMATCH``).
    """

    status: str
    code: int
    doi: Optional[str]
    source_id: Optional[str]
    link: Optional[str]
    reason: str
    #: Clew's check outcome (``matched``, ``manual``, ...) when Clew checked
    #: the entry itself; None otherwise.
    outcome: Optional[str] = None


# -- store schema -------------------------------------------------------
#
# Columns kept 1:1 with the original hand-rolled ``citations`` table, minus
# the autoincrement ``id`` (the store has its own row identity keyed by
# ``cite_key``). Rows are never deleted: a citation no longer cited is hidden
# (``hidden``, the HIDE_FLAG) by :func:`scitex_clew.register_citations`.
# ``check_json`` holds Clew's own check of the entry (bib file + entry hash +
# DOI resolution record, ``_check.CHECK_SCHEMA``); scholar pushes leave it empty.
CITATIONS_SCHEMA = Schema.build(
    "citations",
    {
        "project": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.IDENTITY,
            required=True,
            merge=MergeRule.IMMUTABLE,
            indexed=False,
        ),
        "cite_key": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.IDENTITY,
            required=True,
            merge=MergeRule.IMMUTABLE,
            indexed=False,
        ),
        "manuscript_file": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=True,
        ),
        "line_number": FieldPolicy(
            kind=FieldKind.INTEGER,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "doi": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "source_id": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "resolved": FieldPolicy(
            kind=FieldKind.BOOL,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "is_stub": FieldPolicy(
            kind=FieldKind.BOOL,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "status": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=True,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "metadata_json": FieldPolicy(
            kind=FieldKind.JSON,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "metadata_hash": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "url": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "registered_at": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "verified_at": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "check_json": FieldPolicy(
            kind=FieldKind.JSON,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "hidden": FieldPolicy(
            kind=FieldKind.BOOL,
            role=FieldRole.HIDE_FLAG,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
    },
)


def citations_store(project: Optional[str] = None) -> Store:
    """Open (creating if absent) the citations ``Store`` on the host store.

    Table creation (and any additive-column migration) happens inside the
    ``Store`` constructor itself, so this is also what
    :func:`migrate_add_citations_table` calls. ``writer_policy`` is
    ``MULTI_WRITER``: clew's stores are written by many concurrent
    processes with no single durable "owner" per citation.

    The caller is responsible for closing the returned store — use it as a
    context manager (``with citations_store() as store: ...``).
    ``project`` pins the scope instead of resolving it.
    """
    from .._db._stores import explain_unprovisioned

    target = store_target("citations")
    with explain_unprovisioned("citations", target):
        raw = Store(
            target,
            CITATIONS_SCHEMA,
            node=socket.gethostname(),
            writer_policy=WriterPolicy.MULTI_WRITER,
        )
    store = ProjectScopedStore(raw, project=project)
    if project is None:
        # Re-key a moved project's records first (``_db/_rebase_store.py``).
        from .._db._rebase_store import adopt_moved_root

        adopt_moved_root(store.project)
    return store


def migrate_add_citations_table() -> None:
    """Create the citations store schema if not present. Safe to call repeatedly."""
    citations_store().close()


def ensure_citations_table(db=None) -> None:
    """Ensure the citations store's tables exist.

    ``db`` is accepted and ignored: there is one store per host and it does
    not depend on which ``VerificationDB`` the caller happens to hold.
    """
    migrate_add_citations_table()


def row_to_citation(row) -> Citation:
    values = row.values
    return Citation(
        cite_key=values["cite_key"],
        manuscript_file=values.get("manuscript_file"),
        line_number=values.get("line_number"),
        doi=values.get("doi"),
        source_id=values.get("source_id"),
        resolved=bool(values.get("resolved")),
        is_stub=bool(values.get("is_stub")),
        status=values["status"],
        metadata_hash=values.get("metadata_hash"),
        url=values.get("url"),
        registered_at=values.get("registered_at"),
        verified_at=values.get("verified_at"),
        check=values.get("check_json") or None,
    )


def lookup_citation(db, cite_key: str) -> Optional[Citation]:
    with citations_store() as store:
        row = store.get({"cite_key": cite_key})
        return row_to_citation(row) if row else None


# EOF
