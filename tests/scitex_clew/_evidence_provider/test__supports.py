#!/usr/bin/env python3
"""Claims a claim rests on, in its evidence graph (contract 1.6.0).

Real sessions, real store (this directory's module-scoped schema), no mocks.
"""

from __future__ import annotations

import jsonschema
import pytest
from scitex_clew._evidence_provider import (
    build_evidence_graph,
    build_evidence_report,
    load_schema,
    resolve_graph,
)

from ._supports_project import build_supports_project


@pytest.fixture(scope="module")
def supported_project(isolated_store, tmp_path_factory):
    """concl (text, no source) rests on stat (value) and on a config file."""
    return build_supports_project(tmp_path_factory.mktemp("supports"))


@pytest.fixture(scope="module")
def supports_report(supported_project):
    return build_evidence_report(supported_project)


def _concl_graph(report):
    concl = next(c for c in report["claims"] if c["claim_id"] == "concl")
    return resolve_graph(concl["graph"], report.get("graphs") or {})


def test_report_with_supports_validates_against_the_1_6_0_schema(supports_report):
    # Arrange
    validator = jsonschema.Draft202012Validator(load_schema())
    # Act
    errors = [e.message for e in validator.iter_errors(supports_report)]
    # Assert
    assert errors == []


def test_upstream_claim_is_a_claim_node_with_its_own_state(supports_report):
    # Arrange
    graph = _concl_graph(supports_report)
    # Act
    stat = next(n for n in graph["nodes"] if n["label"] == "stat")
    # Assert
    assert (stat["kind"], stat["state"]) == ("claim", "supported")


def test_supports_edges_run_from_upstream_to_the_claim(supports_report):
    # Arrange
    graph = _concl_graph(supports_report)
    labels = {n["id"]: n["label"] for n in graph["nodes"]}
    # Act
    edges = sorted(
        (labels[e["source"]], labels[e["target"]])
        for e in graph["edges"]
        if e.get("kind") == "supports"
    )
    # Assert
    assert edges == [("config.yaml", "concl"), ("stat", "concl")]


def test_sentence_without_source_reads_supported(supports_report):
    # Arrange
    concl = next(c for c in supports_report["claims"] if c["claim_id"] == "concl")
    # Act
    state = concl["state"]
    # Assert
    assert state == "supported"


def test_on_demand_graph_holds_the_support_nodes(supported_project):
    # Arrange
    root = str(supported_project)
    # Act
    graph = build_evidence_graph(root, "concl")
    # Assert
    assert {n["label"] for n in graph["nodes"]} == {"concl", "stat", "config.yaml"}
