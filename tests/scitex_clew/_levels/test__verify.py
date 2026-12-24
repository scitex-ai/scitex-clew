#!/usr/bin/env python3
"""verify_levels on the real evidence project (real sessions + store, no mocks).

The project plants one claim per outcome; each must get the verdict that says
honestly what the check showed: a changed or unrecorded source is
``unverifiable`` (the link cannot be proven), never ``contradicted``.
"""

from __future__ import annotations

import pytest

import scitex_clew as clew

#: claim_id -> (verdict, achieved level) under verify_levels(2, strict=True).
EXPECTED = {
    "auc": ("verified", 2),  # value re-read through its locator
    "accuracy": ("verified", 1),  # link holds, value not re-read
    "n_rows": ("contradicted", 2),  # re-read value differs
    "calib": ("unverifiable", 0),  # no computation recorded
    "budget": ("unverifiable", 0),  # source changed since registration
    "cohort2": ("unverifiable", 0),  # upstream input changed
}


@pytest.fixture(scope="module")
def by_id(clew_project):
    with clew.project_root(clew_project):
        result = clew.verify_levels(2, strict=True)
    return {c["claim_id"]: c for c in result["claims"]}


@pytest.mark.parametrize("claim_id", sorted(EXPECTED))
def test_each_planted_outcome_gets_its_verdict(by_id, claim_id):
    # Arrange
    entry = by_id[claim_id]
    # Act
    got = (entry["verdict"], entry["achieved_level"])
    # Assert
    assert got == EXPECTED[claim_id]


def test_changed_source_label_is_honest(by_id):
    # Arrange
    entry = by_id["budget"]
    # Act
    text = entry["label"]["ja"]
    # Assert
    assert text == "つながりを確認できません（元資料が変わった）。結果が誤りとは限りません"


def test_value_mismatch_label_says_results_differ(by_id):
    # Arrange
    entry = by_id["n_rows"]
    # Act
    text = entry["label"]["ja"]
    # Assert
    assert text == "結果が一致しません（元資料の値が記載と異なる）"


def test_unlocated_value_marks_level_two_not_checkable(by_id):
    # Arrange
    entry = by_id["accuracy"]
    # Act
    steps = {s["level"]: s["status"] for s in entry["steps"]}
    # Assert
    assert steps == {1: "done", 2: "not_checkable"}


def test_verdict_history_records_level_and_time(clew_project, by_id):
    # Arrange
    claim_id = "auc"
    # Act
    with clew.project_root(clew_project):
        latest = clew.claim_level_history(claim_id)[0]
    # Assert
    assert (latest["level"], latest["status"], bool(latest["verified_at"])) == (
        "L2",
        "verified",
        True,
    )


def test_strict_value_unchecked_keeps_gate_severity_error(by_id):
    # Arrange: the link holds (verified L1) but --strict refuses an
    # un-re-read value, exactly as plain `clew verify --strict` does
    entry = by_id["accuracy"]
    # Act
    got = (entry["verdict"], entry["gate_severity"])
    # Assert
    assert got == ("verified", "error")


def test_ok_is_never_weaker_than_the_gate(clew_project):
    # Arrange
    with clew.project_root(clew_project):
        result = clew.verify_levels(1, strict=True, record=False)
    # Act
    got = (result["gate"]["ok"], result["ok"])
    # Assert
    assert got == (False, False)


def test_level_four_rebuild_is_reported_unavailable(clew_project):
    # Arrange
    with clew.project_root(clew_project):
        result = clew.verify_levels(4, strict=True, record=False)
    calib = next(c for c in result["claims"] if c["claim_id"] == "calib")
    # Act
    steps = {s["level"]: s["status"] for s in calib["steps"]}
    # Assert
    assert (steps[3], steps[4]) == ("skipped", "unavailable")


def test_level_outside_the_ladder_is_refused():
    # Arrange
    bad_level = 5
    # Act
    def run():
        clew.verify_levels(bad_level)

    # Assert
    with pytest.raises(ValueError):
        run()


def _claim(**source):
    return clew.Claim(
        claim_id="c",
        file_path="paper.tex",
        line_number=1,
        claim_type="text",
        claim_value="Both arms agree.",
        source_session=None,
        source_file=source.get("source_file"),
        source_hash=None,
        source_references=source.get("source_references"),
    )


def test_a_sentence_resting_on_claims_is_not_said_to_be_judged_itself():
    # Arrange
    sentence = _claim()
    # Act
    reason = clew.verdict_of(sentence, "OK")["reason"]["en"]
    # Assert
    assert reason.endswith("the statement itself was not judged")


@pytest.mark.parametrize(
    "source",
    [{"source_file": "fit.json"}, {"source_references": [{"source_file": "fit.json"}]}],
    ids=["one-file", "references"],
)
def test_a_statement_with_its_own_source_keeps_the_link_reason(source):
    # Arrange
    claim = _claim(**source)
    # Act
    reason = clew.verdict_of(claim, "OK")["reason"]["en"]
    # Assert
    assert reason == "the link to the recorded source holds"
