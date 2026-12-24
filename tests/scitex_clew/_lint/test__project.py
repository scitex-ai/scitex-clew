#!/usr/bin/env python3
"""``lint_project``: the linter over a project, and which claims a finding touches.

A real project on disk, real runs and claims in a real store, the installed
linter. No mocks.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import scitex_clew as clew
import scitex_dev

from .conftest import CLEAN, ERROR, WARNING

SCRIPT = "scripts/rows/count_rows.py"
OTHER = "scripts/rows/plot_rows.py"


def _notebook(*cells):
    return json.dumps(
        {"cells": [{"cell_type": "code", "source": cell} for cell in cells]}
    )


def _lint_in_child(project, first_on_path):
    """The report of a Python process that imports from ``first_on_path`` first."""
    paths = [str(first_on_path), *(p for p in sys.path if p)]
    code = (
        "import json, sys, scitex_clew as clew; "
        "print(json.dumps(clew.lint_project(project_root=sys.argv[1])))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(project.root)],
        env={**os.environ, "PYTHONPATH": os.pathsep.join(paths)},
        capture_output=True,
        text=True,
        timeout=120,
    )
    return json.loads(done.stdout.splitlines()[-1])


def test_clean_project_is_ok(project):
    # Arrange
    project.write(SCRIPT, CLEAN)
    project.claim(SCRIPT)
    # Act
    report = project.lint()
    # Assert
    assert (report["ok"], report["status"]) == (True, "checked")


def test_error_behind_a_claim_is_not_ok(project):
    # Arrange
    project.write(SCRIPT, ERROR)
    project.claim(SCRIPT)
    # Act
    report = project.lint()
    # Assert
    assert report["ok"] is False


def test_error_names_its_file_line_and_every_claim(project):
    # Arrange
    project.write(SCRIPT, ERROR)
    project.claim(SCRIPT, "count")
    project.claim(SCRIPT, "total")
    # Act
    error = project.lint()["errors"][0]
    # Assert
    assert (error["file"], error["line"], sorted(error["claims"])) == (
        SCRIPT,
        14,
        ["count", "total"],
    )


def test_error_in_another_file_is_only_counted(project):
    # Arrange
    project.write(SCRIPT, CLEAN)
    project.write(OTHER, ERROR)
    project.claim(SCRIPT)
    # Act
    report = project.lint()
    # Assert
    assert (report["ok"], report["other_files"]["errors"], report["errors"]) == (
        True,
        1,
        [],
    )


def test_warning_behind_a_claim_is_counted_and_ok(project):
    # Arrange
    project.write(SCRIPT, WARNING)
    project.claim(SCRIPT)
    # Act
    report = project.lint()
    # Assert
    assert (report["ok"], report["behind_claims"]) == (
        True,
        {"files": 1, "errors": 0, "warnings": 1},
    )


def test_module_that_the_run_loaded_is_behind_the_claim(project):
    # Arrange
    project.write(SCRIPT, CLEAN)
    module = project.write("scripts/rows/read_rows.py", ERROR)
    project.claim(SCRIPT, loaded=[module])
    # Act
    report = project.lint()
    # Assert
    assert [e["file"] for e in report["errors"]] == ["scripts/rows/read_rows.py"]


def test_project_without_python_is_not_checked(project):
    # Arrange
    expected = "not_checked"
    # Act
    report = project.lint()
    # Assert
    assert (report["status"], report["ok"]) == (expected, False)


def test_syntax_error_is_not_clean(project):
    # Arrange
    project.write(SCRIPT, "def main(:\n")
    project.claim(SCRIPT)
    # Act
    report = project.lint()
    # Assert
    assert (report["status"], report["unreadable"][0]["file"]) == ("incomplete", SCRIPT)


def test_file_that_is_not_text_is_not_clean(project):
    # Arrange
    project.write(SCRIPT, CLEAN)
    project.claim(SCRIPT)
    (project.root / OTHER).write_bytes(b"\xff\xfe\x00")
    # Act
    report = project.lint()
    # Assert
    assert report["status"] == "incomplete"


def test_notebook_cell_the_linter_skips_is_not_clean_behind_a_claim(project):
    # Arrange
    project.write("rows.ipynb", _notebook("x = 1", "%matplotlib inline\nopen('a')"))
    project.claim("rows.ipynb")
    # Act
    report = project.lint()
    # Assert
    assert (report["ok"], report["unreadable"][0]["reason"]) == (
        False,
        "not plain Python in cell 1",
    )


def test_notebook_cell_the_linter_skips_elsewhere_is_only_listed(project):
    # Arrange
    project.write(SCRIPT, CLEAN)
    project.claim(SCRIPT)
    project.write("rows.ipynb", _notebook("%matplotlib inline\nopen('a')"))
    # Act
    report = project.lint()
    # Assert
    assert (report["ok"], len(report["unreadable"])) == (True, 1)


def test_cell_of_magics_alone_holds_nothing_to_check(project):
    # Arrange
    project.write("rows.ipynb", _notebook("%matplotlib inline\n!pip list", "x = 1"))
    project.claim("rows.ipynb")
    # Act
    report = project.lint()
    # Assert
    assert report["unreadable"] == []


def test_excluded_script_behind_the_only_claim_is_not_clean(project):
    # Arrange
    project.write(SCRIPT, ERROR)
    project.write("analysis.py", CLEAN)
    project.write("pyproject.toml", '[tool.scitex-dev.linter]\nexclude_dirs = ["rows"]\n')
    project.claim(SCRIPT)
    # Act
    report = project.lint()
    # Assert
    assert (report["status"], report["left_out"][0]["file"]) == ("incomplete", SCRIPT)


def test_claim_without_a_recorded_script_is_named(project):
    # Arrange
    project.write(SCRIPT, CLEAN)
    source = project.write("hand.json", '{"n": 3}')
    with clew.project_root(project.root):
        clew.add_claim(
            file_path=str(project.root / "paper.tex"),
            claim_type="value",
            claim_id="hand",
            claim_value="3",
            source_file=str(source),
        )
    # Act
    report = project.lint()
    # Assert
    assert (report["claims_without_script"], report["status"]) == (
        ["hand"],
        "incomplete",
    )


def test_unusable_linter_configuration_is_not_checked(project):
    # Arrange
    project.write(SCRIPT, CLEAN)
    project.write("pyproject.toml", "[tool.scitex-dev.linter]\nno_such_option = 1\n")
    # Act
    report = project.lint()
    # Assert
    assert (report["status"], "no_such_option" in report["reason"]) == (
        "not_checked",
        True,
    )


def test_linter_that_cannot_be_imported_is_not_checked(project, tmp_path):
    # Arrange: the installed scitex_dev as a tree of links, without its linter
    project.write(SCRIPT, CLEAN)
    package = tmp_path / "site" / "scitex_dev"
    package.mkdir(parents=True)
    for entry in Path(scitex_dev.__file__).parent.iterdir():
        if entry.name not in ("linter", "__pycache__"):
            (package / entry.name).symlink_to(entry)
    # Act
    report = _lint_in_child(project, tmp_path / "site")
    # Assert
    assert (report["status"], report["reason"]) == (
        "not_checked",
        "ModuleNotFoundError: No module named 'scitex_dev.linter'",
    )


def test_missing_rule_package_is_not_checked(project, tmp_path):
    # Arrange: an installed distribution announces rules that it does not ship
    project.write(SCRIPT, CLEAN)
    dist = tmp_path / "site" / "gone_rules-1.0.dist-info"
    dist.mkdir(parents=True)
    (dist / "METADATA").write_text("Metadata-Version: 2.1\nName: gone-rules\nVersion: 1.0\n")
    (dist / "entry_points.txt").write_text(
        "[scitex_dev.linter.plugins]\ngone = gone_rules._linter_plugin:get_plugin\n"
    )
    # Act
    report = _lint_in_child(project, tmp_path / "site")
    # Assert
    assert (report["status"], "gone_rules" in report["reason"]) == ("not_checked", True)


# EOF
