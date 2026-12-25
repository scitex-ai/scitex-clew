#!/usr/bin/env python3
"""A right entry "Title: Subtitle" against a record that has only the title.

Crossref keeps the subtitle in a field of its own. A local copy of Crossref
that lacks this field made a right entry read "the record differs (title)".
The first entry below is real (DOI 10.1145/1882471.1882479); the others are
invented. Real resolvers, no mocks: a JSON snapshot, and an importable package
with ``get(doi)`` as crossref-local has.
"""

from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import pytest
from scitex_clew._citation import SnapshotResolver, check_citations
from scitex_clew._citation._resolve import PackageResolver, _record

DOI = "10.1145/1882471.1882479"
REAL = {
    "title": "Apples-to-apples in cross-validation studies",
    "authors": ["Forman, George"],
    "year": 2010,
}
REAL_SUBTITLE = "pitfalls in classifier performance measurement"
REAL_ENTRY = f"{REAL['title']}: {REAL_SUBTITLE}"


def _bib(path, title, author="Forman, George", year="2010"):
    path.write_text(
        f"@article{{key,\n author = {{{author}}},\n title = {{{title}}},\n"
        f" year = {{{year}}},\n doi = {{{DOI}}},\n}}\n",
        encoding="utf-8",
    )
    return path


@pytest.fixture
def check(tmp_path):
    """Check one entry against one record."""

    def _check(title, record, **entry):
        snapshot = tmp_path / "snapshot.json"
        snapshot.write_text(json.dumps({DOI: record}))
        bib = _bib(tmp_path / "refs.bib", title, **entry)
        return check_citations(["key"], [bib], SnapshotResolver(snapshot))[0]

    return _check


class TestRecordWithoutASubtitle:
    def test_the_right_entry_matches(self, check):
        # Arrange
        title = REAL_ENTRY
        # Act
        result = check(title, REAL)
        # Assert
        assert result.outcome == "matched"

    def test_the_stored_comparison_says_the_subtitle_is_not_confirmed(self, check):
        # Arrange
        title = REAL_ENTRY
        # Act
        result = check(title, REAL)
        # Assert
        assert "subtitle not confirmed" in result.fields["title"].get("note", "")

    def test_the_reason_says_so_too(self, check):
        # Arrange
        title = REAL_ENTRY
        # Act
        result = check(title, REAL)
        # Assert
        assert "subtitle not confirmed" in result.reason

    def test_a_short_subtitle_is_not_called_confirmed_either(self, check):
        # Arrange: matched before too, by the share of the title it covers
        title = f"{REAL['title']}: pitfalls"
        # Act
        result = check(title, REAL)
        # Assert
        assert "subtitle not confirmed" in result.fields["title"].get("note", "")

    def test_an_entry_without_a_subtitle_gets_no_note(self, check):
        # Arrange
        title = REAL["title"]
        # Act
        result = check(title, REAL)
        # Assert
        assert (result.outcome, "note" in result.fields["title"]) == ("matched", False)

    @pytest.mark.parametrize("dash", [" - ", " -- ", " --- ", "---", " – ", " — ", "—"])
    def test_a_dash_can_stand_for_the_colon(self, check, dash):
        # Arrange
        title = REAL_ENTRY.replace(": ", dash)
        # Act
        result = check(title, REAL)
        # Assert
        assert result.outcome == "matched"

    def test_braces_and_accents_are_read_as_in_every_title(self, check):
        # Arrange
        record = {**REAL, "title": "Über Müller cells in the EEG"}
        title = (
            r"{\"U}ber {M\"{u}ller} cells in the {EEG}: "
            "a long account of what they do there"
        )
        # Act
        result = check(title, record)
        # Assert
        assert result.outcome == "matched"

    def test_a_main_title_with_a_colon_of_its_own_matches(self, check):
        # Arrange
        record = {**REAL, "title": "Sleep: a review"}
        title = "Sleep: a review: what twenty years of recordings have shown so far"
        # Act
        result = check(title, record)
        # Assert
        assert result.outcome == "matched"

    def test_a_title_of_one_word_that_names_the_work_is_enough(self, check):
        # Arrange: the name of a tool, not a heading
        title = "Sleepstager: scoring overnight recordings of small animals"
        # Act
        result = check(title, {**REAL, "title": "Sleepstager"})
        # Assert
        assert result.outcome == "matched"


class TestWhatStaysAMismatch:
    @pytest.mark.parametrize(
        "other",
        [{"author": "Doe, Jane"}, {"year": "2003"}],
        ids=["other author", "other year"],
    )
    def test_the_main_title_alone_is_not_enough(self, check, other):
        # Arrange
        title = REAL_ENTRY
        # Act
        result = check(title, REAL, **other)
        # Assert
        assert (result.outcome, result.fields["title"]["match"]) == ("mismatch", False)

    @pytest.mark.parametrize("missing", ["authors", "year"])
    def test_a_record_without_author_or_year_is_not_enough(self, check, missing):
        # Arrange
        record = {k: v for k, v in REAL.items() if k != missing}
        # Act
        result = check(REAL_ENTRY, record)
        # Assert
        assert result.outcome == "mismatch"

    def test_another_subtitle_in_the_record_differs(self, check):
        # Arrange
        record = {**REAL, "subtitle": "a survey of tools for orchards and gardens"}
        # Act
        result = check(REAL_ENTRY, record)
        # Assert
        assert result.outcome == "mismatch"

    def test_the_main_title_has_to_be_the_whole_title_of_the_record(self, check):
        # Arrange
        record = {**REAL, "title": "Apples-to-apples in cross-validation"}
        # Act
        result = check(REAL_ENTRY, record)
        # Assert
        assert result.outcome == "mismatch"

    @pytest.mark.parametrize("heading", ["Introduction", "Editorial", "Reply"])
    def test_a_heading_that_every_volume_has_is_no_title(self, check, heading):
        # Arrange: one author can write several of these in one year
        title = f"{heading}: new methods for the study of sleep in small animals"
        # Act
        result = check(title, {**REAL, "title": heading})
        # Assert
        assert result.outcome == "mismatch"


class TestTheSubtitleOfALocalCopy:
    @pytest.mark.parametrize("value", ["pitfalls", ["pitfalls"], ["", "pitfalls"]])
    @pytest.mark.parametrize("kind", [dict, SimpleNamespace])
    def test_it_is_read_from_a_key_or_an_attribute(self, kind, value):
        # Arrange
        work = kind(title="T", authors=[], year=2010, subtitle=value)
        # Act
        record = _record(work)
        # Assert
        assert record.get("subtitle") == "pitfalls"

    @pytest.mark.parametrize("value", [None, "", []])
    def test_an_empty_one_is_no_subtitle(self, value):
        # Arrange
        work = SimpleNamespace(title="T", authors=[], year=2010, subtitle=value)
        # Act
        record = _record(work)
        # Assert
        assert "subtitle" not in record

    def test_the_subtitle_of_a_package_is_compared(self, tmp_path):
        # Arrange: a package with get(doi) whose works have a subtitle
        (tmp_path / "corpus_with_subtitles.py").write_text(
            "from types import SimpleNamespace\n\n"
            "def get(doi):\n"
            f"    return SimpleNamespace(doi=doi, subtitle={REAL_SUBTITLE!r}, **{REAL!r})\n"
        )
        bib = _bib(tmp_path / "refs.bib", REAL_ENTRY)
        sys.path.insert(0, str(tmp_path))
        try:
            resolver = PackageResolver("corpus-with-subtitles")
        finally:
            sys.path.remove(str(tmp_path))
        # Act
        result = check_citations(["key"], [bib], resolver)[0]
        # Assert
        assert (result.outcome, "note" in result.fields["title"]) == ("matched", False)


# EOF
