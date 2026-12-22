#!/usr/bin/env python3
"""DOI resolvers: DataCite-registered DOIs (arXiv preprints, data archives).

The Crossref-derived offline corpora do not hold DOIs registered with
DataCite, so a real arXiv DOI (``10.48550/arXiv.<id>``) read as "does not
resolve". :class:`DataCiteResolver` asks the DataCite registry. These tests
point it at a DataCite-shaped server on the loopback interface (its
``base_url`` seam): no outside network, no mocks of the resolver.

Per PA-307 §3: AAA markers + one assertion per test.
"""

from __future__ import annotations

import json
import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from scitex_clew._citation import (
    ChainResolver,
    DataCiteResolver,
    ResolverUnavailable,
    SnapshotResolver,
    check_citations,
    default_resolver,
)

#: A DataCite ``/dois/<doi>`` answer, trimmed to the fields Clew reads. The
#: description carries a raw newline, as real DataCite answers do.
ARXIV_DOI = "10.48550/arxiv.2101.00001"
ARXIV_RECORD = {
    "data": {
        "id": ARXIV_DOI,
        "type": "dois",
        "attributes": {
            "doi": ARXIV_DOI,
            "titles": [{"title": "A Preprint About Provenance Graphs"}],
            "creators": [
                {"name": "Doe, Jane", "givenName": "Jane", "familyName": "Doe"},
                {"name": "Roe, Rich", "givenName": "Rich", "familyName": "Roe"},
            ],
            "publicationYear": 2021,
            "publisher": "arXiv",
            "container": {},
            "descriptions": [{"description": "line one\nline two"}],
        },
    }
}

BIB = r"""
@misc{preprint2021,
  author = {Doe, Jane and Roe, Rich},
  title = {A Preprint About Provenance Graphs},
  year = {2021},
  doi = {10.48550/arXiv.2101.00001},
}
"""


class _DataCite(BaseHTTPRequestHandler):
    """``GET /dois/<doi>``: the record above, 404 for any other DOI,
    500 for DOIs under the ``10.5555/`` test prefix."""

    def do_GET(self):
        doi = self.path.split("/dois/", 1)[-1].lower()
        if doi.startswith("10.5555/"):
            self.send_response(500)
            self.end_headers()
            return
        if doi != ARXIV_DOI:
            self.send_response(404)
            self.end_headers()
            return
        body = json.dumps(ARXIV_RECORD).replace("\\n", "\n").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.api+json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # keep test output quiet
        pass


@pytest.fixture(scope="module")
def datacite_url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _DataCite)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.fixture
def datacite_env(datacite_url):
    prev = os.environ.get("SCITEX_CLEW_DATACITE_API")
    os.environ["SCITEX_CLEW_DATACITE_API"] = datacite_url
    yield datacite_url
    if prev is None:
        os.environ.pop("SCITEX_CLEW_DATACITE_API", None)
    else:
        os.environ["SCITEX_CLEW_DATACITE_API"] = prev


@pytest.fixture
def closed_port_url():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    # The socket is closed: nothing listens on the port while the test runs.
    yield f"http://127.0.0.1:{port}"


@pytest.fixture
def bib(tmp_path):
    path = tmp_path / "refs.bib"
    path.write_text(BIB, encoding="utf-8")
    return path


class TestDataCiteResolver:
    def test_arxiv_doi_resolves_to_its_title(self, datacite_url):
        # Arrange
        resolver = DataCiteResolver(base_url=datacite_url)
        # Act
        record = resolver.lookup("10.48550/arXiv.2101.00001")
        # Assert
        assert record["title"] == "A Preprint About Provenance Graphs"

    def test_authors_are_given_then_family_name(self, datacite_url):
        # Arrange
        resolver = DataCiteResolver(base_url=datacite_url)
        # Act
        record = resolver.lookup("https://doi.org/10.48550/arXiv.2101.00001")
        # Assert
        assert record["authors"] == ["Jane Doe", "Rich Roe"]

    def test_year_is_the_publication_year(self, datacite_url):
        # Arrange
        resolver = DataCiteResolver(base_url=datacite_url)
        # Act
        record = resolver.lookup(ARXIV_DOI)
        # Assert
        assert record["year"] == 2021

    def test_unknown_doi_does_not_resolve(self, datacite_url):
        # Arrange
        resolver = DataCiteResolver(base_url=datacite_url)
        # Act
        record = resolver.lookup("10.48550/arXiv.9999.99999")
        # Assert
        assert record is None

    def test_server_error_is_unavailable_not_unresolved(self, datacite_url):
        # Arrange
        resolver = DataCiteResolver(base_url=datacite_url)
        # Act
        # Assert
        with pytest.raises(ResolverUnavailable):
            resolver.lookup("10.5555/anything")

    def test_unreachable_registry_is_unavailable(self, closed_port_url):
        # Arrange
        resolver = DataCiteResolver(base_url=closed_port_url, timeout=2)
        # Act
        # Assert
        with pytest.raises(ResolverUnavailable):
            resolver.lookup(ARXIV_DOI)

    def test_base_url_comes_from_the_environment(self, datacite_env):
        # Arrange
        # Act
        resolver = DataCiteResolver()
        # Assert
        assert resolver.base_url == datacite_env


class TestArxivCitationCheck:
    def test_arxiv_entry_is_matched_after_the_offline_corpus_misses(
        self, tmp_path, bib, datacite_url
    ):
        # Arrange: an offline corpus without the DOI, then DataCite.
        snapshot = tmp_path / "empty.json"
        snapshot.write_text("{}", encoding="utf-8")
        chain = ChainResolver(
            [SnapshotResolver(snapshot), DataCiteResolver(base_url=datacite_url)]
        )
        # Act
        check = check_citations(["preprint2021"], [bib], chain)[0]
        # Assert
        assert check.outcome == "matched"

    def test_matched_arxiv_entry_names_datacite_as_its_resolver(
        self, bib, datacite_url
    ):
        # Arrange
        chain = ChainResolver([DataCiteResolver(base_url=datacite_url)])
        # Act
        check = check_citations(["preprint2021"], [bib], chain)[0]
        # Assert
        assert check.resolver == "datacite"


class TestResolverSetting:
    def test_auto_asks_datacite_last(self):
        # Arrange
        # Act
        chosen = default_resolver("auto")
        # Assert
        assert chosen.resolvers[-1].name == "datacite"

    def test_offline_never_asks_datacite(self):
        # Arrange
        # Act
        chosen = default_resolver("offline")
        # Assert
        assert "datacite" not in (chosen.name if chosen else "")

    def test_datacite_can_be_named_alone(self):
        # Arrange
        # Act
        chosen = default_resolver("datacite")
        # Assert
        assert chosen.name == "datacite"


@pytest.fixture
def no_doi_cache():
    """The online answer cache off for one test, restored afterwards."""
    prev = os.environ.get("SCITEX_CLEW_DOI_CACHE")
    os.environ["SCITEX_CLEW_DOI_CACHE"] = "off"
    yield
    if prev is None:
        os.environ.pop("SCITEX_CLEW_DOI_CACHE", None)
    else:
        os.environ["SCITEX_CLEW_DOI_CACHE"] = prev


class _Aggregator(SnapshotResolver):
    """A non-registry corpus (like openalex-local): a real snapshot file whose
    hits do not show the DOI is registered."""

    name = "openalex-local"
    kind = "offline"
    authoritative = False
    registry = False

    def __init__(self, path):
        super().__init__(path)
        self.name = "openalex-local"


def _aggregator(tmp_path, doi, authors):
    path = tmp_path / "aggregator.json"
    record = {"title": "A Preprint About Provenance Graphs", "authors": authors, "year": 2021}
    path.write_text(json.dumps({doi: record}), encoding="utf-8")
    return _Aggregator(path)


class TestRegistryConfirmsAggregatorHits:
    """An aggregator's record is provisional: a registry's record wins, a DOI
    no registry holds does not resolve, and an unconfirmed record says so."""

    def test_registry_record_replaces_an_aggregators_other_author_form(
        self, tmp_path, bib, datacite_url, no_doi_cache
    ):
        # Arrange: the aggregator spells the first author differently.
        agg = _aggregator(tmp_path, ARXIV_DOI, ["Jane Doe-Smith", "Rich Roe"])
        chain = ChainResolver([agg, DataCiteResolver(base_url=datacite_url)])
        # Act
        check = check_citations(["preprint2021"], [bib], chain)[0]
        # Assert
        assert (check.outcome, check.resolver) == ("matched", "datacite")

    def test_doi_held_only_by_an_aggregator_does_not_resolve(
        self, tmp_path, datacite_url, no_doi_cache
    ):
        # Arrange: the registry answers 404 for this DOI.
        doi = "10.2307/0000001"
        agg = _aggregator(tmp_path, doi, ["Jane Doe"])
        chain = ChainResolver([agg, DataCiteResolver(base_url=datacite_url)])
        # Act
        record = chain.lookup(doi)
        # Assert
        assert record is None

    def test_aggregator_record_is_marked_unconfirmed_when_no_registry_answers(
        self, tmp_path, closed_port_url, no_doi_cache
    ):
        # Arrange: the registry cannot be reached.
        agg = _aggregator(tmp_path, ARXIV_DOI, ["Jane Doe"])
        chain = ChainResolver([agg, DataCiteResolver(base_url=closed_port_url)])
        # Act
        record = chain.lookup(ARXIV_DOI)
        # Assert
        assert record["registration_confirmed"] is False

    def test_registry_copy_hit_is_returned_without_asking_further(self, tmp_path):
        # Arrange: a registry-backed snapshot first, an unreachable member after it.
        path = tmp_path / "registry.json"
        path.write_text(json.dumps({ARXIV_DOI: {"title": "T", "authors": ["Doe, Jane"], "year": 2021}}))
        chain = ChainResolver([SnapshotResolver(path), DataCiteResolver(base_url="http://127.0.0.1:9")])
        # Act
        record = chain.lookup(ARXIV_DOI)
        # Assert
        assert "registration_confirmed" not in record


# EOF
