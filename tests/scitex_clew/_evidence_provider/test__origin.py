#!/usr/bin/env python3
"""``origin``: a number in the text -> file, script and state, or "not known"."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from scitex_clew._cli import main
from scitex_clew._evidence_provider._origin import format_origin, origin


@pytest.fixture(scope="module")
def right(clew_project):
    return origin("0.91", project_root=clew_project)["matches"][0]


@pytest.mark.parametrize(
    ("asked", "claims"),
    [
        ("0.91", ["auc"]),
        ("0.910", ["auc"]),
        ("auc", ["auc"]),
        ("AUC = 0.91", ["auc"]),
        ("100", ["budget"]),
        ("0.9", []),
        ("42", []),
        ("nan", []),
    ],
)
def test_only_the_claims_that_hold_the_number_are_named(clew_project, asked, claims):
    # Arrange
    root = clew_project
    # Act
    found = origin(asked, project_root=root)
    # Assert
    assert [match["claim_id"] for match in found["matches"]] == claims


def test_a_number_nobody_registered_is_not_known(clew_project):
    # Arrange
    root = clew_project
    # Act
    found = origin("42", project_root=root)
    # Assert
    assert found == {"asked": "42", "known": False, "matches": []}


def test_the_answer_names_the_source_file(right):
    # Arrange
    source = right["source"]
    # Act
    file = source["file"]
    # Assert
    assert file == "results/results.json"


def test_the_answer_names_the_script_that_computed_it(right):
    # Arrange
    expected = "scripts/compute.py"
    # Act
    script = right["script"]
    # Assert
    assert script == expected


def test_the_answer_holds_no_folder_of_this_machine(right, clew_project):
    # Arrange
    parent = str(clew_project.parent)
    # Act
    text = json.dumps(right, default=str)
    # Assert
    assert parent not in text


def test_a_wrong_number_is_known_and_not_supported(clew_project):
    # Arrange
    root = clew_project
    # Act
    match = origin("n_rows", project_root=root)["matches"][0]
    # Assert
    assert match["state"] == "not_supported"


def test_a_value_typed_by_hand_has_no_script(clew_project):
    # Arrange
    root = clew_project
    # Act
    match = origin("calib", project_root=root)["matches"][0]
    # Assert
    assert match["script"] is None


def test_a_number_of_another_document_is_not_named(clew_project):
    # Arrange
    document = "paper/other.tex"
    # Act
    found = origin("0.91", document=document, project_root=clew_project)
    # Assert
    assert found["known"] is False


def test_an_empty_question_is_refused(clew_project):
    # Arrange
    root = clew_project
    # Act
    with pytest.raises(ValueError) as caught:
        origin(" ", project_root=root)
    # Assert
    assert "give a number" in str(caught.value)


def test_the_text_says_not_known():
    # Arrange
    found = {"asked": "42", "known": False, "matches": []}
    # Act
    text = format_origin(found)
    # Assert
    assert text == "42: not known. No registered claim holds it."


def test_the_command_fails_when_the_number_is_not_known(clew_project):
    # Arrange
    args = ["origin", "42", "--project-root", str(clew_project)]
    # Act
    result = CliRunner().invoke(main, args)
    # Assert
    assert result.exit_code == 1
