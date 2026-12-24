"""The evidence report on a REAL clew project, validated against the contract.

The report is validated against the vendored, version-pinned contract schema
(``scitex-live-paper.evidence-report`` 1.5.0) with jsonschema; scitex-live-paper
itself is never imported. No mocks: real sessions, a real PostgreSQL store
(one schema and one built project per module, see ``conftest.py``).
"""

from __future__ import annotations

from datetime import UTC, datetime

import jsonschema
import pytest
from scitex_clew._evidence_provider import (
    SCHEMA_ID,
    SCHEMA_VERSION,
    EvidenceEntry,
    build_evidence_report,
    load_schema,
    resolve_graph,
)
from scitex_clew._evidence_provider._report import ENVIRONMENT_NOTE

from ._clew_project import EXPECTED_OUTCOMES, EXPECTED_REPORT


def test_report_validates_against_the_vendored_schema(report):
    # Arrange
    validator = jsonschema.Draft202012Validator(load_schema())
    # Act
    errors = [e.message for e in validator.iter_errors(report)]
    # Assert
    assert errors == []


def _keys(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _keys(value)
    elif isinstance(node, list):
        for item in node:
            yield from _keys(item)


def test_report_carries_no_presentation_colours(report):
    # Arrange: clew's claim palette is clew presentation, not contract; the
    # consumer keys on states and owns its colours.
    keys = set(_keys(report))
    # Act
    colour_keys = sorted(
        k for k in keys if "color" in k.lower() or "colour" in k.lower()
    )
    # Assert
    assert colour_keys == []


def test_report_header_names_contract_provider_and_project(report, clew_project):
    # Arrange
    keys = ("schema", "schema_version", "project_name")
    # Act
    header = {k: report[k] for k in keys} | {"provider": report["provider"]["name"]}
    # Assert
    assert header == {
        "schema": SCHEMA_ID,
        "schema_version": SCHEMA_VERSION,
        "project_name": clew_project.name,
        "provider": "clew",
    }


def test_report_says_when_the_files_were_compared(clew_project):
    # Arrange
    before = datetime.now(UTC).replace(microsecond=0)
    # Act
    checked = build_evidence_report(clew_project, options={"with_graphs": False})["checked_at"]
    # Assert
    assert before <= datetime.fromisoformat(checked) <= datetime.now(UTC)


def test_report_holds_exactly_the_registered_claims(by_id):
    # Arrange: paper.tex line 8 is text, not a registered claim.
    expected = set(EXPECTED_OUTCOMES)
    # Act
    reported = set(by_id)
    # Assert
    assert reported == expected


@pytest.mark.parametrize("claim_id", sorted(EXPECTED_REPORT))
def test_claim_state_reason_and_provider_status(by_id, claim_id):
    # Arrange
    claim = by_id[claim_id]
    # The environment note depends on HOW this interpreter installed its
    # packages (an editable checkout adds it; a wheel does not), so the
    # verdict is compared without it. test__report_environment covers it.
    reason = claim["reason"].removesuffix(f"; {ENVIRONMENT_NOTE}")
    # Act
    verdict = (claim["state"], reason, claim["provider_status"])
    # Assert
    assert verdict == EXPECTED_REPORT[claim_id], claim["details"]


def test_claim_record_fields_are_relative_to_the_project(by_id):
    # Arrange
    claim = by_id["n_rows"]
    # Act
    fields = {
        k: claim[k] for k in ("location", "stated_text", "stated_value", "source")
    }
    # Assert
    assert fields == {
        "location": {"file": "paper/paper.tex", "line": 3, "label": "paper.tex:L3"},
        "stated_text": "n = 3",
        "stated_value": 3,
        "source": {
            "file": "results/results.json",
            "locator": {".": {"pointer": "/n_rows"}},
            "value": 2,
        },
    }


def test_value_mismatch_reports_the_differing_source_value(by_id):
    # Arrange: n_rows states 3; results.json holds 2 at /n_rows
    claim = by_id["n_rows"]
    # Act
    seen = (claim["provider_status"]["name"], claim["stated_value"])
    # Assert: contract 1.2.0 source.value = what the source holds there
    assert (seen, claim["source"]["value"]) == (("VALUE_MISMATCH", 3), 2)


def test_claim_without_locator_reports_a_null_locator(by_id):
    # Arrange
    claim = by_id["accuracy"]
    # Act
    locator = claim["source"]["locator"]
    # Assert
    assert locator is None


def test_claim_without_locator_omits_the_source_value(by_id):
    # Arrange: nothing says where in the source to read
    claim = by_id["accuracy"]
    # Act
    keys = set(claim["source"])
    # Assert: omitted, not null (null would mean "the source holds null")
    assert keys == {"file", "locator"}


def test_every_claim_carries_clews_details_list(by_id):
    # Arrange
    claims = by_id.values()
    # Act
    types = {type(c["details"]) for c in claims}
    # Assert
    assert types == {list}


# --- scoping, on-demand graphs, out of process -------------------------------


def test_claim_ids_scope_the_report_and_unknown_ids_are_absent(clew_project):
    # Arrange
    wanted = ["auc", "budget", "not-a-claim"]
    # Act
    report = EvidenceEntry.adapter.evidence_report(str(clew_project), wanted, {})
    # Assert
    assert [c["claim_id"] for c in report["claims"]] == ["auc", "budget"]


def test_with_graphs_false_omits_the_graph_key_and_still_validates(clew_project):
    # Arrange
    options = {"with_graphs": False}
    validator = jsonschema.Draft202012Validator(load_schema())
    # Act
    report = EvidenceEntry.adapter.evidence_report(str(clew_project), None, options)
    # Assert
    assert validator.is_valid(report) and all(
        "graph" not in c for c in report["claims"]
    )


def _boxes_only(nodes, edges):
    """A renderer in figrecipe.diagram.render_graph form (figrecipe draws in
    production; the report only needs something that returns boxes)."""
    from types import SimpleNamespace

    return SimpleNamespace(
        svg="<svg/>", width=1, height=1, boxes={n["id"]: (0, 0, 1, 1) for n in nodes}
    )


def _resolved_graphs(report):
    graphs = report.get("graphs") or {}
    return [
        resolve_graph(c["graph"], graphs) for c in report["claims"] if c.get("graph")
    ]


def test_opted_in_drawings_have_a_box_per_node_of_the_resolved_graph(clew_project):
    # Arrange (contract 1.4.0: clew supplies the data, the renderer draws)
    options = {"render_graphs": True, "graph_renderer": _boxes_only}
    # Act
    report = EvidenceEntry.adapter.evidence_report(str(clew_project), None, options)
    graphs = _resolved_graphs(report)
    covered = [
        set(g["rendering"]["nodes"]) == {n["id"] for n in g["nodes"]} for g in graphs
    ]
    # Assert
    assert graphs and all(covered)


def test_opted_in_drawings_sit_on_the_claims_own_object(clew_project):
    # Arrange
    options = {"render_graphs": True, "graph_renderer": _boxes_only}
    # Act
    report = EvidenceEntry.adapter.evidence_report(str(clew_project), None, options)
    placed = ["rendering" in c["graph"] for c in report["claims"] if c.get("graph")] + [
        "rendering" in g for g in report["graphs"].values()
    ]
    # Assert: on every claim object, on no shared graph
    assert placed == [True] * (len(placed) - len(report["graphs"])) + [False] * len(
        report["graphs"]
    )


def test_default_report_carries_no_drawing(report):
    # Arrange
    graphs = [c["graph"] for c in report["claims"] if c.get("graph")]
    graphs += list(report["graphs"].values())
    # Act
    drawn = [g for g in graphs if "rendering" in g]
    # Assert
    assert graphs and drawn == []


def test_report_stores_shared_provenance_once(report):
    # Arrange: auc and budget, among others, are read from one source file
    refs = [c["graph"]["ref"] for c in report["claims"] if c.get("graph")]
    # Act
    distinct = len(set(refs))
    # Assert
    assert distinct == len(report["graphs"]) < len(refs)


def test_every_claim_ref_resolves_to_its_inline_graph(clew_project, report):
    # Arrange
    inline = EvidenceEntry.adapter.evidence_report(
        str(clew_project), None, {"shared_graphs": False}
    )
    # Act
    resolved = _resolved_graphs(report)
    # Assert
    assert resolved == [c["graph"] for c in inline["claims"] if c.get("graph")]


def test_shared_graphs_false_keeps_graphs_inline(clew_project):
    # Arrange
    options = {"shared_graphs": False}
    # Act
    report = EvidenceEntry.adapter.evidence_report(str(clew_project), None, options)
    # Assert
    assert "graphs" not in report and not any(
        "ref" in (c.get("graph") or {}) for c in report["claims"]
    )


def test_report_schema_version_is_1_7_0(report):
    # Arrange
    header = report["schema_version"]
    # Act
    pinned = SCHEMA_VERSION
    # Assert
    assert (header, pinned) == ("1.7.0", "1.7.0")


def test_evidence_graph_on_demand_matches_the_report_graph(clew_project, by_id):
    # Arrange
    adapter = EvidenceEntry.adapter
    # Act
    graph = adapter.evidence_graph(str(clew_project), "auc", {})
    # Assert
    assert graph == by_id["auc"]["graph"]


def test_evidence_graph_of_an_unregistered_claim_raises(clew_project):
    # Arrange
    adapter = EvidenceEntry.adapter
    # Act
    call = lambda: adapter.evidence_graph(str(clew_project), "not-a-claim", {})
    # Assert
    with pytest.raises(KeyError):
        call()


def test_project_root_must_be_a_directory(tmp_path):
    # Arrange
    absent = tmp_path / "absent"
    # Act
    call = lambda: EvidenceEntry.adapter.evidence_report(str(absent), None, {})
    # Assert
    with pytest.raises(NotADirectoryError):
        call()


def test_changed_source_carries_unverifiable_verification(by_id):
    # Arrange: the contract state stays; the honest verdict rides beside it
    entry = by_id["budget"]
    # Act
    got = (entry["state"], entry["verification"]["verdict"])
    # Assert
    assert got == ("not_supported", "unverifiable")


def test_located_value_carries_level_two_verification(by_id):
    # Arrange
    entry = by_id["auc"]
    # Act
    got = (entry["verification"]["verdict"], entry["verification"]["achieved_level"])
    # Assert
    assert got == ("verified", 2)
