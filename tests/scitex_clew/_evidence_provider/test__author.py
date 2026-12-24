"""What the author vouches for: a sentence's reading, and registered sources.

A REAL project (see :mod:`._clew_project`) gains a sentence that rests on the
checked value ``auc``. No mocks.
"""

from __future__ import annotations

import json
import sys

import pytest
from scitex_clew._evidence_provider import EvidenceEntry, resolve_graph

from ._clew_project import _REGISTER, child_env, run_checked


@pytest.fixture(scope="module")
def claims(clew_project, journal_dir):
    """``{claim id: entry}`` of the report, graphs resolved to the inline form."""
    spec = {
        "file_path": "paper/paper.tex",
        "claim_type": "text",
        "claim_id": "conclusion",
        "claim_value": "The model separates the groups.",
        "supports": ["auc"],
    }
    run_checked(
        [sys.executable, "-c", _REGISTER, str(clew_project), json.dumps([spec])],
        clew_project,
        child_env(journal_dir),
    )
    report = EvidenceEntry.adapter.evidence_report(str(clew_project), None, {})
    return {
        c["claim_id"]: {**c, "graph": resolve_graph(c.get("graph"), report["graphs"])}
        for c in report["claims"]
    }


def test_sentence_says_it_is_the_authors_interpretation(claims):
    # Arrange
    entry = claims["conclusion"]
    # Act
    relation = entry.get("evidence_relation")
    # Assert
    assert relation == "author_interpretation"


def test_edges_into_the_sentence_carry_the_relation(claims):
    # Arrange
    edges = claims["conclusion"]["graph"]["edges"]
    # Act
    relations = [e.get("relation") for e in edges if e["target"] == "c"]
    # Assert
    assert relations == ["author_interpretation"]


def test_checked_value_has_no_relation(claims):
    # Arrange
    entry = claims["auc"]
    # Act
    said = [e for e in entry["graph"]["edges"] if "relation" in e]
    # Assert
    assert ("evidence_relation" in entry, said) == (False, [])


def test_on_demand_graph_equals_the_report(claims, clew_project):
    # Arrange
    adapter = EvidenceEntry.adapter
    # Act
    graph = adapter.evidence_graph(str(clew_project), "conclusion", {})
    # Assert
    assert graph == claims["conclusion"]["graph"]


@pytest.fixture
def registered(clew_project):
    """The run's input, registered as a source; both files are put back after."""
    from scitex_clew._sources import register_source

    source = clew_project / "data" / "input.csv"
    manifest = clew_project / ".scitex" / "clew" / "sources.json"
    original = source.read_bytes()
    register_source(source, sources_path=manifest, root=clew_project)
    yield source
    source.write_bytes(original)
    manifest.unlink()


def _marked(graph) -> list[str]:
    return [n["label"] for n in graph["nodes"] if n.get("author_registered")]


def test_registered_source_is_marked(clew_project, registered):
    # Arrange
    adapter = EvidenceEntry.adapter
    # Act
    graph = adapter.evidence_graph(str(clew_project), "auc", {})
    # Assert
    assert _marked(graph) == ["data/input.csv"]


def test_registered_source_that_changed_is_not_marked(clew_project, registered):
    # Arrange
    registered.write_bytes(registered.read_bytes() + b"\n")
    # Act
    graph = EvidenceEntry.adapter.evidence_graph(str(clew_project), "auc", {})
    # Assert
    assert _marked(graph) == []
