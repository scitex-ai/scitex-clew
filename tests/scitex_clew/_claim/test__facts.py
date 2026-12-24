#!/usr/bin/env python3
"""A checked claim says its value and its record apart (real store and files)."""

from __future__ import annotations

import contextlib
import json
import os
import warnings

import pytest
import scitex_clew as clew
from click.testing import CliRunner
from scitex_clew._cli._main import main
from scitex_clew._tracker import SessionTracker

RIGHT_BUT_UNRECORDED = (
    "The value matches its file. How the file was made is not recorded: run the "
    "script as a recorded session and register the claim again."
)


@pytest.fixture(autouse=True)
def _no_claims_export():
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    yield
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


@pytest.fixture
def register(isolated_store, tmp_path):
    """``register(recorded=..., **claim)``: a result file and claim ``c1`` on it."""

    def make(recorded, claim_value="0.91", **extra):
        out = tmp_path / "out.json"
        out.write_text(json.dumps({"auc": 0.91}))
        if recorded:
            script = tmp_path / "make.py"
            script.write_text("# make\n")
            tracker = SessionTracker("made", script_path=str(script))
            tracker.record_output(out)
            tracker.finalize(status="success", exit_code=0)
        extra.setdefault("claim_type", "value")
        extra.setdefault("source_file", str(out))
        paper = tmp_path / "paper.tex"
        paper.write_text("AUC 0.91\n")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            clew.add_claim(
                str(paper), line_number=1, claim_value=claim_value,
                claim_id="c1", **extra,
            )  # fmt: skip
        return out

    return make


def _facts():
    facts = clew.verify_claim("c1")["facts"]
    return facts["value"], facts["record"]


LOCATED = {"value": 0.91, "source_keys": {".": {"pointer": "/auc"}}}


@pytest.mark.parametrize(
    "recorded, expected",
    [(True, ("matches", "found")), (False, ("matches", "none known"))],
)
def test_right_value_says_whether_a_run_is_known(register, recorded, expected):
    # Arrange
    register(recorded, **LOCATED)
    # Act
    facts = _facts()
    # Assert
    assert facts == expected


def test_right_value_found_by_search_matches(register):
    # Arrange
    register(True)
    # Act
    facts = _facts()
    # Assert
    assert facts == ("matches", "found")


def test_wrong_value_differs(register):
    # Arrange
    register(
        True, claim_value="0.95", value=0.95, source_keys={".": {"pointer": "/auc"}}
    )
    # Act
    facts = _facts()
    # Assert
    assert facts == ("differs", "found")


def test_value_not_in_the_file_is_not_checked(register):
    # Arrange
    register(True, claim_value="0.42")
    # Act
    facts = _facts()
    # Assert
    assert facts == ("not checked", "found")


def test_changed_file_is_not_checked_and_keeps_its_record(register):
    # Arrange
    out = register(True, **LOCATED)
    out.write_text(json.dumps({"auc": 0.5}))
    # Act
    facts = _facts()
    # Assert
    assert facts == ("not checked", "found")


def test_claim_without_a_file_has_neither(register):
    # Arrange
    register(False, claim_type="text", source_file=None)
    # Act
    facts = _facts()
    # Assert
    assert facts == ("not checked", "none known")


def test_sentence_of_a_right_unrecorded_value(register):
    # Arrange
    register(False, **LOCATED)
    # Act
    sentence = clew.verify_claim("c1")["facts"]["sentence"]
    # Assert
    assert sentence == RIGHT_BUT_UNRECORDED


def test_strict_gate_still_fails_a_right_unrecorded_value(register):
    # Arrange
    register(False, **LOCATED)
    # Act
    row = clew.verify_all_claims(strict=True).claims[0]
    # Assert
    assert (row.outcome, row.severity) == ("NO_LINEAGE", "error")


@pytest.mark.parametrize(
    "args",
    [["verify"], ["verify", "--strict"], ["verify", "--level", "2"]],
)
def test_json_of_verify_carries_the_facts(register, args):
    # Arrange
    register(False, **LOCATED)
    # Act
    payload = json.loads(CliRunner().invoke(main, [*args, "--json"]).stdout)
    # Assert
    assert payload["claims"][0]["facts"] == {
        "value": "matches",
        "record": "none known",
        "sentence": RIGHT_BUT_UNRECORDED,
    }


@pytest.mark.parametrize("args", [["verify", "--strict"], ["claim", "verify", "c1"]])
def test_text_output_shows_the_sentence(register, args):
    # Arrange
    register(False, **LOCATED)
    # Act
    result = CliRunner().invoke(main, args)
    # Assert
    assert RIGHT_BUT_UNRECORDED in result.output


@pytest.fixture
def from_a_table(isolated_store, tmp_path):
    """Claim ``c1`` on a result that a recorded run computed from ``table.csv``."""
    with contextlib.chdir(tmp_path):
        (tmp_path / ".git").mkdir(exist_ok=True)
        table, script, out = (tmp_path / n for n in ("table.csv", "make.py", "out.json"))
        table.write_text("0.91\n")
        script.write_text("# make\n")
        out.write_text(json.dumps({"auc": 0.91}))
        tracker = SessionTracker("made", script_path=str(script))
        tracker.record_input(table)
        tracker.record_output(out)
        tracker.finalize(status="success", exit_code=0)
        paper = tmp_path / "paper.tex"
        paper.write_text("AUC 0.91\n")
        clew.add_claim(
            str(paper), line_number=1, claim_id="c1", claim_type="value",
            claim_value="0.91", source_file=str(out), **LOCATED,
        )  # fmt: skip
        yield table


def test_a_changed_table_behind_a_number_is_named(from_a_table):
    # Arrange
    from_a_table.write_text("0.19\n")
    # Act
    result = CliRunner().invoke(main, ["verify"])
    # Assert
    assert "changed since the record: table.csv\n" in result.output


def test_a_removed_table_behind_a_number_is_named(from_a_table):
    # Arrange
    from_a_table.unlink()
    # Act
    found = clew.verify_all_claims().to_dict()["claims"][0]["changed_files"]
    # Assert
    assert found == [{"path": "table.csv", "role": "input", "change": "missing"}]


def test_an_unchanged_history_names_no_file(from_a_table):
    # Arrange
    # Act
    claim = clew.verify_all_claims().to_dict()["claims"][0]
    # Assert
    assert (claim["outcome"], "changed_files" in claim) == ("OK", False)

# EOF
