#!/usr/bin/env python3
"""The first commit that holds a file as it is now (real repositories, no mocks)."""

from __future__ import annotations

import pytest

from scitex_clew._git._first import first_commit

from ._repo import commit, git, make_repo, plain_project


@pytest.fixture
def repo(tmp_path):
    return make_repo(tmp_path)


def test_the_commit_that_brought_the_present_content_is_named(repo):
    # Arrange
    path = repo / "data" / "input.csv"
    path.write_text("x,y\n3,4\n")
    second = commit(repo, "second", "data/input.csv")
    (repo / "other.txt").write_text("x")
    commit(repo, "third", "other.txt")
    # Act
    found = first_commit(path)
    # Assert
    date = git(repo, "log", "-1", "--format=%cI", second)
    assert (found.commit, found.date, found.shallow) == (second, date, False)


def test_content_that_came_back_is_as_old_as_its_first_commit(repo):
    # Arrange
    path = repo / "data" / "input.csv"
    first, before = git(repo, "rev-parse", "HEAD"), path.read_text()
    path.write_text("changed\n")
    commit(repo, "changed", "data/input.csv")
    path.write_text(before)
    commit(repo, "back", "data/input.csv")
    # Act
    found = first_commit(path)
    # Assert
    assert found.commit == first


def test_content_that_is_not_committed_has_no_commit(repo):
    # Arrange
    path = repo / "data" / "input.csv"
    path.write_text("new\n")
    # Act
    found = first_commit(path)
    # Assert
    assert (found.commit, found.date) == (None, None)


def test_a_clone_without_its_whole_history_says_so(repo, tmp_path):
    # Arrange
    (repo / "other.txt").write_text("x")
    commit(repo, "second", "other.txt")
    git(tmp_path, "clone", "-q", "--depth", "1", f"file://{repo}", "short")
    # Act
    found = first_commit(tmp_path / "short" / "data" / "input.csv")
    # Assert
    assert found.shallow is True


def test_outside_git_there_is_nothing_to_say(tmp_path):
    # Arrange
    path = plain_project(tmp_path) / "data" / "input.csv"
    # Act
    found = first_commit(path)
    # Assert
    assert found is None


# EOF
