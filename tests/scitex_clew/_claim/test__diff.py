#!/usr/bin/env python3
"""The difference between two claim graphs of one claim. Real store and files."""

from __future__ import annotations

import json
import os
import warnings

import pytest
import scitex_clew as clew
from click.testing import CliRunner
from scitex_clew._cli import main
from scitex_clew._tracker import SessionTracker


@pytest.fixture
def project(tmp_path):
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    (tmp_path / ".git").mkdir()
    (tmp_path / "paper.tex").write_text("group B\n")
    here = os.getcwd()
    os.chdir(tmp_path)
    yield tmp_path
    os.chdir(here)
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _run(project, sid, script, data, note=""):
    """A recorded run: ``data`` -> ``script`` -> ``<script>.json``; then its claim."""
    path = project / f"{script}.py"
    path.write_text(f"# {sid}\n")
    source = project / "data.csv"
    source.write_text(data)
    out = project / f"{script}.json"
    out.write_text(json.dumps({"best": "group B", "note": note}))
    tracker = SessionTracker(sid, script_path=str(path))
    tracker.record_input(source)
    tracker.record_output(out)
    tracker.finalize()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            "paper.tex", "value", 1, "group B", source_file=str(out),
            source_keys={".": "/best"}, claim_id="best",
        )  # fmt: skip


def _changes(diff):
    return [(c["change"], c["kind"], os.path.basename(c["path"])) for c in diff["changes"]]


def test_a_copy_of_the_script_is_one_removed_and_one_added_script(project):
    # Arrange
    _run(project, "S1", "a", "1\n")
    _run(project, "S2", "a_copy", "1\n")
    # Act
    changes = _changes(clew.claim_diff("best"))
    # Assert
    assert changes == [
        ("removed", "script", "a.py"),
        ("added", "script", "a_copy.py"),
        ("removed", "file", "a.json"),
        ("added", "file", "a_copy.json"),
    ]


def test_an_earlier_claims_file_shows_an_edited_script_and_changed_data(project):
    # Arrange: the second run overwrites the result of the first
    _run(project, "S1", "a", "1\n", note="first")
    clew.export_claims_json(str(project / "submitted.json"))
    _run(project, "S2", "a", "2\n", note="second")
    # Act
    changes = _changes(clew.claim_diff("best", against=project / "submitted.json"))
    # Assert
    assert changes == [
        ("changed", "script", "a.py"),
        ("changed", "file", "a.json"),
        ("changed", "file", "data.csv"),
    ]


def test_the_same_source_has_no_difference(project):
    # Arrange
    _run(project, "S1", "a", "1\n")
    clew.export_claims_json(str(project / "submitted.json"))
    # Act
    diff = clew.claim_diff("best", against=project / "submitted.json")
    # Assert
    assert diff["changes"] == []


def test_a_claim_without_an_earlier_source_is_an_error(project):
    # Arrange
    _run(project, "S1", "a", "1\n")
    # Act
    claim = "best"
    # Assert
    with pytest.raises(ValueError, match="no earlier source on record"):
        clew.claim_diff(claim)


def test_an_earlier_run_that_is_not_on_record_is_an_error(project):
    # Arrange
    _run(project, "S1", "a", "1\n")
    old = {"claims": [{"claim_id": "best", "source_file": "gone.json", "source_hash": "0" * 32}]}
    (project / "old.json").write_text(json.dumps(old))
    # Act
    against = project / "old.json"
    # Assert
    with pytest.raises(ValueError, match="is not on record"):
        clew.claim_diff("best", against=against)


def test_the_command_prints_one_line_per_difference(project):
    # Arrange
    _run(project, "S1", "a", "1\n")
    _run(project, "S2", "a_copy", "1\n")
    # Act
    lines = CliRunner().invoke(main, ["claim", "diff", "best"]).output.splitlines()
    # Assert
    assert [line.split(" (")[0].strip() for line in lines[1:3]] == [
        "- script a.py",
        "+ script a_copy.py",
    ]


def test_the_command_can_print_json(project):
    # Arrange
    _run(project, "S1", "a", "1\n")
    _run(project, "S2", "a_copy", "1\n")
    # Act
    output = CliRunner().invoke(main, ["claim", "diff", "best", "--json"]).output
    # Assert
    assert len(json.loads(output)["changes"]) == 4
