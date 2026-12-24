"""clew per-claim outcome -> contract state, reason and provider_status."""

from __future__ import annotations

import pytest
from scitex_clew._evidence_provider import OUTCOME_STATES, classify_outcome

#: The full outcome table: name -> (state, reason, code).
OUTCOME_TABLE = {
    "OK": ("supported", "the source and the run behind it are as recorded", 0),
    "VALUE_MISMATCH": (
        "not_supported",
        "value in source differs from the stated value",
        21,
    ),
    "HASH_MISMATCH": (
        "not_supported",
        "source changed after the claim was registered",
        12,
    ),
    "STALE_LINEAGE": (
        "not_supported",
        "source changed after the run (an input, script or run changed)",
        18,
    ),
    "EXTERNAL_MISSING": (
        "not_supported",
        "an input from outside the project is absent here, so the run cannot "
        "be checked",
        22,
    ),
    "ENV_NOT_REPRODUCIBLE": (
        "not_supported",
        "the recorded software environment cannot be reproduced from the record",
        23,
    ),
    "SOURCE_MISSING": ("not_supported", "the source file is missing", 11),
    "VERIFY_ERROR": ("not_supported", "verification could not complete", 19),
    "UNSOURCED": ("not_supported", "the lineage reaches no registered source", 17),
    "VALUE_UNCHECKED": ("not_checkable", "no locator, value not checked", 24),
    "CHILD_PROCESS_UNRECORDED": (
        "not_checkable",
        "a run started another program, and the files it read were not recorded",
        31,
    ),
    "READ_UNRECORDED": (
        "not_checkable",
        "a run read a file that could not be recorded",
        32,
    ),
    "NO_LINEAGE": (
        "no_evidence_graph",
        "no evidence graph: the source has no recorded computation behind it",
        13,
    ),
    "UNVERIFIED": (
        "no_evidence_graph",
        "no evidence graph: no source is linked to the claim",
        10,
    ),
}


@pytest.mark.parametrize("outcome", sorted(OUTCOME_TABLE))
def test_outcome_maps_to_state_reason_and_clew_code(outcome):
    # Arrange
    state, reason, code = OUTCOME_TABLE[outcome]
    # Act
    result = classify_outcome(outcome, [])
    # Assert
    assert result == (state, reason, {"name": outcome, "code": code})


def test_value_mismatch_reason_is_read_from_clews_detail():
    # Arrange
    details = ["value[.]: claimed 3 vs source 2"]
    # Act
    _state, reason, _status = classify_outcome("VALUE_MISMATCH", details)
    # Assert
    assert reason == "value in source differs: 2 in source vs 3 stated"


def test_only_ok_maps_to_supported():
    # Arrange
    table = OUTCOME_STATES
    # Act
    supported = [name for name, (state, _) in table.items() if state == "supported"]
    # Assert
    assert supported == ["OK"]


def test_unknown_outcome_is_never_supported():
    # Arrange
    outcome = "SOMETHING_NEW"
    # Act
    result = classify_outcome(outcome)
    # Assert
    assert result == (
        "not_supported",
        "clew reported SOMETHING_NEW",
        {"name": "SOMETHING_NEW", "code": None},
    )


def test_value_mismatch_without_parsable_detail_uses_the_generic_reason():
    # Arrange
    details = ["unrelated detail"]
    # Act
    _state, reason, _status = classify_outcome("VALUE_MISMATCH", details)
    # Assert
    assert reason == "value in source differs from the stated value"


def test_unchecked_value_on_a_cited_page_names_the_page():
    # Arrange
    details = [
        "value[.]: value unchecked: 1.2 is cited to page 4 of release.pdf; values "
        "are not read from PDF pages"
    ]
    # Act
    state, reason, _ = classify_outcome("VALUE_UNCHECKED", details)
    # Assert
    assert (state, reason) == (
        "not_checkable",
        "cites page 4; the value was not read from the page",
    )


def test_a_claim_resting_on_others_is_not_said_to_be_judged_itself():
    # Arrange
    details = ["All 3 support(s) verify"]
    # Act
    _state, reason, _status = classify_outcome("OK", details)
    # Assert
    assert reason.endswith("the statement itself was not judged")


def test_a_claim_with_its_own_source_keeps_the_general_reason():
    # Arrange
    details = ["Source hash matches", "All 3 support(s) verify"]
    # Act
    _state, reason, _status = classify_outcome("OK", details)
    # Assert
    assert reason == "the source and the run behind it are as recorded"


def test_a_value_read_from_its_source_again_is_said_to_check_out():
    # Arrange
    details = ["Source hash matches", "value[AUC]: claimed '0.8' vs source 0.8 (exact match)"]
    # Act
    _state, reason, _status = classify_outcome("OK", details)
    # Assert
    assert reason == "value and sources check out against the recorded run"


def test_a_text_that_states_its_registered_value_is_not_a_value_read_again():
    # Arrange
    details = ["value[text]: claim text '0.8' states the registered value 0.8 (as 0.8)"]
    # Act
    _state, reason, _status = classify_outcome("OK", details)
    # Assert
    assert reason == "the source and the run behind it are as recorded"
