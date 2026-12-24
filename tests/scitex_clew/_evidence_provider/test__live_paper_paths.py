"""An exported bundle holds no path of the machine that built it.

A REAL project (see :mod:`._clew_project`) exported as a whole, with claims
and inputs outside its root, two of them of the same name, one read through a
symbolic link, one with a space in its path, and a path in a claim's
metadata. No mocks.
"""

from __future__ import annotations

import getpass
import json
import sys
from pathlib import Path

import jsonschema
import pytest
import scitex_clew as clew
from scitex_clew._evidence_provider import load_schema

from ._clew_project import (
    _REGISTER,
    _TOTAL_SCRIPT,
    _spec,
    add_external_claim,
    add_same_named_external_inputs,
    child_env,
    run_checked,
)


def _add_linked_input(root, journal_dir):
    """Claim ``linked``: its run reads a link in the project and a file whose
    path holds a space; both files lie outside, and the latter is gone."""
    outside = root.parent / "far away"
    outside.mkdir()
    for name, n in (("one.json", 1), ("two.json", 2)):
        (outside / name).write_text(json.dumps({"n": n}))
    (root / "data" / "link.json").symlink_to(outside / "one.json")
    (root / "scripts" / "linked.py").write_text(_TOTAL_SCRIPT)
    result = root / "results" / "linked.json"
    argv = ["--a", "data/link.json", "--b", str(outside / "two.json")]
    env = child_env(journal_dir)
    run_checked(
        [sys.executable, "scripts/linked.py", *argv, "--dst", str(result)], root, env
    )
    spec = _spec(10, "linked", "3 linked", result, 3, "/total")
    spec["metadata"] = {"made_with": f"python {outside}/tool.py", "at": str(outside)}
    run_checked(
        [sys.executable, "-c", _REGISTER, str(root), json.dumps([spec])], root, env
    )
    (outside / "two.json").unlink()


def _manuscript(root):
    pdf = root / "paper" / "manuscript.pdf"
    pdf.write_bytes(b"%PDF-1.4\n% test manuscript\n")
    return pdf


@pytest.fixture(scope="module")
def bundles(clew_project, journal_dir):
    """The exported bundle, without and with drawings."""
    root = clew_project
    add_external_claim(root, journal_dir)
    add_same_named_external_inputs(root, journal_dir)
    _add_linked_input(root, journal_dir)
    pdf = _manuscript(root)
    out = {}
    for drawings in (False, True):
        out[drawings] = root.parent / f"bundle-{drawings}"
        clew.export_live_paper_bundle(
            out[drawings], manuscript=pdf, project_root=root, with_drawings=drawings
        )
    return out


@pytest.fixture(scope="module")
def report(bundles):
    return json.loads((bundles[False] / "evidence-report.json").read_text())


@pytest.fixture(scope="module")
def claims(bundles):
    data = json.loads((bundles[False] / "claims.json").read_text())
    return {c["claim_id"]: c for c in data["claims"]}


@pytest.mark.parametrize("drawings", [False, True])
@pytest.mark.parametrize("secret", ["project", "beside", "home", "user"])
def test_no_file_of_the_bundle_names_the_machine(
    bundles, clew_project, drawings, secret
):
    # Arrange
    text = {
        "project": str(clew_project),
        "beside": str(clew_project.parent),
        "home": str(Path.home()),
        "user": getpass.getuser(),
    }[secret].encode()
    # Act
    leaking = [
        p.name
        for p in bundles[drawings].rglob("*")
        if p.is_file() and text in p.read_bytes()
    ]
    # Assert
    assert leaking == []


def _nodes(report, claim_id):
    claim = next(c for c in report["claims"] if c["claim_id"] == claim_id)
    graph = claim["graph"]
    shared = report["graphs"].get(graph.get("ref")) or {}
    return [*(graph.get("nodes") or []), *(shared.get("nodes") or [])]


def test_two_outside_files_of_one_name_stay_two_nodes(report):
    # Arrange
    nodes = [n for n in _nodes(report, "total") if n.get("external")]
    # Act
    named = {n["label"] for n in nodes if "summary.json" in n["label"]}
    # Assert
    assert (len(nodes), len(named)) == (2, 2)


def test_outside_file_read_through_a_link_is_marked_as_outside(report):
    # Arrange
    nodes = _nodes(report, "linked")
    # Act
    outside = {n["label"] for n in nodes if n.get("external")}
    # Assert
    assert outside == {"<external>/one.json", "<external>/two.json"}


def test_outside_source_is_named_and_marked_in_the_report(report):
    # Arrange
    claim = next(c for c in report["claims"] if c["claim_id"] == "ext")
    # Act
    named = (claim["source"]["file"], claim["source"].get("external"))
    # Assert
    assert named == ("<external>/external.json", True)


def test_outside_source_is_named_and_marked_in_claims_json(claims):
    # Arrange
    claim = claims["ext"]
    # Act
    named = (claim["source_file"], claim["source_file_external"])
    # Assert
    assert named == ("/<external>/external.json", True)


def test_missing_outside_file_is_said_by_its_name_only(report):
    # Arrange
    claim = next(c for c in report["claims"] if c["claim_id"] == "linked")
    # Act
    said = [d for d in claim["details"] if "two.json" in d]
    # Assert
    assert said == [
        "1 external input(s) missing on this machine: ['<external>/two.json']"
    ]


def test_places_inside_a_file_are_unchanged(claims):
    # Arrange
    claim = claims["linked"]
    # Act
    place = claim["source_keys"]
    # Assert
    assert place == {".": {"pointer": "/total"}}


def test_every_edge_ends_at_a_node(report):
    # Arrange
    graphs = list(report["graphs"].values())
    # Act
    loose = [
        e
        for g in graphs
        for e in g.get("edges") or []
        if not {e["source"], e["target"]} <= {n["id"] for n in g["nodes"]}
    ]
    # Assert
    assert loose == []


def test_report_of_the_bundle_fits_the_contract(report):
    # Arrange
    validator = jsonschema.Draft202012Validator(load_schema())
    # Act
    errors = [e.message for e in validator.iter_errors(report)]
    # Assert
    assert errors == []


def test_the_store_keeps_the_full_path(clew_project, bundles):
    # Arrange
    with clew.project_root(clew_project):
        # Act
        stored = {c.claim_id: c.source_file for c in clew.list_claims()}
    # Assert
    assert stored["ext"] == str(clew_project.parent / "shared" / "external.json")


# EOF
