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
* :class:`DataCiteResolver` -- the DataCite registry (``api.datacite.org``),
  for DOIs registered with DataCite rather than Crossref: arXiv preprints
  (``10.48550/arXiv.<id>``), Zenodo, Figshare, Dryad and other data and
  software DOIs. The Crossref-derived corpora do not hold them, so without it
  a real arXiv DOI reads as "does not resolve". It is the only resolver that
  asks a web service, and ``auto`` asks it last, only for DOIs no offline
  corpus holds.
* :class:`SnapshotResolver` -- a JSON file mapping DOI -> metadata. A frozen,
  reviewable record of what each DOI resolved to; also what tests use.
* :class:`ChainResolver` -- tries several in order; the first record wins.

Which one runs is set by ``SCITEX_CLEW_CITATION_RESOLVER``
(:func:`default_resolver`): ``auto`` (default: crossref-local, then
openalex-local, whichever is installed, then datacite), ``offline`` (the
installed corpora only, no web service), ``off``, a comma list of
``crossref-local`` / ``openalex-local`` / ``datacite``, or the path of a
``.json`` snapshot.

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
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Protocol

#: Environment switch naming the resolver (see :func:`default_resolver`).
RESOLVER_ENV = "SCITEX_CLEW_CITATION_RESOLVER"

#: Offline corpus packages, in the order ``auto`` tries them.
PACKAGE_RESOLVERS = ("crossref-local", "openalex-local")

#: The DataCite registry resolver's name in a resolver setting.
DATACITE = "datacite"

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
    return {
        "doi": get("doi"),
        "title": get("title"),
        "authors": names,
        "year": year,
        "journal": journal,
    }


class SnapshotResolver:
    """DOI -> metadata from a JSON file (``{"<doi>": {"title", "authors", "year"}}``).

    A DOI absent from the file does not resolve. The file is read once.
    """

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
        self.date = _dt.datetime.fromtimestamp(mtime, _dt.UTC).date().isoformat()
        self._records = {normalize_doi(k): v for k, v in raw.items()}

    def lookup(self, doi: str) -> dict[str, Any] | None:
        return _record(self._records.get(normalize_doi(doi)))


class PackageResolver:
    """An offline corpus package with ``get(doi)`` (crossref-local / openalex-local)."""

    def __init__(self, package: str):
        self.name = package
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
    #: A live registry: no edition to name.
    version: str | None = None
    date: str | None = None

    def __init__(self, base_url: str | None = None, timeout: float = 10.0):
        self.base_url = (
            base_url or os.environ.get(DATACITE_API_ENV) or DATACITE_API
        ).rstrip("/")
        self.timeout = timeout

    def lookup(self, doi: str) -> dict[str, Any] | None:
        doi = normalize_doi(doi)
        url = f"{self.base_url}/dois/{urllib.parse.quote(doi, safe='/')}"
        request = urllib.request.Request(
            url, headers={"Accept": "application/vnd.api+json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise ResolverUnavailable(f"datacite: HTTP {exc.code}") from exc
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            raise ResolverUnavailable(f"datacite unreachable: {exc}") from exc
        try:
            # DataCite descriptions may carry raw control characters.
            payload = json.loads(body, strict=False)
        except ValueError as exc:
            raise ResolverUnavailable(f"datacite: unreadable answer ({exc})") from exc
        record = _datacite_record(payload)
        if record is None:
            raise ResolverUnavailable("datacite: answer has no DOI record")
        return record


class ChainResolver:
    """Ask each resolver in turn; the first record wins.

    ``None`` (does not resolve) only when at least one resolver answered and
    none had the DOI; :class:`ResolverUnavailable` when none could answer.
    """

    def __init__(self, resolvers: Iterable[Resolver]):
        self.resolvers = list(resolvers)
        self.name = "+".join(r.name for r in self.resolvers) or "none"

    def lookup(self, doi: str) -> dict[str, Any] | None:
        answered: list[str] = []
        failures: list[str] = []
        for resolver in self.resolvers:
            try:
                record = resolver.lookup(doi)
            except ResolverUnavailable as exc:
                failures.append(str(exc))
                continue
            answered.append(resolver.name)
            if record is not None:
                record = dict(record)
                record["resolver"] = resolver.name
                return record
        if answered:
            return None
        raise ResolverUnavailable("; ".join(failures) or "no resolver configured")


def describe_resolver(resolver: Resolver | None) -> list[dict[str, Any]]:
    """``[{name, version, date, endpoint}]`` for each source ``resolver`` asks.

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
        }
        for member in members
    ]


def default_resolver(setting: str | None = None) -> Resolver | None:
    """The resolver ``SCITEX_CLEW_CITATION_RESOLVER`` (or ``setting``) names.

    ``off`` / ``none`` -> None (every DOI is reported as not checked);
    ``auto`` (default) -> the installed offline corpora, then DataCite for
    the DOIs they do not hold; ``offline`` -> the installed corpora only; a
    comma list of resolver names (``crossref-local``, ``openalex-local``,
    ``datacite``); or a path to a ``.json`` snapshot. None also when
    ``offline`` finds nothing installed.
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
        names = list(PACKAGE_RESOLVERS) + ([] if mode == "offline" else [DATACITE])
    else:
        names = [part.strip() for part in value.split(",") if part.strip()]
    resolvers: list[Resolver] = []
    for name in names:
        if name.lower() == DATACITE:
            resolvers.append(DataCiteResolver())
            continue
        try:
            resolvers.append(PackageResolver(name))
        except ResolverUnavailable:
            if not preset:
                raise
    return ChainResolver(resolvers) if resolvers else None


__all__ = [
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
