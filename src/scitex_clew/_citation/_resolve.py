#!/usr/bin/env python3
"""DOI resolvers for the citation check — offline metadata lookups.

A citation's source is the cited work. To say a bib entry names a real work,
Clew looks its DOI up and compares the record with the entry
(:mod:`._check`). The lookup is done by a *resolver*: anything with a
``name`` and a ``lookup(doi)`` method that returns the record's metadata
(``{"title", "authors", "year", ...}``), ``None`` when the DOI does not
resolve, or raises :class:`ResolverUnavailable` when it cannot answer at all
(no database, no server). Clew never asks the open web itself.

Resolvers shipped here:

* :class:`PackageResolver` -- the offline corpora ``crossref-local`` and
  ``openalex-local`` (``get(doi)``), used when installed.
* :class:`SnapshotResolver` -- a JSON file mapping DOI -> metadata. A frozen,
  reviewable record of what each DOI resolved to; also what tests use.
* :class:`ChainResolver` -- tries several in order; the first record wins.

Which one runs is set by ``SCITEX_CLEW_CITATION_RESOLVER``
(:func:`default_resolver`): ``auto`` (default: crossref-local, then
openalex-local, whichever is installed), ``off``, a comma list of
``crossref-local`` / ``openalex-local``, or the path of a ``.json`` snapshot.
"""

from __future__ import annotations

import importlib
import json
import os
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Protocol

#: Environment switch naming the resolver (see :func:`default_resolver`).
RESOLVER_ENV = "SCITEX_CLEW_CITATION_RESOLVER"

#: Offline corpus packages, in the order ``auto`` tries them.
PACKAGE_RESOLVERS = ("crossref-local", "openalex-local")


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

    def lookup(self, doi: str) -> dict[str, Any] | None:
        try:
            work = self._module.get(normalize_doi(doi))
        except Exception as exc:
            raise ResolverUnavailable(f"{self.name} lookup failed: {exc}") from exc
        return _record(work)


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


def default_resolver(setting: str | None = None) -> Resolver | None:
    """The resolver ``SCITEX_CLEW_CITATION_RESOLVER`` (or ``setting``) names.

    ``off`` / ``none`` -> None (every DOI is reported as not checked);
    ``auto`` (default) -> the installed offline corpora; a comma list of
    package names; or a path to a ``.json`` snapshot. None also when ``auto``
    finds nothing installed.
    """
    value = setting if setting is not None else os.environ.get(RESOLVER_ENV, "auto")
    value = value.strip()
    if value.lower() in ("off", "none", "0", "false"):
        return None
    if value.lower().endswith(".json"):
        return SnapshotResolver(value)
    names = (
        PACKAGE_RESOLVERS
        if value.lower() in ("", "auto")
        else [part.strip() for part in value.split(",") if part.strip()]
    )
    resolvers: list[Resolver] = []
    for name in names:
        try:
            resolvers.append(PackageResolver(name))
        except ResolverUnavailable:
            if value.lower() not in ("", "auto"):
                raise
    return ChainResolver(resolvers) if resolvers else None


__all__ = [
    "PACKAGE_RESOLVERS",
    "RESOLVER_ENV",
    "ChainResolver",
    "PackageResolver",
    "Resolver",
    "ResolverUnavailable",
    "SnapshotResolver",
    "default_resolver",
    "normalize_doi",
]

# EOF
