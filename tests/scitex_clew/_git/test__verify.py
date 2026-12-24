#!/usr/bin/env python3
"""verify_git tells recommitted (same bytes, new commit) from changed (no mocks)."""

from __future__ import annotations

import shutil

import pytest

import scitex_clew as clew

from ._repo import (
    commit,
    file_statuses,
    git,
    make_repo,
    plain_project,
    record_run,
    verify,
)


def test_untouched_run_verifies_unchanged(tmp_path):
    # Arrange
    root = make_repo(tmp_path)
    record_run(root)
    # Act
    result = verify(root)
    # Assert
    assert file_statuses(result) == {
        "data/input.csv": "unchanged",
        "out/result.csv": "unchanged",
    }


@pytest.fixture
def rewritten(tmp_path):
    """A run, then its input's commit amended away (gc'd) and its output
    committed after the run: same bytes, new commits."""
    root = make_repo(tmp_path)
    old_head = git(root, "rev-parse", "HEAD")
    record_run(root)
    git(root, "commit", "-q", "--amend", "-m", "rewritten history")
    commit(root, "add result", "out/result.csv")
    git(root, "reflog", "expire", "--expire=now", "--all")
    git(root, "gc", "-q", "--prune=now")
    result = verify(root)
    files = {f["relative_path"]: f for f in result["sessions"][0]["files"]}
    return result, files, old_head


def test_same_bytes_with_new_commits_are_recommitted(rewritten):
    # Arrange
    result, _, _ = rewritten
    # Act
    statuses = file_statuses(result)
    # Assert
    assert statuses == {"data/input.csv": "recommitted", "out/result.csv": "recommitted"}


def test_recommitted_run_still_verifies_ok(rewritten):
    # Arrange
    result, _, _ = rewritten
    # Act
    ok = (result["ok"], result["sessions"][0]["status"], result["sessions"][0]["head_moved"])
    # Assert
    assert ok == (True, "recommitted", True)


def test_rewritten_commit_is_reported_gone(rewritten):
    # Arrange
    _, files, old_head = rewritten
    # Act
    entry = files["data/input.csv"]
    # Assert
    assert (entry["recorded_commit"], entry["recorded_commit_exists"]) == (old_head, False)


def test_output_committed_after_the_run_changes_state(rewritten):
    # Arrange
    _, files, _ = rewritten
    # Act
    entry = files["out/result.csv"]
    # Assert
    assert (entry["recorded_state"], entry["current_state"]) == ("untracked", "clean")


def test_changed_and_deleted_files_fail_verification(tmp_path):
    # Arrange
    root = make_repo(tmp_path)
    out = record_run(root)
    (root / "data" / "input.csv").write_text("x,y\n1,999\n")
    out.unlink()
    # Act
    result = verify(root)
    # Assert
    assert (result["ok"], file_statuses(result)) == (
        False,
        {"data/input.csv": "content_changed", "out/result.csv": "missing"},
    )


def test_moved_project_still_lines_up_commits(tmp_path):
    # Arrange: paths are repo-relative, so a rebased store still matches
    root = make_repo(tmp_path)
    record_run(root)
    moved = tmp_path / "moved"
    shutil.move(str(root), str(moved))
    with clew.project_root(moved):
        clew.rebase_store(str(root), str(moved))
    # Act
    result = verify(moved)
    # Assert
    assert file_statuses(result) == {
        "data/input.csv": "unchanged",
        "out/result.csv": "unchanged",
    }


def test_run_outside_git_is_not_recorded_but_ok(tmp_path):
    # Arrange
    plain = plain_project(tmp_path)
    record_run(plain, "s_plain")
    # Act
    result = verify(plain, "s_plain")
    # Assert
    assert (result["ok"], result["sessions"][0]["status"]) == (True, "not_recorded")
