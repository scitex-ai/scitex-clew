#!/usr/bin/env python3
"""What the project told the linter to ignore is part of the report.

A real project on disk, real runs and claims in a real store, the installed
linter. No mocks.
"""

from __future__ import annotations

import json

import pytest

from .conftest import CLEAN, ERROR

SCRIPT = "scripts/rows/count_rows.py"
OTHER = "scripts/rows/plot_rows.py"


def _allow(comment):
    """The script with an error, and ``comment`` on its line."""
    return ERROR.replace(".close()", f".close()  # {comment}")


def _waived(project, text, script=SCRIPT):
    project.write(SCRIPT, CLEAN)
    project.write(script, text)
    project.claim(SCRIPT)
    return project.lint()["waived"]


def test_waiver_names_line_rule_reason_and_claims(project):
    # Arrange
    text = _allow("stx-allow: STX-PA002  (reason: a lock file)")
    # Act
    waived = _waived(project, text)
    # Assert
    assert waived["behind_claims"] == [
        {
            "file": SCRIPT,
            "line": 14,
            "rule": "STX-PA002",
            "severity": "error",
            "findings": 1,
            "whole_file": False,
            "reason": "a lock file",
            "claims": ["count"],
        }
    ]


@pytest.mark.parametrize(
    "comment, reason",
    [
        ("stx-allow: STX-PA002", None),
        ("stx-allow", None),
        ("stx-allow: STX-PA002 (a lock file)", "a lock file"),
        ("stx-allow: STX-PA002, STX-S008 Because it locks", "Because it locks"),
    ],
)
def test_reason_is_the_text_after_the_rules(project, comment, reason):
    # Arrange
    text = _allow(comment)
    # Act
    waived = _waived(project, text)
    # Assert
    assert [w["reason"] for w in waived["behind_claims"]] == [reason]


def test_whole_file_waiver_is_one_entry_at_its_comment(project):
    # Arrange
    twice = ERROR.replace("return 0", 'open("b.txt").close()\n    return 0')
    text = "# stx-allow-file: STX-PA002  (reason: locks)\n" + twice
    # Act
    entry = _waived(project, text)["behind_claims"][0]
    # Assert
    assert (entry["line"], entry["findings"], entry["whole_file"], entry["reason"]) == (
        1,
        2,
        True,
        "locks",
    )


def test_comment_that_hides_nothing_is_not_listed(project):
    # Arrange
    text = CLEAN.replace("return 0", "return 0  # stx-allow: STX-PA002")
    # Act
    waived = _waived(project, text)
    # Assert
    assert waived["behind_claims"] == []


def test_waiver_in_another_file_is_only_counted(project):
    # Arrange
    text = _allow("stx-allow: STX-PA002")
    # Act
    waived = _waived(project, text, script=OTHER)
    # Assert
    assert (waived["behind_claims"], waived["other_files"]) == ([], 1)


def test_waiver_in_a_notebook_is_listed(project):
    # Arrange
    cell = "import scitex as stx\nopen('a')  # stx-allow: STX-PA002 (a lock file)"
    cells = [{"cell_type": "code", "source": cell}]
    project.write("scripts/rows/rows.ipynb", json.dumps({"cells": cells}))
    project.claim("scripts/rows/rows.ipynb")
    # Act
    waived = project.lint()["waived"]["behind_claims"]
    # Assert
    assert [(w["line"], w["rule"], w["reason"]) for w in waived] == [
        (2, "STX-PA002", "a lock file")
    ]


def test_configuration_names_what_it_takes_out(project):
    # Arrange
    project.write(
        "pyproject.toml",
        "[tool.scitex-dev.linter]\n"
        'disable = ["STX-S006", "STX-NO-SUCH-RULE"]\n'
        'exclude_dirs = ["drafts"]\n'
        'library_dirs = ["src", "helpers"]\n'
        "[tool.scitex-dev.linter.per-rule-severity]\n"
        'STX-PA002 = "info"\n',
    )
    # Act
    waived = _waived(project, CLEAN)
    # Assert
    assert waived["configuration"] == {
        "rules_off": ["STX-S006"],
        "rules_lowered": ["STX-PA002"],
        "excluded": ["drafts"],
        "not_scripts": ["helpers"],
    }


def test_default_configuration_waives_nothing(project):
    # Arrange
    nothing = {"rules_off": [], "rules_lowered": [], "excluded": [], "not_scripts": []}
    # Act
    waived = _waived(project, CLEAN)
    # Assert
    assert waived["configuration"] == nothing


# EOF
