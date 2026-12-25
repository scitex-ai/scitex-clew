#!/usr/bin/env python3
"""DOI resolvers for the citation check — offline metadata lookups.

A citation's source is the cited work. To say a bib entry names a real work,
Clew looks its DOI up and compares the record with the entry
(:mod:`._check`). The lookup is done by a *resolver*: anything with a
``name`` and a ``lookup(doi)`` method that returns the record's metadata
(``{"title", "authors", "year", ...}``), ``None`` when the DOI does not
resolve, or raises :class:`ResolverUnavailable` when it cannot answer at all
(no database, no server).

Resolvers shipped here:

* :class:`PackageResolver` -- the offline corpora ``crossref-local`` and
  ``openalex-local`` (``get(doi)``), used when installed.
* :class:`CrossrefResolver` -- the Crossref REST API (``api.crossref.org``,
  no key), the registration agency of most journal DOIs. The offline corpora
  are snapshots and lag it: a DOI minted after the snapshot is missing there
  but present here.
* :class:`PubMedResolver` -- NCBI E-utilities (``eutils.ncbi.nlm.nih.gov``),
  a second online source for biomedical DOIs, asked when Crossref cannot
  answer or does not hold the DOI.
* :class:`DataCiteResolver` -- the DataCite registry (``api.datacite.org``),
  for DOIs registered with DataCite rather than Crossref: arXiv preprints
  (``10.48550/arXiv.<id>``), Zenodo, Figshare, Dryad and other data and
  software DOIs.

The online resolvers are asked only for DOIs no offline corpus holds
(offline first), share one polite HTTP layer (:mod:`._online`: a generic
client name, a per-host rate limit, an answer cache) and mark the records
they return as ``resolver_kind = "online"``, so a report never says an
offline corpus held a DOI that only a web service knew.

**Which misses count.** A resolver is *authoritative* when its "no such DOI"
means the DOI does not exist: a registration agency (Crossref, DataCite) or
a frozen snapshot. An offline corpus or an index (PubMed) is not: a miss
there only means "not in this copy". :class:`ChainResolver` therefore
reports "does not resolve" only when an authoritative source answered and
no authoritative source failed; otherwise it raises
:class:`ResolverUnavailable` (not checked), e.g. offline only, or the
network down.
* :class:`SnapshotResolver` -- a JSON file mapping DOI -> metadata. A frozen,
  reviewable record of what each DOI resolved to; also what tests use.
* :class:`ChainResolver` -- tries several in order; the first record wins.

Which one runs is set by ``SCITEX_CLEW_CITATION_RESOLVER``
(:func:`default_resolver`): ``auto`` (default: crossref-local, then
openalex-local, whichever is installed, then crossref, pubmed and datacite
online), ``offline`` (the installed corpora only, no web service), ``off``,
a comma list of ``crossref-local`` / ``openalex-local`` / ``crossref`` /
``pubmed`` / ``datacite``, or the path of a ``.json`` snapshot.

A resolver may also say which edition of its source answered: optional
``version`` and ``date`` attributes (the corpus package's version; a
snapshot's content hash and file date). :func:`describe_resolver` reports
them, so a re-check can name the source it asked.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import importlib
import importlib.metadata
import json
import os
import urllib.parse
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Protocol

from ._online import OnlineUnavailable, get_json

#: Environment switch naming the resolver (see :func:`default_resolver`).
RESOLVER_ENV = "SCITEX_CLEW_CITATION_RESOLVER"

#: Offline corpus packages, in the order ``auto`` tries them.
PACKAGE_RESOLVERS = ("crossref-local", "openalex-local")
#: Offline corpora that copy a registration agency (a hit = the DOI was registered).
REGISTRY_COPIES = frozenset({"crossref-local"})

#: The DataCite registry resolver's name in a resolver setting.
DATACITE = "datacite"

#: The Crossref REST API resolver's name in a resolver setting.
CROSSREF = "crossref"

#: The PubMed (NCBI E-utilities) resolver's name in a resolver setting.
PUBMED = "pubmed"

#: Online resolvers, in the order ``auto`` asks them after the corpora.
ONLINE_RESOLVERS = (CROSSREF, PUBMED, DATACITE)

#: Where a record came from (``record["resolver_kind"]``).
KIND_OFFLINE, KIND_ONLINE, KIND_SNAPSHOT = "offline", "online", "snapshot"

#: Crossref REST API (``GET <base>/works/<doi>``); overridable for a mirror.
CROSSREF_API_ENV = "SCITEX_CLEW_CROSSREF_API"
CROSSREF_API = "https://api.crossref.org"

#: NCBI E-utilities base; overridable for a mirror.
PUBMED_API_ENV = "SCITEX_CLEW_PUBMED_API"
PUBMED_API = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

#: DataCite REST API (``GET <base>/dois/<doi>``); overridable for a mirror.
DATACITE_API_ENV = "SCITEX_CLEW_DATACITE_API"
DATACITE_API = "https://api.datacite.org"


class ResolverUnavailable(RuntimeError):
    """The resolver cannot answer (not installed, no database, no server)."""


class Resolver(Protocol):
    """What the citation check needs from a resolver."""

    name: str

    def lookup(self, doi: str) -> dict[str, Any] | None:
        """Metadata of the work ``doi`` names, or None if it does not resolve."""


def normalize_doi(doi: str | None) -> str:
    """``https://doi.org/10.1/X`` / ``doi:10.1/X`` -> ``10.1/x`` (lowercase)."""
    text = str(doi or "").strip()
    lowered = text.lower()
    for prefix in (
        "https://doi.org/",
        "http://doi.org/",
        "https://dx.doi.org/",
        "http://dx.doi.org/",
        "doi:",
    ):
        if lowered.startswith(prefix):
            text = text[len(prefix) :]
            break
    return text.strip().lower()


def _record(work: Any) -> dict[str, Any] | None:
    """A corpus ``Work`` (or mapping) as ``{"title", "authors", "year", ...}``."""
    if work is None:
        return None
    get = work.get if isinstance(work, dict) else (lambda k: getattr(work, k, None))
    journal = get("journal") or get("source")
    if isinstance(journal, dict):
        journal = journal.get("display_name") or journal.get("name")
    authors = get("authors") or []
    if isinstance(authors, str):
        authors = [authors]
    names: list[str] = []
    for author in authors:
        if isinstance(author, dict):
            author = (
                author.get("name")
                or author.get("display_name")
                or " ".join(
                    part for part in (author.get("given"), author.get("family")) if part
                )
            )
        if author and str(author).strip():
            names.append(str(author).strip())
    year = get("year")
    try:
        year = int(year) if year not in (None, "") else None
    except (TypeError, ValueError):
        year = None
    record = {
        "doi": get("doi"),
        "title": get("title"),
        "authors": names,
        "year": year,
        "journal": journal,
    }
    subtitle = get("subtitle")  # Crossref keeps it apart, as a list
    if isinstance(subtitle, (list, tuple)):
        subtitle = next((s for s in subtitle if s), None)
    if subtitle:
        record["subtitle"] = str(subtitle)
    return record


class SnapshotResolver:
    """DOI -> metadata from a JSON file (``{"<doi>": {"title", "authors", "year"}}``).

    A DOI absent from the file does not resolve. The file is read once.
    """

    kind = KIND_SNAPSHOT
    #: A curated record of what each DOI resolved to: its hits stand.
    registry = True
    #: A frozen record: what it lacks, the snapshot says does not resolve.
    authoritative = True

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.name = f"snapshot:{self.path.name}"
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ResolverUnavailable(f"cannot read DOI snapshot {self.path}: {exc}")
        if not isinstance(raw, dict):
            raise ResolverUnavailable(f"DOI snapshot {self.path} is not a JSON object")
        self.version = "sha256:" + hashlib.sha256(self.path.read_bytes()).hexdigest()
        mtime = self.path.stat().st_mtime
        self.date = _dt.datetime.fromtimestamp(mtime, _dt.timezone.utc).date().isoformat()
        self._records = {normalize_doi(k): v for k, v in raw.items()}

    def lookup(self, doi: str) -> dict[str, Any] | None:
        return _record(self._records.get(normalize_doi(doi)))


class PackageResolver:
    """An offline corpus package with ``get(doi)`` (crossref-local / openalex-local).

    Not authoritative: the corpus is a snapshot of a registry, so a DOI it
    lacks may simply be newer than the snapshot.
    """

    kind = KIND_OFFLINE
    authoritative = False

    def __init__(self, package: str):
        self.name = package
        #: A hit in a copy of a registry (crossref-local) shows the DOI was
        #: registered; a hit in an aggregator (openalex-local) does not.
        self.registry = package in REGISTRY_COPIES
        module_name = package.replace("-", "_")
        try:
            self._module = importlib.import_module(module_name)
        except ImportError as exc:
            raise ResolverUnavailable(f"{package} is not installed") from exc
        if not callable(getattr(self._module, "get", None)):
            raise ResolverUnavailable(f"{package} has no get(doi)")
        try:
            self.version: str | None = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            self.version = getattr(self._module, "__version__", None)
        self.date: str | None = None

    def lookup(self, doi: str) -> dict[str, Any] | None:
        try:
            work = self._module.get(normalize_doi(doi))
        except Exception as exc:
            raise ResolverUnavailable(f"{self.name} lookup failed: {exc}") from exc
        return _record(work)


def _datacite_record(payload: Any) -> dict[str, Any] | None:
    """A DataCite ``/dois/<doi>`` JSON:API document as a resolver record."""
    data = payload.get("data") if isinstance(payload, dict) else None
    attrs = data.get("attributes") if isinstance(data, dict) else None
    if not isinstance(attrs, dict):
        return None
    titles = [t for t in attrs.get("titles") or [] if isinstance(t, dict)]
    main = [t for t in titles if not t.get("titleType")] or titles
    authors = []
    for creator in attrs.get("creators") or []:
        if not isinstance(creator, dict):
            continue
        given, family = creator.get("givenName"), creator.get("familyName")
        name = " ".join(p for p in (given, family) if p) or creator.get("name")
        if name:
            authors.append(name)
    container = attrs.get("container") or {}
    return _record(
        {
            "doi": attrs.get("doi") or data.get("id"),
            "title": main[0].get("title") if main else None,
            "authors": authors,
            "year": attrs.get("publicationYear"),
            "journal": container.get("title") or attrs.get("publisher"),
        }
    )


def _online_lookup(url: str, source: str, timeout: float, **kw: Any) -> Any:
    """:func:`._online.get_json`, its failure as :class:`ResolverUnavailable`."""
    try:
        return get_json(url, source=source, timeout=timeout, **kw)
    except OnlineUnavailable as exc:
        raise ResolverUnavailable(str(exc)) from exc


def _quoted(doi: str) -> str:
    return urllib.parse.quote(normalize_doi(doi), safe="/")


class DataCiteResolver:
    """DOI -> metadata from the DataCite registry (``GET /dois/<doi>``).

    DataCite registers DOIs Crossref does not: arXiv preprints, and data and
    software archives. A 404 means DataCite has no such DOI (does not
    resolve); a network failure or any other error means it cannot answer
    (:class:`ResolverUnavailable`), so the check says "not checked" rather
    than "failed". ``base_url`` (default ``$SCITEX_CLEW_DATACITE_API``, else
    the public API) points it at a mirror or a local server.
    """

    name = DATACITE
    kind = KIND_ONLINE
    authoritative = True
    registry = True
    #: A live registry: no edition to name.
    version: str | None = None
    date: str | None = None

    def __init__(self, base_url: str | None = None, timeout: float = 10.0):
        self.base_url = (
            base_url or os.environ.get(DATACITE_API_ENV) or DATACITE_API
        ).rstrip("/")
        self.timeout = timeout

    def lookup(self, doi: str) -> dict[str, Any] | None:
        url = f"{self.base_url}/dois/{_quoted(doi)}"
        payload = _online_lookup(
            url, DATACITE, self.timeout, accept="application/vnd.api+json"
        )
        if payload is None:
            return None
        record = _datacite_record(payload)
        if record is None:
            raise ResolverUnavailable("datacite: answer has no DOI record")
        return record


def _crossref_record(payload: Any) -> dict[str, Any] | None:
    """A Crossref ``/works/<doi>`` answer as a resolver record."""
    message = payload.get("message") if isinstance(payload, dict) else None
    if not isinstance(message, dict):
        return None

    def first(key: str) -> str | None:
        value = message.get(key)
        if isinstance(value, list):
            value = next((v for v in value if v), None)
        return str(value) if value else None

    year = None
    for key in ("issued", "published-print", "published-online", "created"):
        parts = (message.get(key) or {}).get("date-parts") or []
        if parts and parts[0] and parts[0][0]:
            year = parts[0][0]
            break
    authors = []
    for author in message.get("author") or []:
        if not isinstance(author, dict):
            continue
        family, given = author.get("family"), author.get("given")
        name = ", ".join(p for p in (family, given) if p) or author.get("name")
        if name:
            authors.append(name)
    return _record(
        {
            "doi": message.get("DOI"),
            "title": first("title"),
            "subtitle": first("subtitle"),
            "authors": authors,
            "year": year,
            "journal": first("container-title") or message.get("publisher"),
        }
    )


class CrossrefResolver:
    """DOI -> metadata from the Crossref REST API (``GET /works/<doi>``, no key).

    Crossref registers most journal and book DOIs, so its 404 means the DOI
    is not a Crossref DOI (authoritative; DataCite is asked for the rest).
    Rate limit, retry and cache are :mod:`._online`'s. ``base_url`` (default
    ``$SCITEX_CLEW_CROSSREF_API``) points it at a mirror.
    """

    name = CROSSREF
    kind = KIND_ONLINE
    authoritative = True
    registry = True
    version: str | None = None
    date: str | None = None

    def __init__(self, base_url: str | None = None, timeout: float = 10.0):
        self.base_url = (
            base_url or os.environ.get(CROSSREF_API_ENV) or CROSSREF_API
        ).rstrip("/")
        self.timeout = timeout

    def lookup(self, doi: str) -> dict[str, Any] | None:
        payload = _online_lookup(
            f"{self.base_url}/works/{_quoted(doi)}", CROSSREF, self.timeout
        )
        if payload is None:
            return None
        record = _crossref_record(payload)
        if record is None:
            raise ResolverUnavailable("crossref: answer has no work record")
        return record


def _pubmed_author(name: str) -> str:
    """PubMed's ``"Family AB"`` as ``"Family, AB"`` (family name first)."""
    family, _, initials = str(name).strip().rpartition(" ")
    return f"{family}, {initials}" if family else initials


class PubMedResolver:
    """DOI -> metadata from PubMed (NCBI E-utilities ``esearch`` + ``esummary``).

    A second online source for biomedical DOIs. PubMed is an index, not a
    registry: a DOI it lacks may still exist, so it is not authoritative and
    its miss alone never makes a DOI "does not resolve". Requests carry the
    generic ``tool`` name NCBI asks for and no e-mail. ``base_url`` (default
    ``$SCITEX_CLEW_PUBMED_API``) points it at a mirror.
    """

    name = PUBMED
    kind = KIND_ONLINE
    authoritative = False
    #: An index: a hit does not show the DOI is registered.
    registry = False
    version: str | None = None
    date: str | None = None
    #: NCBI allows 3 requests/s without an API key.
    min_interval = 0.34

    def __init__(self, base_url: str | None = None, timeout: float = 10.0):
        self.base_url = (
            base_url or os.environ.get(PUBMED_API_ENV) or PUBMED_API
        ).rstrip("/")
        self.timeout = timeout

    def _get(self, endpoint: str, **params: str) -> Any:
        query = urllib.parse.urlencode(
            {**params, "retmode": "json", "tool": "scitex-clew"}
        )
        return _online_lookup(
            f"{self.base_url}/{endpoint}?{query}",
            PUBMED,
            self.timeout,
            min_interval=self.min_interval,
        )

    def lookup(self, doi: str) -> dict[str, Any] | None:
        doi = normalize_doi(doi)
        found = self._get("esearch.fcgi", db="pubmed", term=f"{doi}[doi]")
        ids = ((found or {}).get("esearchresult") or {}).get("idlist") or []
        for pmid in ids[:3]:
            summary = self._get("esummary.fcgi", db="pubmed", id=str(pmid))
            item = ((summary or {}).get("result") or {}).get(str(pmid))
            if not isinstance(item, dict):
                continue
            dois = [
                normalize_doi(a.get("value"))
                for a in item.get("articleids") or []
                if isinstance(a, dict) and a.get("idtype") == "doi"
            ]
            if doi not in dois:
                continue  # a loose esearch hit, not this DOI
            authors = [
                _pubmed_author(a.get("name"))
                for a in item.get("authors") or []
                if isinstance(a, dict) and a.get("name")
            ]
            record = _record(
                {
                    "doi": doi,
                    "title": item.get("title"),
                    "authors": authors,
                    "year": (str(item.get("pubdate") or "")[:4] or None),
                    "journal": item.get("fulljournalname") or item.get("source"),
                }
            )
            if record is not None:
                record["pmid"] = str(pmid)
            return record
        return None


class ChainResolver:
    """Ask each resolver in turn; the first record wins.

    A record carries ``resolver`` (the member that answered) and
    ``resolver_kind`` (``offline`` / ``online`` / ``snapshot``). A miss is
    ``None`` (does not resolve) only when an *authoritative* member answered
    it and no authoritative member failed; otherwise
    :class:`ResolverUnavailable`: a non-authoritative miss (an offline
    corpus, an index) means "not in this copy", not "does not exist".
    A resolver without an ``authoritative`` attribute counts as authoritative.

    A record from a member that is not a *registry* (``registry = False``: an
    aggregator such as openalex-local, an index such as PubMed) is only
    provisional, because an aggregator can hold a DOI no agency registered,
    or an author in another form. The chain then asks the remaining members:
    a registry's record replaces it; if every registry asked says the DOI
    does not exist (and none failed), the DOI does not resolve; if no
    registry could answer, the provisional record is returned with
    ``registration_confirmed = False``. A resolver without a ``registry``
    attribute counts as a registry.
    """

    def __init__(self, resolvers: Iterable[Resolver]):
        self.resolvers = list(resolvers)
        self.name = "+".join(r.name for r in self.resolvers) or "none"
        self.authoritative = any(
            getattr(r, "authoritative", True) for r in self.resolvers
        )

    def lookup(self, doi: str) -> dict[str, Any] | None:
        authoritative_answered = False
        authoritative_failed = False
        failures: list[str] = []
        misses: list[str] = []
        provisional: dict[str, Any] | None = None
        for resolver in self.resolvers:
            authoritative = getattr(resolver, "authoritative", True)
            try:
                record = resolver.lookup(doi)
            except ResolverUnavailable as exc:
                failures.append(str(exc))
                authoritative_failed = authoritative_failed or authoritative
                continue
            if record is not None:
                record = dict(record)
                record.setdefault("resolver", resolver.name)
                record.setdefault("resolver_kind", getattr(resolver, "kind", None))
                if getattr(resolver, "registry", True):
                    if provisional is not None:
                        record.setdefault("superseded", provisional["resolver"])
                    return record
                if provisional is None:
                    provisional = record
                continue
            misses.append(resolver.name)
            authoritative_answered = authoritative_answered or authoritative
        if provisional is not None:
            if authoritative_answered and not authoritative_failed:
                return None  # held by an aggregator, registered nowhere
            provisional["registration_confirmed"] = False
            return provisional
        if authoritative_answered and not authoritative_failed:
            return None
        why = "; ".join(failures) or "no resolver configured"
        if misses and not authoritative_answered:
            asked = "; ".join(failures) if failures else "no registry was asked"
            why = f"not in {', '.join(misses)} (a copy, not the registry); {asked}"
        raise ResolverUnavailable(why)


def describe_resolver(resolver: Resolver | None) -> list[dict[str, Any]]:
    """``[{name, version, date, endpoint, kind}]`` for each source ``resolver`` asks.

    A :class:`ChainResolver` lists its members in order; any other resolver
    is one source. ``version`` / ``date`` / ``endpoint`` are None when the
    resolver cannot tell. ``[]`` for None (no resolver).
    """
    if resolver is None:
        return []
    members = resolver.resolvers if isinstance(resolver, ChainResolver) else [resolver]
    return [
        {
            "name": getattr(member, "name", None) or type(member).__name__,
            "version": getattr(member, "version", None),
            "date": getattr(member, "date", None),
            "endpoint": getattr(member, "base_url", None),
            "kind": getattr(member, "kind", None),
        }
        for member in members
    ]


_ONLINE_CLASSES = {
    CROSSREF: CrossrefResolver,
    PUBMED: PubMedResolver,
    DATACITE: DataCiteResolver,
}


def default_resolver(setting: str | None = None) -> Resolver | None:
    """The resolver ``SCITEX_CLEW_CITATION_RESOLVER`` (or ``setting``) names.

    ``off`` / ``none`` -> None (every DOI is reported as not checked);
    ``auto`` (default) -> the installed offline corpora, then Crossref,
    PubMed and DataCite online for the DOIs they do not hold; ``offline`` ->
    the installed corpora only (a DOI they lack is then "not checked", never
    "does not resolve"); a comma list of resolver names (``crossref-local``,
    ``openalex-local``, ``crossref``, ``pubmed``, ``datacite``); or a path
    to a ``.json`` snapshot. None also when ``offline`` finds nothing
    installed.
    """
    value = setting if setting is not None else os.environ.get(RESOLVER_ENV, "auto")
    value = value.strip()
    mode = value.lower()
    if mode in ("off", "none", "0", "false"):
        return None
    if mode.endswith(".json"):
        return SnapshotResolver(value)
    preset = mode in ("", "auto", "offline")
    if preset:
        online = [] if mode == "offline" else list(ONLINE_RESOLVERS)
        names = list(PACKAGE_RESOLVERS) + online
    else:
        names = [part.strip() for part in value.split(",") if part.strip()]
    resolvers: list[Resolver] = []
    for name in names:
        online_cls = _ONLINE_CLASSES.get(name.lower())
        if online_cls is not None:
            resolvers.append(online_cls())
            continue
        try:
            resolvers.append(PackageResolver(name))
        except ResolverUnavailable:
            if not preset:
                raise
    return ChainResolver(resolvers) if resolvers else None


__all__ = [
    "CROSSREF",
    "CROSSREF_API",
    "CROSSREF_API_ENV",
    "CrossrefResolver",
    "KIND_OFFLINE",
    "KIND_ONLINE",
    "KIND_SNAPSHOT",
    "ONLINE_RESOLVERS",
    "PUBMED",
    "PUBMED_API",
    "PUBMED_API_ENV",
    "PubMedResolver",
    "DATACITE",
    "DATACITE_API",
    "DATACITE_API_ENV",
    "PACKAGE_RESOLVERS",
    "RESOLVER_ENV",
    "ChainResolver",
    "DataCiteResolver",
    "PackageResolver",
    "Resolver",
    "ResolverUnavailable",
    "SnapshotResolver",
    "default_resolver",
    "describe_resolver",
    "normalize_doi",
]

# EOF
