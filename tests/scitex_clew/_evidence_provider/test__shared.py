"""Shared provenance graphs (contract 1.5.0) on synthetic reports.

Pure data: claims built by hand, no store. ``resolve_graph`` is the reader's
rule; every split must resolve back to exactly the inline graph it came from.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re

import jsonschema
import pytest
from scitex_clew._evidence_provider import load_schema
from scitex_clew._evidence_provider._shared import (
    graph_id,
    resolve_graph,
    share_graphs,
    split_graph,
)


def _graph(claim_id, source="results/a.json", run="run-1", failure=None):
    """An inline claim graph: input -> run -> source -> claim."""
    claim = {"id": "c", "kind": "claim", "label": claim_id}
    if failure:
        claim["failure"] = failure
    return {
        "nodes": [
            {"id": "p1", "kind": "process", "label": run},
            {"id": "f1", "kind": "input", "label": "data/x.csv", "hash": "aa"},
            {"id": "f2", "kind": "output", "label": source, "hash": "bb"},
            claim,
        ],
        "edges": [
            {"source": "f1", "target": "p1", "kind": "input"},
            {"source": "p1", "target": "f2", "kind": "output"},
            {"source": "f2", "target": "c", "kind": "supports"},
        ],
        "summary": "level-1 pruned graph: 1 run(s), 2 file(s)",
    }


def _report(n_shared=4):
    """``n_shared`` claims on one provenance, one on another, one graphless."""
    claims = [
        {"claim_id": f"c{i}", "state": "supported", "reason": "ok", "location": {}}
        for i in range(n_shared + 2)
    ]
    for i in range(n_shared):
        claims[i]["graph"] = _graph(f"c{i}")
    claims[n_shared]["graph"] = _graph(f"c{n_shared}", "results/b.json", "run-2")
    claims[n_shared + 1]["graph"] = None
    claims[n_shared + 1]["graph_error"] = "no source file"
    return {
        "schema": "scitex-live-paper.evidence-report",
        "schema_version": "1.5.0",
        "provider": {"name": "clew", "version": None},
        "project_name": "demo",
        "claims": claims,
    }


def _shared(report):
    out = copy.deepcopy(report)
    out["graphs"] = share_graphs(out["claims"])
    return out


def test_claims_sharing_provenance_are_stored_once():
    # Arrange
    report = _report(n_shared=4)
    # Act
    shared = _shared(report)
    # Assert: 4 claims on run-1 + 1 on run-2 -> 2 graphs
    assert len(shared["graphs"]) == 2


def test_every_claim_resolves_back_to_its_inline_graph():
    # Arrange
    report = _report()
    # Act
    shared = _shared(report)
    resolved = [resolve_graph(c["graph"], shared["graphs"]) for c in shared["claims"]]
    # Assert: equal including node and edge order
    assert resolved == [c["graph"] for c in report["claims"]]


def test_claim_object_holds_only_the_claim_node_and_its_edges():
    # Arrange
    report = _report()
    # Act
    own = _shared(report)["claims"][0]["graph"]
    # Assert
    assert {k: v for k, v in own.items() if k != "ref"} == {
        "nodes": [{"id": "c", "kind": "claim", "label": "c0"}],
        "edges": [{"source": "f2", "target": "c", "kind": "supports"}],
        "summary": "level-1 pruned graph: 1 run(s), 2 file(s)",
    }


def test_shared_part_has_no_claim_node_and_only_nodes_and_edges():
    # Arrange
    report = _report()
    # Act
    graphs = _shared(report)["graphs"].values()
    # Assert
    assert all(set(g) == {"nodes", "edges"} for g in graphs) and not any(
        n["kind"] == "claim" for g in graphs for n in g["nodes"]
    )


def test_graph_id_is_g_plus_sha256_of_canonical_json():
    # Arrange
    shared, _own = split_graph(_graph("x"))
    canonical = json.dumps(shared, sort_keys=True, separators=(",", ":"))
    # Act
    gid = graph_id(shared)
    # Assert
    assert gid == "g" + hashlib.sha256(canonical.encode()).hexdigest()[:16]


def test_graph_id_matches_the_contract_id_pattern():
    # Arrange
    shared, _own = split_graph(_graph("x"))
    # Act
    gid = graph_id(shared)
    # Assert
    assert re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", gid)


def test_claim_ref_names_its_graph_and_graphless_claims_stay_null():
    # Arrange
    report = _report()
    # Act
    shared = _shared(report)
    refs = [(c["graph"] or {}).get("ref") for c in shared["claims"]]
    # Assert
    assert all(r in shared["graphs"] for r in refs[:-1]) and refs[-1] is None


def _with_claim_failure():
    # A mismatched value marks the claim node, not the provenance.
    report = _report()
    report["claims"][1]["graph"] = _graph("c1", failure={"kind": "mismatched"})
    return report


def test_failure_on_the_claim_node_does_not_split_the_shared_graph():
    # Arrange
    report = _with_claim_failure()
    # Act
    shared = _shared(report)
    # Assert: still one graph for the four run-1 claims
    assert len(shared["graphs"]) == 2


def test_failure_on_the_claim_node_resolves_back_with_the_claim():
    # Arrange
    report = _with_claim_failure()
    # Act
    shared = _shared(report)
    resolved = resolve_graph(shared["claims"][1]["graph"], shared["graphs"])
    # Assert
    assert resolved == report["claims"][1]["graph"]


def test_drawing_goes_on_the_claims_own_object():
    # Arrange
    report = _report()
    drawing = {"media_type": "image/svg+xml", "data": "<svg/>", "width": 1,
               "height": 1, "nodes": {"c": [0, 0, 1, 1]}}  # fmt: skip
    report["claims"][0]["graph"]["rendering"] = drawing
    # Act
    shared = _shared(report)
    # Assert
    assert shared["claims"][0]["graph"]["rendering"] == drawing and all(
        "rendering" not in g for g in shared["graphs"].values()
    )


def test_resolution_lets_the_claim_override_a_base_node_and_drops_duplicate_edges():
    # Arrange: the reader rule, independent of what clew emits
    graphs = {
        "g1": {
            "nodes": [{"id": "a", "kind": "input", "label": "x"}],
            "edges": [{"source": "a", "target": "b", "kind": "input"}],
            "summary": "base",
        }
    }
    ref = {
        "ref": "g1",
        "nodes": [{"id": "a", "kind": "input", "label": "x", "failure": {"kind": "changed"}},
                  {"id": "b", "kind": "claim", "label": "k"}],
        "edges": [{"source": "a", "target": "b", "kind": "input"}],
    }  # fmt: skip
    # Act
    resolved = resolve_graph(ref, graphs)
    # Assert
    assert resolved == {
        "nodes": ref["nodes"],
        "edges": graphs["g1"]["edges"],
        "summary": "base",
    }


def test_resolution_defaults_nodes_and_edges_to_empty():
    # Arrange
    graphs = {
        "g1": {"nodes": [{"id": "a", "kind": "input", "label": "x"}], "edges": []}
    }
    # Act
    resolved = resolve_graph({"ref": "g1"}, graphs)
    # Assert
    assert resolved == graphs["g1"]


def test_an_unknown_ref_is_a_contract_error():
    # Arrange
    ref = {"ref": "gmissing", "nodes": [], "edges": []}
    # Act
    call = lambda: resolve_graph(ref, {})
    # Assert
    with pytest.raises(KeyError):
        call()


def test_an_inline_graph_resolves_to_itself():
    # Arrange: the 1.4.0 form is still valid under 1.5.0
    graph = _graph("x")
    # Act
    resolved = resolve_graph(graph, {})
    # Assert
    assert resolved == graph


# --- the vendored schema -------------------------------------------------------


def _errors(report):
    validator = jsonschema.Draft202012Validator(load_schema())
    return [e.message for e in validator.iter_errors(report)]


def test_vendored_schema_accepts_the_shared_form():
    # Arrange
    report = _shared(_report())
    # Act
    errors = _errors(report)
    # Assert
    assert errors == []


def test_vendored_schema_still_accepts_inline_graphs():
    # Arrange
    report = _report()
    # Act
    errors = _errors(report)
    # Assert
    assert errors == []


def test_vendored_schema_accepts_a_bare_ref():
    # Arrange
    report = _shared(_report())
    claim = report["claims"][0]
    claim["graph"] = {"ref": claim["graph"]["ref"]}
    # Act
    errors = _errors(report)
    # Assert
    assert errors == []


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r["graphs"].update({"bad id!": {"nodes": [], "edges": []}}),
        lambda r: r["claims"][0]["graph"].update({"ref": "has space"}),
        lambda r: r["claims"][0]["graph"].update({"nodes": [{"id": "c"}]}),
        lambda r: r["graphs"].update({"g0": {"nodes": []}}),
    ],
    ids=["bad-graph-id", "bad-ref", "node-missing-fields", "graph-missing-edges"],
)
def test_vendored_schema_rejects_malformed_shared_forms(mutate):
    # Arrange
    report = _shared(_report())
    mutate(report)
    # Act
    errors = _errors(report)
    # Assert
    assert errors != []


# EOF
