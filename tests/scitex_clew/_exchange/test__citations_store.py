"""Citations from the real citation store: exported into the bundle, never
looked up again by plain ``clew verify``.

A fresh project (its own store scope) registers three citations through the
real :func:`register_citations` with a real in-process resolver. Lookups are
observed at a real DOI registry: a DataCite-API server on the loopback
interface that records every request -- the resolver clew is configured with
(``SCITEX_CLEW_CITATION_RESOLVER=datacite``) asks it over HTTP. No external
network, no mocks. AAA markers, one assertion per test.
"""

from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from click.testing import CliRunner
from scitex_clew._citation import _resolve
from scitex_clew._cli._main import main
from scitex_clew._db._paths import project_root
from scitex_clew._exchange import build_bundle, schema_errors
from scitex_clew._exchange._citations import recheck_citations

from ._citation_support import GOOD, Registry

# The claim's source has no recording run; that is not what is tested here.
pytestmark = pytest.mark.filterwarnings("ignore:clew.add_claim:RuntimeWarning")

BIB = r"""
@article{good2013,
  author = {Kucsko, G. and Maurer, P. C.},
  title = {Nanometre-scale thermometry in a living cell},
  journal = {Nature}, year = 2013, doi = {10.1038/nature12373},
}
@book{handbook1999, author = {Doe, Jane}, title = {A handbook}, year = {1999},
  manually_verified = {Checked against the publisher's catalogue page}}
@misc{report2020, author = {Roe, R.}, title = {A report}, year = {2020}}
"""


def _datacite_document(record: dict) -> bytes:
    """``record`` as the DataCite REST API's ``/dois/<doi>`` answer."""
    creators = [{"name": name} for name in record["authors"]]
    attributes = {"doi": record["doi"], "titles": [{"title": record["title"]}],
                  "creators": creators, "publicationYear": record["year"],
                  "container": {"title": record["journal"]}}  # fmt: skip
    payload = {"data": {"id": record["doi"], "attributes": attributes}}
    return json.dumps(payload).encode("utf-8")


@pytest.fixture
def registry_server():
    """A loopback DataCite-API registry holding GOOD; yields the request log."""
    requests: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            if self.path == f"/dois/{GOOD['doi']}":
                body, status = _datacite_document(GOOD), 200
            else:
                body, status = b"{}", 404
            self.send_response(status)
            self.send_header("Content-Type", "application/vnd.api+json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    names = (_resolve.RESOLVER_ENV, _resolve.DATACITE_API_ENV)
    previous = {name: os.environ.get(name) for name in names}
    os.environ[_resolve.RESOLVER_ENV] = "datacite"
    os.environ[_resolve.DATACITE_API_ENV] = f"http://127.0.0.1:{server.server_port}"
    try:
        yield requests
    finally:
        server.shutdown()
        server.server_close()
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


@pytest.fixture
def cited(tmp_path):
    """A project with one value claim and three registered citations; cwd is
    its root meanwhile."""
    import scitex_clew as clew
    from scitex_clew._citation import register_citations

    root = (tmp_path / "cited").resolve()
    (root / ".git").mkdir(parents=True)
    (root / "refs.bib").write_text(BIB, encoding="utf-8")
    (root / "paper.tex").write_text("n = 3 \\cite{good2013}\n", encoding="utf-8")
    (root / "results.json").write_text('{"n": 3}\n', encoding="utf-8")
    previous_cwd, previous_export = (
        os.getcwd(),
        os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS"),
    )
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    os.chdir(root)
    try:
        with project_root(root):
            register_citations(["good2013", "handbook1999", "report2020"],
                               [root / "refs.bib"], manuscript_file=str(root / "paper.tex"),
                               resolver=Registry([GOOD]))  # fmt: skip
        clew.add_claim(project_root=str(root), file_path="paper.tex", claim_type="value",
                       line_number=1, claim_id="n_rows", claim_value="n = 3",
                       source_file=str(root / "results.json"), value=3,
                       source_keys={".": {"pointer": "/n"}})  # fmt: skip
        yield root
    finally:
        os.chdir(previous_cwd)
        if previous_export is None:
            os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
        else:
            os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = previous_export


@pytest.fixture
def bundle(cited):
    with project_root(cited):
        return build_bundle(cited)


def test_export_carries_the_cited_references(bundle):
    # Arrange
    citations = bundle["citations"]
    # Act
    got = [(c["cite_key"], c["doi"], c["outcome"], c["group"]) for c in citations]
    # Assert
    assert got == [
        ("good2013", "10.1038/nature12373", "matched", "verified"),
        ("handbook1999", None, "manual", "exception"),
        ("report2020", None, "no_doi", "suspect"),
    ]


def test_export_names_when_and_by_whom_it_was_checked(bundle):
    # Arrange
    good = bundle["citations"][0]
    # Act
    got = (good["resolver"], bool(good["checked_at"]), good["source"]["title"])
    # Assert
    assert got == ("test-registry", True, GOOD["title"])


def test_exported_bundle_validates_against_1_1_0(bundle):
    # Arrange
    version = bundle["schema_version"]
    # Act
    errors = schema_errors(bundle, "evidence-bundle")
    # Assert
    assert (version, errors) == ("1.1.0", [])


def test_clew_verify_makes_no_lookups(cited, registry_server):
    # Arrange
    runner = CliRunner()
    # Act
    for args in (["verify"], ["verify", "--strict"], ["--json", "verify"],
                 ["verify-citations", "--bib", "refs.bib", "--format", "json"]):  # fmt: skip
        runner.invoke(main, args)
    # Assert
    assert registry_server == []


def test_clew_verify_does_check_the_claim(cited, registry_server):
    # Arrange -- the no-lookup test above is about a verify that ran a check
    runner = CliRunner()
    # Act
    output = runner.invoke(main, ["--json", "verify"]).output
    # Assert
    assert '"n_rows"' in output, output


def test_verify_citations_does_read_the_ledger(cited, registry_server):
    # Arrange -- ... and a citation gate that saw the registered citations
    runner = CliRunner()
    args = ["verify-citations", "--bib", "refs.bib", "--format", "json"]
    # Act
    payload = json.loads(runner.invoke(main, args).output)
    # Assert
    assert payload["citations"]["good2013"]["status"] == "verified", payload


def test_recheck_with_the_configured_resolver_does_look_up(bundle, registry_server):
    # Arrange -- positive control: the registry does see a re-check's lookup
    citations = bundle["citations"]
    # Act
    states = [c["state"] for c in recheck_citations(citations)["citations"]]
    # Assert: the registry is a web service, so the DOI is present ONLINE
    assert (states, registry_server) == (
        ["present_online", "exception", "no_doi"], [f"/dois/{GOOD['doi']}"])  # fmt: skip


# EOF
