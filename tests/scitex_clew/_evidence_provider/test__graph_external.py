"""Files from outside the project in a claim's graph (#277).

A REAL run reads two files that share a name but lie in two directories
outside the project; one of them is altered afterwards. Readers must get no
path of the build host, still tell the two apart, and see the failure on the
altered one only. No mocks (see ``conftest.py``).
"""

from __future__ import annotations

import json

import pytest
from scitex_clew._evidence_provider import EvidenceEntry

from ._clew_project import add_same_named_external_inputs


@pytest.fixture(scope="module")
def external(clew_project, journal_dir):
    """``(outside directory, graph, {"a"/"b": recorded hash})``."""
    outside, recorded = add_same_named_external_inputs(clew_project, journal_dir)
    graph = EvidenceEntry.adapter.evidence_graph(str(clew_project), "total", {})
    return outside, graph, recorded


def test_graph_shows_no_directory_outside_the_project(external):
    # Arrange
    outside, graph, _ = external
    # Act
    text = json.dumps(graph)
    # Assert
    assert str(outside) not in text


def test_same_named_external_files_are_told_apart_by_hash(external):
    # Arrange
    _, graph, recorded = external
    # Act
    labels = {n["label"] for n in graph["nodes"] if n.get("external")}
    # Assert
    assert labels == {f"<external>/summary.json [{h[:8]}]" for h in recorded.values()}


def test_external_nodes_keep_their_recorded_hash(external):
    # Arrange
    _, graph, recorded = external
    # Act
    hashes = {n["hash"] for n in graph["nodes"] if n.get("external")}
    # Assert
    assert hashes == set(recorded.values())


def test_only_the_altered_external_file_is_marked_changed(external):
    # Arrange
    _, graph, recorded = external
    # Act
    failed = {n["hash"]: n["failure"]["kind"] for n in graph["nodes"] if n.get("failure")}
    # Assert
    assert failed == {recorded["b"]: "changed"}
