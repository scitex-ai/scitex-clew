#!/usr/bin/env python3
"""Recent DOIs: the offline corpora lack them, the online registries do not.

A DOI minted after an offline corpus snapshot reads as "does not resolve"
when only the corpus is asked. These tests check the fallback: Crossref
(and PubMed as a second source) answer for it, the record says it came from
an online source, a corpus miss alone is never "does not resolve", and a
network failure is "not checked", never "absent".

Every server is a registry-shaped HTTP server on the loopback interface
(the resolvers' ``base_url`` seam): no outside network, no mocks of the
resolvers. The DOIs are synthetic (``10.5555/*``). The live check against
the real Crossref / PubMed is opt-in: ``SCITEX_CLEW_LIVE_NETWORK=1``.
AAA markers, one assertion per test.
"""

from __future__ import annotations

import json
import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest
from scitex_clew._citation import (
    ChainResolver,
    CrossrefResolver,
    PubMedResolver,
    ResolverUnavailable,
    SnapshotResolver,
    check_citations,
    default_resolver,
)
from scitex_clew._citation._online import user_agent
from scitex_clew._exchange._citations import recheck_citations

RECENT_DOI = "10.5555/recent.2026.001"
RECENT_TITLE = "Seizure forecasting with multiple timescales and features"
PUBMED_ONLY_DOI = "10.5555/pubmed.only.002"

CROSSREF_WORK = {
    "status": "ok",
    "message": {
        "DOI": RECENT_DOI,
        "title": [RECENT_TITLE],
        "subtitle": ["a long-term study"],
        "author": [
            {"given": "Jane", "family": "Doe"},
            {"given": "Rich", "family": "Roe"},
        ],
        "issued": {"date-parts": [[2026, 1, 15]]},
        "container-title": ["Journal of Examples"],
    },
}

PUBMED_SUMMARY = {
    "result": {
        "uids": ["4242"],
        "4242": {
            "title": "A biomedical paper only an index knows.",
            "authors": [{"name": "Tauste Campo A"}, {"name": "Doe J"}],
            "pubdate": "2026 Feb 3",
            "fulljournalname": "Journal of Examples",
            "articleids": [
                {"idtype": "pubmed", "value": "4242"},
                {"idtype": "doi", "value": PUBMED_ONLY_DOI},
            ],
        },
    }
}

BIB = rf"""
@article{{recent2026,
  author = {{Doe, Jane and Roe, Rich}},
  title = {{Seizure forecasting with multiple timescales and features}},
  journal = {{Journal of Examples}},
  year = {{2026}},
  doi = {{{RECENT_DOI}}},
}}
"""


class _Registry(BaseHTTPRequestHandler):
    """Crossref ``/works/<doi>`` and PubMed ``esearch`` / ``esummary``.

    ``/works/10.5555/busy*`` answers 503 (no Retry-After wait: 0); every
    request's User-Agent is recorded on the server.
    """

    def do_GET(self):
        self.server.user_agents.append(self.headers.get("User-Agent"))
        self.server.paths.append(self.path)
        url = urlparse(self.path)
        if url.path.startswith("/works/"):
            doi = url.path[len("/works/") :].lower()
            if doi.startswith("10.5555/busy"):
                return self._send(503, None, {"Retry-After": "0"})
            if doi == RECENT_DOI:
                return self._send(200, CROSSREF_WORK)
            return self._send(404, None)
        query = parse_qs(url.query)
        if url.path.endswith("/esearch.fcgi"):
            term = query.get("term", [""])[0]
            ids = ["4242"] if term == f"{PUBMED_ONLY_DOI}[doi]" else []
            return self._send(200, {"esearchresult": {"idlist": ids}})
        if url.path.endswith("/esummary.fcgi"):
            return self._send(200, PUBMED_SUMMARY)
        return self._send(404, None)

    def _send(self, code, payload, headers=None):
        body = json.dumps(payload).encode("utf-8") if payload is not None else b""
        self.send_response(code)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def registry():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Registry)
    server.user_agents, server.paths = [], []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def url(registry):
    return f"http://127.0.0.1:{registry.server_address[1]}"


@pytest.fixture
def closed_url():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    yield f"http://127.0.0.1:{port}"


class _Corpus:
    """An offline corpus without the DOI (what a lagging snapshot is)."""

    name = "crossref-local"
    kind = "offline"
    authoritative = False

    def lookup(self, doi):
        return None


def _unavailable(resolver, doi):
    """The :class:`ResolverUnavailable` a lookup raises, or None."""
    try:
        resolver.lookup(doi)
    except ResolverUnavailable as exc:
        return exc
    return None


@pytest.fixture
def bib(tmp_path):
    path = tmp_path / "refs.bib"
    path.write_text(BIB, encoding="utf-8")
    return path


class TestCrossrefResolver:
    def test_recent_doi_resolves_to_its_title(self, url):
        # Arrange
        resolver = CrossrefResolver(base_url=url)
        # Act
        record = resolver.lookup(RECENT_DOI)
        # Assert
        assert record["title"] == RECENT_TITLE

    def test_authors_are_family_name_first(self, url):
        # Arrange
        resolver = CrossrefResolver(base_url=url)
        # Act
        record = resolver.lookup(f"https://doi.org/{RECENT_DOI}")
        # Assert
        assert record["authors"] == ["Doe, Jane", "Roe, Rich"]

    def test_year_is_the_issued_year(self, url):
        # Arrange
        resolver = CrossrefResolver(base_url=url)
        # Act
        record = resolver.lookup(RECENT_DOI)
        # Assert
        assert record["year"] == 2026

    def test_unknown_doi_does_not_resolve(self, url):
        # Arrange
        resolver = CrossrefResolver(base_url=url)
        # Act
        record = resolver.lookup("10.5555/never.minted")
        # Assert
        assert record is None

    def test_busy_registry_is_retried_once(self, url, registry):
        # Arrange
        resolver = CrossrefResolver(base_url=url)
        before = len(registry.paths)
        # Act
        _unavailable(resolver, "10.5555/busy.1")
        # Assert
        assert len(registry.paths) - before == 2

    def test_busy_registry_is_unavailable(self, url):
        # Arrange
        resolver = CrossrefResolver(base_url=url)
        # Act
        error = _unavailable(resolver, "10.5555/busy.3")
        # Assert
        assert isinstance(error, ResolverUnavailable)

    def test_unreachable_registry_is_unavailable(self, closed_url):
        # Arrange
        resolver = CrossrefResolver(base_url=closed_url, timeout=2)
        # Act
        # Assert
        with pytest.raises(ResolverUnavailable):
            resolver.lookup(RECENT_DOI)

    def test_user_agent_is_a_generic_client_name_without_email(self, url, registry):
        # Arrange
        resolver = CrossrefResolver(base_url=url)
        # Act
        resolver.lookup("10.5555/ua.check")
        # Assert
        assert (registry.user_agents[-1], "@" in registry.user_agents[-1]) == (
            user_agent(),
            False,
        )

    def test_second_lookup_is_answered_from_the_cache(self, url, registry):
        # Arrange
        resolver = CrossrefResolver(base_url=url)
        resolver.lookup(RECENT_DOI)
        before = len(registry.paths)
        # Act
        resolver.lookup(RECENT_DOI)
        # Assert
        assert len(registry.paths) == before

    def test_a_failure_is_never_cached(self, url, registry):
        # Arrange
        resolver = CrossrefResolver(base_url=url)
        _unavailable(resolver, "10.5555/busy.2")
        before = len(registry.paths)
        # Act
        _unavailable(resolver, "10.5555/busy.2")
        # Assert
        assert len(registry.paths) > before


class TestPubMedResolver:
    def test_doi_resolves_through_esearch_and_esummary(self, url):
        # Arrange
        resolver = PubMedResolver(base_url=url)
        # Act
        record = resolver.lookup(PUBMED_ONLY_DOI)
        # Assert
        assert (record["title"], record["pmid"], record["year"]) == (
            "A biomedical paper only an index knows.",
            "4242",
            2026,
        )

    def test_authors_are_family_name_first(self, url):
        # Arrange
        resolver = PubMedResolver(base_url=url)
        # Act
        record = resolver.lookup(PUBMED_ONLY_DOI)
        # Assert
        assert record["authors"] == ["Tauste Campo, A", "Doe, J"]

    def test_doi_pubmed_lacks_does_not_resolve(self, url):
        # Arrange
        resolver = PubMedResolver(base_url=url)
        # Act
        record = resolver.lookup("10.5555/not.indexed")
        # Assert
        assert record is None

    def test_requests_name_the_tool_and_no_email(self, url, registry):
        # Arrange
        resolver = PubMedResolver(base_url=url)
        # Act
        resolver.lookup("10.5555/tool.check")
        # Assert
        assert (
            "tool=scitex-clew" in registry.paths[-1],
            "email" in registry.paths[-1],
        ) == (
            True,
            False,
        )


class TestOfflineFirstChain:
    def test_recent_doi_is_matched_after_the_corpus_misses(self, bib, url):
        # Arrange
        chain = ChainResolver([_Corpus(), CrossrefResolver(base_url=url)])
        # Act
        check = check_citations(["recent2026"], [bib], chain)[0]
        # Assert
        assert (check.outcome, check.resolver, check.resolver_kind) == (
            "matched",
            "crossref",
            "online",
        )

    def test_online_match_says_the_offline_corpus_lacked_it(self, bib, url):
        # Arrange
        chain = ChainResolver([_Corpus(), CrossrefResolver(base_url=url)])
        # Act
        check = check_citations(["recent2026"], [bib], chain)[0]
        # Assert
        assert "not in the offline corpus" in check.reason

    def test_corpus_miss_alone_is_not_checked_never_unresolved(self, bib):
        # Arrange
        chain = ChainResolver([_Corpus()])
        # Act
        check = check_citations(["recent2026"], [bib], chain)[0]
        # Assert
        assert check.outcome == "unchecked"

    def test_network_down_is_not_checked_never_unresolved(self, bib, closed_url):
        # Arrange
        chain = ChainResolver(
            [_Corpus(), CrossrefResolver(base_url=closed_url, timeout=2)]
        )
        # Act
        check = check_citations(["recent2026"], [bib], chain)[0]
        # Assert
        assert check.outcome == "unchecked"

    def test_pubmed_answers_when_crossref_is_down(self, closed_url, url):
        # Arrange
        chain = ChainResolver(
            [_Corpus(), CrossrefResolver(base_url=closed_url, timeout=2),
             PubMedResolver(base_url=url)]
        )  # fmt: skip
        # Act
        record = chain.lookup(PUBMED_ONLY_DOI)
        # Assert
        assert (record["resolver"], record["resolver_kind"]) == ("pubmed", "online")

    def test_registry_404_with_registry_up_does_not_resolve(self, url):
        # Arrange
        chain = ChainResolver([_Corpus(), CrossrefResolver(base_url=url)])
        # Act
        record = chain.lookup("10.5555/never.minted")
        # Assert
        assert record is None

    def test_pubmed_miss_with_crossref_down_is_unavailable(self, closed_url, url):
        # Arrange: the only answer is a non-authoritative index miss.
        chain = ChainResolver(
            [
                CrossrefResolver(base_url=closed_url, timeout=2),
                PubMedResolver(base_url=url),
            ]
        )
        # Act
        # Assert
        with pytest.raises(ResolverUnavailable):
            chain.lookup("10.5555/never.minted")

    def test_snapshot_stays_authoritative(self, tmp_path):
        # Arrange
        snapshot = tmp_path / "frozen.json"
        snapshot.write_text("{}", encoding="utf-8")
        chain = ChainResolver([SnapshotResolver(snapshot)])
        # Act
        record = chain.lookup(RECENT_DOI)
        # Assert
        assert record is None


class TestRecheckPresentOnline:
    CITATION = {
        "cite_key": "recent2026",
        "doi": RECENT_DOI,
        "outcome": "matched",
        "group": "verified",
        "source": {"doi": RECENT_DOI, "title": RECENT_TITLE,
                   "authors": ["Jane Doe"], "year": 2026},
    }  # fmt: skip

    def test_online_answer_is_present_online_not_present(self, url):
        # Arrange
        chain = ChainResolver([_Corpus(), CrossrefResolver(base_url=url)])
        # Act
        result = recheck_citations([self.CITATION], chain)["citations"][0]
        # Assert
        assert (result["state"], result["resolver"], result["resolver_kind"]) == (
            "present_online",
            "crossref",
            "online",
        )

    def test_network_down_is_unavailable_never_absent(self, closed_url):
        # Arrange
        chain = ChainResolver(
            [_Corpus(), CrossrefResolver(base_url=closed_url, timeout=2)]
        )
        # Act
        summary = recheck_citations([self.CITATION], chain)["summary"]
        # Assert
        assert (summary["unavailable"], summary["absent"]) == (1, 0)


class TestResolverSetting:
    def test_auto_asks_crossref_and_pubmed_before_datacite(self):
        # Arrange
        # Act
        names = [r.name for r in default_resolver("auto").resolvers]
        # Assert
        assert names[-3:] == ["crossref", "pubmed", "datacite"]

    def test_offline_asks_no_web_service(self):
        # Arrange
        # Act
        chosen = default_resolver("offline")
        # Assert
        assert chosen is None or all(r.kind == "offline" for r in chosen.resolvers)

    def test_crossref_can_be_named_alone(self):
        # Arrange
        # Act
        chosen = default_resolver("crossref")
        # Assert
        assert chosen.name == "crossref"


@pytest.mark.skipif(
    os.environ.get("SCITEX_CLEW_LIVE_NETWORK") != "1",
    reason="live registry check is opt-in (SCITEX_CLEW_LIVE_NETWORK=1)",
)
@pytest.mark.parametrize(
    "doi", ["10.1002/epi.70076", "10.1002/epi.70110", "10.1371/journal.pbio.3003982"]
)
def test_live_recent_doi_resolves_online(doi):
    # Arrange
    chain = ChainResolver([CrossrefResolver(), PubMedResolver()])
    # Act
    record = chain.lookup(doi)
    # Assert
    assert (record["doi"].lower(), record["resolver_kind"]) == (doi, "online")


# EOF
