#!/usr/bin/env python3
"""`clew git state` / `clew git verify` in a real child process (no mocks)."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from tests.scitex_clew._git._repo import make_repo, record_run


def _clew(root, *args):
    return subprocess.run(
        [sys.executable, "-m", "scitex_clew", "git", *args],
        cwd=root,
        env=dict(os.environ),
        capture_output=True,
        text=True,
        timeout=300,
    )


@pytest.fixture
def project(tmp_path):
    root = make_repo(tmp_path)
    record_run(root)
    return root


def test_git_state_json_names_the_branch(project):
    # Arrange
    args = ("state", str(project), "--json")
    # Act
    run = _clew(project, *args)
    # Assert
    assert json.loads(run.stdout)["branch"] == "main"


def test_git_verify_json_counts_unchanged_files(project):
    # Arrange
    args = ("verify", "s1", "--json")
    # Act
    run = _clew(project, *args)
    # Assert
    assert (run.returncode, json.loads(run.stdout)["counts"]["unchanged"]) == (0, 2)


def test_git_verify_exits_one_on_changed_content(project):
    # Arrange
    (project / "data" / "input.csv").write_text("changed\n")
    # Act
    run = _clew(project, "verify", "s1")
    # Assert
    assert (run.returncode, "content_changed" in run.stdout) == (1, True)
