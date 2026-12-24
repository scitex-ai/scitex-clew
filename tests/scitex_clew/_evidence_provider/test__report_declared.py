"""A step declared by hand is said in the evidence report (contract 1.7.0).

The run behind claim ``auc`` is declared for real (``declare_exception``) in
the module's own store; no mocks.
"""

from __future__ import annotations

import jsonschema
import pytest

from scitex_clew._evidence_provider import EvidenceEntry, load_schema

WHY = "copied by hand from the notebook"


@pytest.fixture(scope="module")
def before(clew_project):
    """The report while no step is declared; ``far`` rests on ``near``, that on ``auc``."""
    from scitex_clew import add_claim

    # A sentence may rest on numbers only, so the one in between is a number.
    for claim_id, line, kind, text, below in (
        ("near", 20, "value", "0.91", "auc"),
        ("far", 21, "text", "the classifier works", "near"),
    ):
        add_claim(
            project_root=str(clew_project),
            file_path="paper/paper.tex",
            claim_type=kind,
            line_number=line,
            claim_id=claim_id,
            claim_value=text,
            supports=[below],
        )
    return EvidenceEntry.adapter.evidence_report(str(clew_project), None, {})


@pytest.fixture(scope="module")
def declared(before, clew_project):
    """The report after every recorded run was declared by hand."""
    from scitex_clew._db import get_db
    from scitex_clew._db._paths import project_root
    from scitex_clew._offline._declare import declare_exception

    with project_root(clew_project):
        for run in get_db().list_runs():
            declare_exception(run["session_id"], WHY)
    return EvidenceEntry.adapter.evidence_report(str(clew_project), None, {})


def _claim(report, claim_id):
    return next(c for c in report["claims"] if c["claim_id"] == claim_id)


def test_without_a_declared_step_the_key_is_absent(before):
    # Arrange
    claims = before["claims"]
    # Act
    having = [c["claim_id"] for c in claims if "declared_exception" in c]
    # Assert
    assert having == []


def test_the_claim_carries_the_reason_and_the_step(declared):
    # Arrange
    claim = _claim(declared, "auc")
    # Act
    block = claim["declared_exception"]
    # Assert
    assert block == {"reason": WHY, "steps": ["scripts/compute.py"]}


def test_the_state_stays_for_an_older_reader(declared):
    # Arrange
    claim = _claim(declared, "auc")
    # Act: on some machines a note on the software environment follows.
    said = (claim["state"], claim["reason"].split("; ")[:2])
    # Assert
    assert said == (
        "supported",
        ["value matches", "one step was declared by hand and not re-run"],
    )


@pytest.mark.parametrize("claim_id", ["near", "far"])
def test_a_claim_resting_on_it_is_declared_too(declared, claim_id):
    # Arrange
    claim = _claim(declared, claim_id)
    # Act
    said = (claim["state"], claim.get("declared_exception"))
    # Assert
    assert said == ("supported", {"reason": WHY, "steps": ["scripts/compute.py"]})


def test_a_failing_claim_keeps_its_own_reason(declared):
    # Arrange
    claim = _claim(declared, "n_rows")
    # Act
    said = (claim["state"], claim["reason"])
    # Assert
    assert said == ("not_supported", "value in source differs: 2 in source vs 3 stated")


def test_the_report_conforms_to_the_schema(declared):
    # Arrange
    validator = jsonschema.Draft202012Validator(load_schema())
    # Act
    errors = [e.message for e in validator.iter_errors(declared)]
    # Assert
    assert errors == []
