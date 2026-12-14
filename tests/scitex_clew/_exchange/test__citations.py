"""Re-checking a bundle's cited references at rerun: is each work STILL there?

Real in-process resolvers (``_citation_support``), no network, no mocks. The
bundle's citations were exported while every record was in the registry; by
rerun time one record was removed, one edited and one moved to another DOI.
AAA markers, one assertion per test.
"""

from __future__ import annotations

import json

import pytest
from scitex_clew._exchange import load_bundle, rerun_bundle, schema_errors
from scitex_clew._exchange._citations import citation_line, recheck_citations

from ._citation_support import (
    CITATIONS,
    GOOD,
    Crashing,
    Registry,
    Unreachable,
    registry_after_changes,
    write_project,
)


def _states(result):
    return {c["cite_key"]: c["state"] for c in result["citations"]}


@pytest.fixture
def after():
    return registry_after_changes()


def test_each_citation_gets_its_state(after):
    # Arrange
    citations = CITATIONS
    # Act
    states = _states(recheck_citations(citations, after))
    # Assert
    assert states == {
        "good2013": "present",
        "gone2001": "absent",
        "edited2002": "absent",
        "moved2003": "absent",
        "handbook1999": "exception",
        "report2020": "no_doi",
    }


def test_summary_counts_every_state(after):
    # Arrange
    citations = CITATIONS
    # Act
    summary = recheck_citations(citations, after)["summary"]
    # Assert
    assert summary == {"present": 1, "present_online": 0, "absent": 3,
                       "unavailable": 0, "exception": 1, "no_doi": 1}  # fmt: skip


def test_absent_reasons_say_removed_changed_or_moved(after):
    # Arrange
    citations = CITATIONS
    # Act
    reasons = {
        c["cite_key"]: c["reason"]
        for c in recheck_citations(citations, after)["citations"]
    }
    # Assert
    assert (reasons["gone2001"], reasons["edited2002"], reasons["moved2003"]) == (
        "the DOI no longer resolves",
        "the record changed since export (title)",
        "the DOI now resolves to 10.1000/somewhere.else",
    )


def test_exception_keeps_its_declared_reason(after):
    # Arrange
    citations = CITATIONS
    # Act
    got = {c["cite_key"]: c for c in recheck_citations(citations, after)["citations"]}
    # Assert
    assert got["handbook1999"]["reason"] == (
        "Verified by hand: checked against the publisher's catalogue page"
    )


def test_only_dois_are_looked_up(after):
    # Arrange
    citations = CITATIONS
    # Act
    recheck_citations(citations, after)
    # Assert
    assert sorted(after.asked) == sorted(c["doi"] for c in CITATIONS if c["doi"])


def test_unreachable_resolver_is_unavailable_never_absent():
    # Arrange
    citations = CITATIONS
    # Act
    summary = recheck_citations(citations, Unreachable())["summary"]
    # Assert
    assert (summary["unavailable"], summary["absent"]) == (4, 0)


def test_crashing_resolver_is_unavailable_never_absent():
    # Arrange
    citations = CITATIONS
    # Act
    summary = recheck_citations(citations, Crashing())["summary"]
    # Assert
    assert (summary["unavailable"], summary["absent"]) == (4, 0)


def test_resolver_off_is_unavailable():
    # Arrange
    citations = CITATIONS
    # Act
    summary = recheck_citations(citations, "off")["summary"]
    # Assert
    assert (summary["unavailable"], summary["present"]) == (4, 0)


def test_the_answering_source_and_its_version_are_named(after):
    # Arrange
    citations = CITATIONS
    # Act
    result = recheck_citations(citations, after)
    # Assert
    assert (result["resolver"][0]["name"], result["resolver"][0]["version"],
            result["citations"][0]["resolver"]) == (
        "test-registry", "2026.12", "test-registry")  # fmt: skip


def test_a_snapshot_setting_names_its_content_hash(tmp_path):
    # Arrange
    snapshot = tmp_path / "dois.json"
    snapshot.write_text(json.dumps({GOOD["doi"]: GOOD}), encoding="utf-8")
    # Act
    result = recheck_citations(CITATIONS[:1], str(snapshot))
    # Assert
    assert (result["citations"][0]["state"],
            result["resolver"][0]["version"].startswith("sha256:")) == ("present", True)  # fmt: skip


def test_no_resolver_is_built_without_a_doi():
    # Arrange
    citations = [c for c in CITATIONS if not c["doi"]]
    # Act
    result = recheck_citations(citations, Unreachable())
    # Assert
    assert result["resolver"] == []


# -- through rerun_bundle -------------------------------------------------------


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    write_project(root, citations=CITATIONS)
    return root


def _bundle(root):
    return root / ".scitex" / "clew" / "evidence-bundle.json"


def test_rerun_report_validates_against_its_schema(project, after):
    # Arrange
    report = rerun_bundle(_bundle(project), project, resolver=after)
    # Act
    errors = schema_errors(report, "rerun-report")
    # Assert
    assert errors == []


def test_absent_citations_never_change_executable(project, after):
    # Arrange
    bundle = _bundle(project)
    # Act
    report = rerun_bundle(bundle, project, resolver=after)
    # Assert
    assert (report["executable"], report["citation_summary"]["absent"]) == (True, 3)


def test_rerun_without_recheck_looks_nothing_up(project, after):
    # Arrange
    bundle = _bundle(project)
    # Act
    report = rerun_bundle(bundle, project, recheck_citations=False, resolver=after)
    # Assert
    assert (report["citations"], report["citation_summary"], after.asked) == (
        [],
        None,
        [],
    )


def test_bundle_with_citations_validates_against_1_1_0(project):
    # Arrange
    doc, _raw = load_bundle(_bundle(project))
    # Act
    errors = schema_errors(doc, "evidence-bundle")
    # Assert
    assert errors == []


def test_old_1_0_0_bundle_still_reruns(tmp_path):
    # Arrange
    root = tmp_path / "old"
    bundle = write_project(root, version="1.0.0")
    # Act
    report = rerun_bundle(bundle, root, resolver=Unreachable())
    # Assert
    assert (report["executable"], report["citations"], report["citation_summary"]) == (
        True, [], {"present": 0, "present_online": 0, "absent": 0, "unavailable": 0,
                         "exception": 0, "no_doi": 0},
    )  # fmt: skip


def test_old_1_0_0_bundle_still_verifies(tmp_path):
    # Arrange
    from scitex_clew._exchange import verify_bundle

    root = tmp_path / "old"
    bundle = write_project(root, version="1.0.0")
    # Act
    result = verify_bundle(bundle, root)
    # Assert
    assert (result["ok"], result["schema_valid"]) == (True, True)


def test_cli_line_summarises_in_one_line(project, after):
    # Arrange
    report = rerun_bundle(_bundle(project), project, resolver=after)
    # Act
    line = citation_line(report)
    # Assert
    assert line == (
        "citations: 1 present, 3 absent, 0 unavailable, 1 exception, 1 no DOI"
        " [absent: gone2001, edited2002, moved2003] (resolver: test-registry 2026.12)"
    )


# EOF
