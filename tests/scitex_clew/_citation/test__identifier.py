#!/usr/bin/env python3
"""An entry with an arXiv identifier and no ``doi`` field is still looked up.

arXiv's own citation export writes ``eprint`` + ``archivePrefix = {arXiv}``
and no ``doi``; the check used to call such an entry ``no_doi`` (nothing to
look up) although arXiv registers ``10.48550/arXiv.<id>`` for every paper.
Synthetic identifiers and a JSON snapshot resolver: no network, no benchmark
data. Per PA-307 §3: AAA + one assertion per test.
"""

from __future__ import annotations

import json

import pytest
from scitex_clew._citation import SnapshotResolver, check_citations
from scitex_clew._citation._identifier import arxiv_doi, entry_doi

BIB = r"""
@misc{eprint2101,
  author = {Doe, Jane and Roe, Rich},
  title = {A {Synthetic} Preprint About Widgets},
  year = {2021}, eprint = {2101.00001}, archivePrefix = {arXiv},
}
@misc{nothing2020, author = {Doe, Jane}, title = {A report without an identifier}, year = {2020}}
"""

SNAPSHOT = {
    "10.48550/arxiv.2101.00001": {
        "title": "A Synthetic Preprint About Widgets",
        "authors": ["Jane Doe", "Rich Roe"],
        "year": 2021,
    }
}


@pytest.fixture
def bib(tmp_path):
    path = tmp_path / "refs.bib"
    path.write_text(BIB, encoding="utf-8")
    return path


@pytest.fixture
def resolver(tmp_path):
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(SNAPSHOT), encoding="utf-8")
    return SnapshotResolver(path)


class TestArxivDoi:
    @pytest.mark.parametrize(
        "fields",
        [
            {"eprint": "2101.00001", "archiveprefix": "arXiv"},
            {"eprint": "2101.00001"},
            {"eprint": "arXiv:2101.00001v3", "eprinttype": "arxiv"},
            {"url": "https://arxiv.org/abs/2101.00001v2"},
            {"url": "https://arxiv.org/pdf/2101.00001"},
            {"journal": "arXiv preprint arXiv:2101.00001"},
        ],
    )
    def test_new_style_identifier_becomes_its_doi(self, fields):
        # Arrange
        # Act
        doi = arxiv_doi(fields)
        # Assert
        assert doi == "10.48550/arxiv.2101.00001"

    def test_old_style_identifier_becomes_its_doi(self):
        # Arrange
        fields = {"eprint": "hep-th/9901001v1", "archiveprefix": "arXiv"}
        # Act
        doi = arxiv_doi(fields)
        # Assert
        assert doi == "10.48550/arxiv.hep-th/9901001"

    def test_eprint_of_another_archive_is_not_arxiv(self):
        # Arrange
        fields = {"eprint": "2101.00001", "archiveprefix": "HAL"}
        # Act
        doi = arxiv_doi(fields)
        # Assert
        assert doi is None

    def test_non_arxiv_url_names_nothing(self):
        # Arrange
        fields = {"url": "https://example.org/reports/2101.00001"}
        # Act
        doi = arxiv_doi(fields)
        # Assert
        assert doi is None

    def test_doi_field_wins_over_arxiv_identifier(self):
        # Arrange
        fields = {"doi": "10.9999/Journal.X", "eprint": "2101.00001"}
        # Act
        doi = entry_doi(fields)
        # Assert
        assert doi == "10.9999/journal.x"


class TestArxivEntryIsLookedUp:
    def test_eprint_entry_is_checked_against_its_arxiv_doi(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["eprint2101"], [bib], resolver)[0]
        # Assert
        assert check.outcome == "matched"

    def test_eprint_entry_records_the_doi_it_was_looked_up_by(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["eprint2101"], [bib], resolver)[0]
        # Assert
        assert check.doi == "10.48550/arxiv.2101.00001"

    def test_entry_without_any_identifier_stays_no_doi(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["nothing2020"], [bib], resolver)[0]
        # Assert
        assert check.outcome == "no_doi"


# EOF
