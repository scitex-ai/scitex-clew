#!/usr/bin/env python3
"""``clew verify --lint``: the section, the exit code and the JSON.

A real project on disk, real runs and claims in a real store, the installed
linter. No mocks.
"""

from __future__ import annotations

import json

import pytest
import scitex_clew as clew
from click.testing import CliRunner
from scitex_clew._cli import _exit_codes as codes
from scitex_clew._cli._main import main

from .._lint.conftest import CLEAN, ERROR, WARNING, project  # noqa: F401

SCRIPT = "scripts/rows/count_rows.py"
OTHER = "scripts/rows/plot_rows.py"


def _verify(project, *options):  # noqa: F811
    with clew.project_root(project.root):
        return CliRunner().invoke(main, ["verify", *options])


def _json(project, *options):  # noqa: F811
    return json.loads(_verify(project, "--json", *options).stdout)


@pytest.fixture
def clean(project):  # noqa: F811
    project.write(SCRIPT, CLEAN)
    project.claim(SCRIPT)
    return project


@pytest.fixture
def faulty(project):  # noqa: F811
    project.write(SCRIPT, ERROR)
    project.claim(SCRIPT)
    return project


def test_strict_fails_on_an_error_behind_a_claim(faulty):
    # Arrange
    expected = codes.LINT_ERROR
    # Act
    result = _verify(faulty, "--strict", "--lint")
    # Assert
    assert result.exit_code == expected


def test_without_strict_the_error_is_a_warning(faulty):
    # Arrange
    expected = codes.OK
    # Act
    result = _verify(faulty, "--lint")
    # Assert
    assert (result.exit_code, "warnings (tolerated): LINT_ERROR" in result.stdout) == (
        expected,
        True,
    )


def test_strict_passes_with_the_error_in_another_file(clean):
    # Arrange
    clean.write(OTHER, ERROR)
    # Act
    result = _verify(clean, "--strict", "--lint")
    # Assert
    assert result.exit_code == codes.OK


def test_strict_passes_with_a_warning_behind_a_claim(project):  # noqa: F811
    # Arrange
    project.write(SCRIPT, WARNING)
    project.claim(SCRIPT)
    # Act
    result = _verify(project, "--strict", "--lint")
    # Assert
    assert result.exit_code == codes.OK


def test_strict_passes_a_clean_project(clean):
    # Arrange
    expected = codes.OK
    # Act
    result = _verify(clean, "--strict", "--lint")
    # Assert
    assert result.exit_code == expected


def test_strict_fails_when_a_file_does_not_parse(clean):
    # Arrange
    clean.write(OTHER, "def main(:\n")
    # Act
    result = _verify(clean, "--strict", "--lint")
    # Assert
    assert result.exit_code == codes.LINT_ERROR


def test_strict_fails_when_nothing_was_checked(clean):
    # Arrange
    clean.write("pyproject.toml", "[tool.scitex-dev.linter]\nno_such_option = 1\n")
    # Act
    result = _verify(clean, "--strict", "--lint")
    # Assert
    assert (result.exit_code, "lint: NOT CHECKED" in result.stdout) == (
        codes.LINT_ERROR,
        True,
    )


def test_a_finding_on_a_claim_keeps_its_exit_code(faulty):
    # Arrange
    faulty.write("count.json", '{"n": 4}')
    # Act
    result = _verify(faulty, "--strict", "--lint")
    # Assert
    assert result.exit_code == codes.HASH_MISMATCH


def test_project_config_can_accept_lint_errors(faulty):
    # Arrange
    faulty.write(".scitex/clew/config.yaml", "verify: {severity: {lint_error: warning}}\n")
    # Act
    result = _verify(faulty, "--strict", "--lint")
    # Assert
    assert result.exit_code == codes.OK


def test_section_names_file_line_rule_and_claim(faulty):
    # Arrange
    start = f"  [!!] {SCRIPT}:14 STX-PA002 "
    # Act
    lines = _verify(faulty, "--lint").stdout.splitlines()
    # Assert
    assert [x for x in lines if x.startswith(start) and x.endswith("(claim count)")]


def test_other_files_are_a_count_and_a_command(clean):
    # Arrange
    clean.write(OTHER, ERROR)
    # Act
    section = _verify(clean, "--lint").stdout.splitlines()[-3:]
    # Assert
    assert section == [
        "  behind claims: 1 file(s) checked, 0 error(s), 0 warning(s)",
        "  other files:   1 file(s) checked, 1 error(s), 0 warning(s)",
        f"  all findings: scitex-dev linter validate-files {clean.root}",
    ]


def _waived(project, comment):  # noqa: F811
    project.write(SCRIPT, ERROR.replace(".close()", f".close()  # {comment}"))
    project.claim(SCRIPT)
    return _verify(project, "--strict", "--lint")


def test_strict_passes_a_waived_error(project):  # noqa: F811
    # Arrange
    expected = codes.OK
    # Act
    result = _waived(project, "stx-allow: STX-PA002")
    # Assert
    assert result.exit_code == expected


@pytest.mark.parametrize(
    "comment, shown",
    [
        ("stx-allow: STX-PA002  (reason: a lock file)", "a lock file"),
        ("stx-allow: STX-PA002", "NO REASON GIVEN"),
    ],
)
def test_section_shows_a_waiver_with_its_reason(project, comment, shown):  # noqa: F811
    # Arrange
    line = f"  [ex] {SCRIPT}:14 STX-PA002 waived: {shown} (claim count)"
    # Act
    result = _waived(project, comment)
    # Assert
    assert line in result.stdout.splitlines()


def test_section_shows_rules_switched_off(clean):
    # Arrange
    clean.write("pyproject.toml", '[tool.scitex-dev.linter]\ndisable = ["STX-PA002"]\n')
    # Act
    result = _verify(clean, "--strict", "--lint")
    # Assert
    assert (
        "  [ex] by configuration: 1 rule(s) switched off (STX-PA002)"
        in result.stdout.splitlines()
    )


def test_lint_adds_its_section_after_unchanged_claims(clean):
    # Arrange
    plain = _verify(clean).stdout
    # Act
    linted = _verify(clean, "--lint").stdout
    # Assert
    assert linted.startswith(plain + "lint (scitex-dev ")


def test_output_without_lint_does_not_mention_it(faulty):
    # Arrange
    keys = ('"lint"', "lint_error")
    # Act
    payload = _verify(faulty, "--strict", "--json").stdout
    # Assert
    assert [key for key in keys if key in payload.lower()] == []


def test_json_adds_one_key(clean):
    # Arrange
    plain = _json(clean)
    # Act
    linted = _json(clean, "--lint")
    # Assert
    assert set(linted) - set(plain) == {"lint"}


def test_json_holds_groups_errors_and_versions(faulty):
    # Arrange
    expected = {
        "behind_claims": {"files": 1, "errors": 1, "warnings": 0},
        "other_files": {"files": 0, "errors": 0, "warnings": 0},
        "rules": ["STX-PA002"],
        "versions": True,
    }
    # Act
    lint = _json(faulty, "--lint")["lint"]
    # Assert
    assert {
        "behind_claims": lint["behind_claims"],
        "other_files": lint["other_files"],
        "rules": [e["rule"] for e in lint["errors"]],
        "versions": bool(lint["scitex_dev"] and lint["rule_packages"]["scitex-io"]),
    } == expected


@pytest.mark.parametrize("extra", [["S-count"], ["--level", "2"]])
def test_lint_refuses_what_it_would_ignore(clean, extra):
    # Arrange
    usage_error = 2
    # Act
    result = _verify(clean, "--lint", *extra)
    # Assert
    assert result.exit_code == usage_error


# EOF
