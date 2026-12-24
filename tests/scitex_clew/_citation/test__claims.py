#!/usr/bin/env python3
"""Citation claims: the entry, its DOI resolution, and how readers see them.

A citation is its own kind of claim; its source is the cited work. The check
(:mod:`scitex_clew._citation._check`) records the bib entry (file + hash) and
whether the DOI resolves and the record matches. The fixtures are a tiny bib
(a resolvable DOI, an entry with no DOI, a mismatched one) and a JSON DOI
snapshot standing in for an offline corpus -- no network, no benchmark data.

Per PA-306 §3 (no mocks): real resolvers (the snapshot one) and the real store
(tests/conftest.py gives each test its own PostgreSQL schema). Per PA-307 §3:
AAA markers + one assertion per test.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import scitex_clew as clew
from scitex_clew._citation import (
    ChainResolver,
    ResolverUnavailable,
    SnapshotResolver,
    check_citations,
    default_resolver,
)
from scitex_clew._citation._check import entry_sha256, iter_bib_entries, plain_text
from scitex_clew._claim._legend import CITATION_MEANINGS, citation_summary_text

BIB = r"""
@article{good2013,
  author = {Kucsko, G. and Maurer, P. C. and Yao, N. Y.},
  title = {Nanometre-scale thermometry in a living cell},
  journal = {Nature}, year = 2013,
  doi = {10.1038/nature12373},
}
@misc{nodoi2020, author = "Doe, Jane", title = {A report without an identifier}, year = {2020}}
@article{wrong2013,
  author = {Smith, John},
  title = {{An entirely different title about M\"{u}ller}},
  year = {2013}, doi = {https://doi.org/10.1038/NATURE12373}
}
@article{ghost2019,
  author = {Nobody, A.}, title = {A paper whose DOI resolves nowhere}, year = {2019},
  doi = {10.9999/does-not-exist}
}
"""

SNAPSHOT = {
    "10.1038/nature12373": {
        "title": "Nanometre-scale thermometry in a living cell",
        "authors": ["G. Kucsko", "P. C. Maurer", "N. Y. Yao"],
        "year": 2013,
        "journal": "Nature",
    }
}


@pytest.fixture
def bib(tmp_path):
    path = tmp_path / "refs.bib"
    path.write_text(BIB, encoding="utf-8")
    return path


@pytest.fixture
def resolver(tmp_path):
    path = tmp_path / "doi-snapshot.json"
    path.write_text(json.dumps(SNAPSHOT), encoding="utf-8")
    return SnapshotResolver(path)


@pytest.fixture(autouse=True)
def _no_auto_export():
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    yield
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _by_key(checks):
    return {c.cite_key: c for c in checks}


# --- BibTeX + text ---------------------------------------------------------------


class TestBibParsing:
    def test_reads_every_entry_key(self):
        # Arrange
        # Act
        keys = [key for key, _, _ in iter_bib_entries(BIB)]
        # Assert
        assert keys == ["good2013", "nodoi2020", "wrong2013", "ghost2019"]

    def test_entry_hash_ignores_reformatting(self):
        # Arrange
        a = {"title": "A  title", "year": "2020"}
        b = {"year": "2020", "title": "A title"}
        # Act
        same = entry_sha256("article", a) == entry_sha256("ARTICLE", b)
        # Assert
        assert same

    def test_entry_hash_changes_with_a_field(self):
        # Arrange
        # Act
        differs = entry_sha256("article", {"year": "2020"}) != entry_sha256(
            "article", {"year": "2021"}
        )
        # Assert
        assert differs

    def test_latex_accents_become_unicode(self):
        # Arrange
        # Act
        text = plain_text(r"M\"{u}ller and {\'E}mile")
        # Assert
        assert text == "Müller and Émile"


# --- the check ---------------------------------------------------------------------


class TestCheck:
    def test_resolvable_doi_with_matching_record_is_verified(self, bib, resolver):
        # Arrange
        # Act
        check = _by_key(check_citations(["good2013"], [bib], resolver))["good2013"]
        # Assert
        assert (check.outcome, check.group) == ("matched", "verified")

    def test_verified_records_each_field_matched(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["good2013"], [bib], resolver)[0]
        # Assert
        assert {k: v["match"] for k, v in check.fields.items()} == {
            "title": True,
            "authors": True,
            "year": True,
        }

    def test_entry_without_doi_is_suspect(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["nodoi2020"], [bib], resolver)[0]
        # Assert
        assert (check.outcome, check.group) == ("no_doi", "suspect")

    def test_mismatched_record_is_failed(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["wrong2013"], [bib], resolver)[0]
        # Assert
        assert (check.outcome, check.group) == ("mismatch", "failed")

    def test_mismatch_names_the_differing_fields(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["wrong2013"], [bib], resolver)[0]
        # Assert
        assert [k for k, v in check.fields.items() if v["match"] is False] == [
            "title",
            "authors",
        ]

    def test_doi_that_does_not_resolve_is_failed(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["ghost2019"], [bib], resolver)[0]
        # Assert
        assert (check.outcome, check.group) == ("unresolved", "failed")

    def test_key_without_entry_is_failed(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["absent"], [bib], resolver)[0]
        # Assert
        assert (check.outcome, check.group) == ("missing", "failed")

    def test_no_resolver_is_suspect_not_failed(self, bib):
        # Arrange
        # Act
        check = check_citations(["good2013"], [bib], None)[0]
        # Assert
        assert (check.outcome, check.group) == ("unchecked", "suspect")

    def test_records_entry_file_and_hash(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["good2013"], [bib], resolver)[0]
        # Assert
        assert (check.bib_file, len(check.bib_entry_sha256)) == (str(bib.resolve()), 64)

    def test_year_off_by_one_still_matches(self, tmp_path, resolver):
        # Arrange
        path = tmp_path / "late.bib"
        path.write_text(
            "@article{late, author={Kucsko, G.}, year={2014}, doi={10.1038/nature12373},"
            " title={Nanometre-scale thermometry in a living cell}}",
            encoding="utf-8",
        )
        # Act
        check = check_citations(["late"], [path], resolver)[0]
        # Assert
        assert check.outcome == "matched"

    def test_reference_is_formatted_plain_text(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["good2013"], [bib], resolver)[0]
        # Assert
        assert check.reference == (
            "Kucsko, G., Maurer, P. C., Yao, N. Y. (2013). "
            "Nanometre-scale thermometry in a living cell. Nature."
        )


# --- resolvers ----------------------------------------------------------------------


class _Unavailable:
    name = "down"

    def lookup(self, doi):
        raise ResolverUnavailable("server down")


class TestResolvers:
    def test_chain_falls_through_an_unavailable_resolver(self, resolver):
        # Arrange
        chain = ChainResolver([_Unavailable(), resolver])
        # Act
        record = chain.lookup("10.1038/nature12373")
        # Assert
        assert record["resolver"] == resolver.name

    def test_chain_with_no_answering_resolver_is_unavailable(self):
        # Arrange
        chain = ChainResolver([_Unavailable()])
        # Act
        # Assert
        with pytest.raises(ResolverUnavailable):
            chain.lookup("10.1038/nature12373")

    def test_unavailable_resolver_makes_the_check_unchecked(self, bib):
        # Arrange
        # Act
        check = check_citations(["good2013"], [bib], ChainResolver([_Unavailable()]))[0]
        # Assert
        assert check.outcome == "unchecked"

    def test_setting_off_means_no_resolver(self):
        # Arrange
        # Act
        chosen = default_resolver("off")
        # Assert
        assert chosen is None

    def test_setting_a_json_path_uses_the_snapshot(self, tmp_path):
        # Arrange
        path = tmp_path / "s.json"
        path.write_text("{}", encoding="utf-8")
        # Act
        chosen = default_resolver(str(path))
        # Assert
        assert isinstance(chosen, SnapshotResolver)


# --- wording (one source: _legend) --------------------------------------------------


class TestWording:
    def test_summary_line_counts_checked_citations(self):
        # Arrange
        # Act
        text = citation_summary_text(12, 10)
        # Assert
        assert text == "12 citations, 10 checked against their source"

    def test_summary_line_names_failures(self):
        # Arrange
        # Act
        text = citation_summary_text(3, 2, 1)
        # Assert
        assert text == "3 citations, 2 checked against their source; 1 failed"

    def test_summary_line_singular(self):
        # Arrange
        # Act
        text = citation_summary_text(1, 1)
        # Assert
        assert text.startswith("1 citation,")

    def test_four_citation_states_are_explained(self):
        # Arrange
        # Act
        states = sorted(CITATION_MEANINGS)
        # Assert
        assert states == ["exception", "failed", "suspect", "verified"]


# --- registered citation claims (real store) ---------------------------------------


def _register(bib, resolver, keys=("good2013", "nodoi2020", "wrong2013"), tex=None):
    return clew.register_citations(
        list(keys),
        [bib],
        manuscript_file=str(tex or bib.with_suffix(".tex")),
        resolver=resolver,
    )


def _citations_json(tmp_path):
    out = clew.export_claims_json(path=tmp_path / "claims.json", read_only=False)
    return json.loads(out.read_text())


class TestRegisteredCitationClaims:
    def test_claims_json_lists_citations_apart_from_claims(
        self, bib, resolver, tmp_path
    ):
        # Arrange
        _register(bib, resolver)
        # Act
        payload = _citations_json(tmp_path)
        # Assert
        assert (payload["claims_count"], payload["citations_count"]) == (0, 3)

    def test_citation_entries_have_kind_citation(self, bib, resolver, tmp_path):
        # Arrange
        _register(bib, resolver)
        # Act
        kinds = {e["claim_type"] for e in _citations_json(tmp_path)["citations"]}
        # Assert
        assert kinds == {"citation"}

    def test_citation_states_follow_the_check(self, bib, resolver, tmp_path):
        # Arrange
        _register(bib, resolver)
        # Act
        states = {
            e["cite_key"]: e["status"] for e in _citations_json(tmp_path)["citations"]
        }
        # Assert
        assert states == {
            "good2013": "verified",
            "nodoi2020": "suspect",
            "wrong2013": "failed",
        }

    def test_citation_counts_are_their_own(self, bib, resolver, tmp_path):
        # Arrange
        _register(bib, resolver)
        # Act
        counts = _citations_json(tmp_path)["attestation"]["citation_counts"]
        # Assert
        assert {
            k: counts[k] for k in ("total", "verified", "suspect", "failed", "checked")
        } == {
            "total": 3,
            "verified": 1,
            "suspect": 1,
            "failed": 1,
            "checked": 2,
        }

    def test_entry_carries_the_field_by_field_match(self, bib, resolver, tmp_path):
        # Arrange
        _register(bib, resolver)
        # Act
        entry = next(
            e
            for e in _citations_json(tmp_path)["citations"]
            if e["cite_key"] == "good2013"
        )
        # Assert
        assert entry["check"]["fields"]["title"]["match"] is True

    def test_entry_links_to_the_doi(self, bib, resolver, tmp_path):
        # Arrange
        _register(bib, resolver)
        # Act
        entry = next(
            e
            for e in _citations_json(tmp_path)["citations"]
            if e["cite_key"] == "good2013"
        )
        # Assert
        assert entry["link"] == "https://doi.org/10.1038/nature12373"

    def test_removed_entry_fails(self, bib, resolver, tmp_path):
        # Arrange
        _register(bib, resolver, keys=("good2013",))
        bib.write_text(
            BIB.replace("@article{good2013", "@article{renamed2013"), encoding="utf-8"
        )
        # Act
        entry = _citations_json(tmp_path)["citations"][0]
        # Assert
        assert (entry["status"], entry["outcome"]) == ("failed", "missing")

    def test_edited_entry_fails_until_checked_again(self, bib, resolver, tmp_path):
        # Arrange
        _register(bib, resolver, keys=("good2013",))
        bib.write_text(BIB.replace("year = 2013", "year = 1999"), encoding="utf-8")
        # Act
        entry = _citations_json(tmp_path)["citations"][0]
        # Assert
        assert entry["outcome"] == "changed"

    def test_key_no_longer_cited_is_withdrawn(self, bib, resolver, tmp_path):
        # Arrange
        _register(bib, resolver)
        _register(bib, resolver, keys=("good2013",))
        # Act
        keys = [e["cite_key"] for e in _citations_json(tmp_path)["citations"]]
        # Assert
        assert keys == ["good2013"]

    def test_withdrawn_key_comes_back_when_cited_again(self, bib, resolver, tmp_path):
        # Arrange
        _register(bib, resolver)
        _register(bib, resolver, keys=("good2013",))
        _register(bib, resolver)
        # Act
        count = _citations_json(tmp_path)["citations_count"]
        # Assert
        assert count == 3

    @pytest.mark.parametrize(
        "left, expected",
        [(("paper.tex",), ["good2013"]), ((), [])],
        ids=["still cited in the main text", "cited nowhere"],
    )
    def test_key_stays_while_another_document_cites_it(
        self, bib, resolver, tmp_path, left, expected
    ):
        # Arrange
        paper, supplement = tmp_path / "paper.tex", tmp_path / "supplement.tex"
        paper.write_text("x")
        supplement.write_text("x")
        for document in (paper, supplement):
            clew.register_citations(
                ["good2013"], [bib], manuscript_file=str(document), resolver=resolver
            )
        # Act
        for name in {"paper.tex", "supplement.tex"} - set(left):
            clew.register_citations(
                [], [bib], manuscript_file=str(tmp_path / name), resolver=resolver
            )
        keys = [e["cite_key"] for e in _citations_json(tmp_path)["citations"]]
        # Assert
        assert keys == expected

    def test_deleted_document_no_longer_keeps_a_key(self, bib, resolver, tmp_path):
        # Arrange
        paper, supplement = tmp_path / "paper.tex", tmp_path / "supplement.tex"
        paper.write_text("x")
        supplement.write_text("x")
        for document in (paper, supplement):
            clew.register_citations(
                ["good2013"], [bib], manuscript_file=str(document), resolver=resolver
            )
        supplement.unlink()
        # Act
        clew.register_citations(
            [], [bib], manuscript_file=str(paper), resolver=resolver
        )
        # Assert
        assert _citations_json(tmp_path)["citations"] == []

    def test_compiler_gate_reads_the_check(self, bib, resolver):
        # Arrange
        _register(bib, resolver)
        # Act
        verdicts = clew.verify_citations(["good2013", "nodoi2020", "wrong2013"])
        # Assert
        assert {k: v["status"] for k, v in verdicts.items()} == {
            "good2013": "verified",
            "nodoi2020": "unverified",
            "wrong2013": "stub",
        }

    def test_manuscript_feed_counts_citations_apart(self, bib, resolver, tmp_path):
        # Arrange
        _register(bib, resolver)
        # Act
        out = clew.export_manuscript_claims(
            path=tmp_path / "unified.json", read_only=False
        )
        attestation = json.loads(out.read_text())["attestation"]
        # Assert
        assert (
            attestation["counts"]["total"],
            attestation["citation_counts"]["text"],
        ) == (
            0,
            "3 citations, 2 checked against their source; 1 failed",
        )

    def test_legacy_citation_counts_keys_still_present(self, bib, resolver, tmp_path):
        # Arrange
        _register(bib, resolver)
        # Act
        out = clew.export_manuscript_claims(
            path=tmp_path / "unified.json", read_only=False
        )
        counts = json.loads(out.read_text())["attestation"]["citation_counts"]
        # Assert
        assert {"total", "verified", "suspect", "failed", "unverified"} <= set(counts)

    def test_each_key_records_where_it_is_first_cited(self, bib, resolver, tmp_path):
        # Arrange
        intro = tmp_path / "intro.tex"
        clew.register_citations(
            [{"key": "good2013", "file": str(intro), "line_number": 7}],
            [bib],
            manuscript_file=str(tmp_path / "paper.tex"),
            resolver=resolver,
        )
        # Act
        entry = _citations_json(tmp_path)["citations"][0]
        # Assert
        assert (Path(entry["file_path"]).name, entry["line_number"]) == ("intro.tex", 7)

    def test_rendered_tex_carries_the_citation_line(self, bib, resolver, tmp_path):
        # Arrange
        _register(bib, resolver)
        # Act
        out = clew.export_manuscript_tex(path=tmp_path / "clew_rendered.tex", verify=False)
        # Assert
        assert (
            "\\def\\clewCitationSummary{3 citations, 2 checked against their source; 1 failed}"
            in Path(out).read_text(encoding="utf-8")
        )


# EOF
