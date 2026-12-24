#!/usr/bin/env python3
"""A real reference with no DOI, verified by hand (``manually_verified``).

A conference paper missing from Crossref, a book or a report has no DOI to
look up. The author vouches for it in the bib entry with a required reason;
the check shows it as a declared EXCEPTION (outcome ``manual``, the reader's
exception state), never as verified or resolved, and invents no metadata. A
DOI, when present, is always looked up.

Per PA-306 §3 (no mocks): real snapshot resolver, real store (tests/conftest.py
gives each test its own PostgreSQL schema). Per PA-307 §3: AAA + one assertion.
"""

from __future__ import annotations

import os

import pytest
import scitex_clew as clew
from click.testing import CliRunner
from scitex_clew._citation import (
    SnapshotResolver,
    check_citations,
    verify_all_citations,
    verify_citations,
)
from scitex_clew._citation._api import format_verify_map

REASON = "Checked against the proceedings table of contents"

BIB = rf"""
@inproceedings{{workshop2019,
  author = {{Doe, Jane}},
  title = {{A Workshop Paper Crossref Does Not Hold}},
  booktitle = {{Proceedings of a Workshop}}, year = {{2019}},
  manually_verified = {{{REASON}}},
}}
@inproceedings{{empty2019,
  author = {{Doe, Jane}}, title = {{No Reason Given}}, year = {{2019}},
  manually_verified = {{ }},
}}
@misc{{plain2020, author = {{Roe, Rich}}, title = {{No DOI, no flag}}, year = {{2020}}}}
@article{{doi2013,
  author = {{Kucsko, G.}}, title = {{Nanometre-scale thermometry in a living cell}},
  year = {{2013}}, doi = {{10.9999/not-in-the-snapshot}},
  manually_verified = {{I am sure}},
}}
"""


@pytest.fixture
def bib(tmp_path):
    path = tmp_path / "refs.bib"
    path.write_text(BIB, encoding="utf-8")
    return path


@pytest.fixture
def resolver(tmp_path):
    path = tmp_path / "snapshot.json"
    path.write_text("{}", encoding="utf-8")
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


class TestManualCheck:
    def test_flagged_entry_without_doi_is_manual(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["workshop2019"], [bib], resolver)[0]
        # Assert
        assert check.outcome == "manual"

    def test_manual_entry_is_a_declared_exception_not_verified(self, bib, resolver):
        """Only a lookup verifies; an author's hand-written note is the same
        kind of thing as a hand-declared analysis step: an exception."""
        # Arrange
        # Act
        check = check_citations(["workshop2019"], [bib], resolver)[0]
        # Assert
        assert check.group == "exception"

    def test_manual_reason_is_shown(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["workshop2019"], [bib], resolver)[0]
        # Assert
        assert REASON in check.reason

    def test_manual_entry_is_not_called_resolved(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["workshop2019"], [bib], resolver)[0]
        # Assert
        assert check.checked is False

    def test_manual_entry_gets_no_invented_source(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["workshop2019"], [bib], resolver)[0]
        # Assert
        assert check.source is None

    def test_flag_without_reason_stays_no_doi(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["empty2019"], [bib], resolver)[0]
        # Assert
        assert check.outcome == "no_doi"

    def test_entry_without_flag_stays_no_doi(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["plain2020"], [bib], resolver)[0]
        # Assert
        assert check.outcome == "no_doi"

    def test_doi_is_looked_up_even_when_flagged(self, bib, resolver):
        # Arrange
        # Act
        check = check_citations(["doi2013"], [bib], resolver)[0]
        # Assert
        assert check.outcome == "unresolved"


class TestManualGate:
    def test_registered_manual_citation_passes_the_gate(self, bib, resolver):
        # Arrange
        clew.register_citations(["workshop2019"], [bib], resolver=resolver)
        # Act
        result = verify_all_citations(["workshop2019"])
        # Assert
        assert result.ok

    def test_unflagged_citation_without_doi_still_fails_the_gate(self, bib, resolver):
        # Arrange
        clew.register_citations(["plain2020"], [bib], resolver=resolver)
        # Act
        result = verify_all_citations(["plain2020"])
        # Assert
        assert not result.ok

    def test_verify_output_says_it_is_an_exception(self, bib, resolver):
        # Arrange
        clew.register_citations(["workshop2019"], [bib], resolver=resolver)
        # Act
        text = format_verify_map(verify_citations(["workshop2019"]))
        # Assert
        assert "workshop2019: exception: verified by hand" in text

    def test_verify_citations_cli_exits_zero(self, bib, resolver):
        # Arrange
        from scitex_clew._cli._main import main

        clew.register_citations(["workshop2019"], [bib], resolver=resolver)
        # Act
        out = CliRunner().invoke(
            main, ["verify-citations", "--bib", str(bib), "--keys", "workshop2019"]
        )
        # Assert
        assert out.exit_code == 0, out.output


# EOF
