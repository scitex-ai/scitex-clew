#!/usr/bin/env python3
"""Git probes on real temporary repositories (no mocks)."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from scitex_clew._git._links import web_links
from scitex_clew._git._probe import commit_exists, file_states, repo_state

from ._repo import commit, git, make_repo


@pytest.fixture
def repo(tmp_path):
    return make_repo(tmp_path)


def test_repo_state_records_the_work_tree_root(repo):
    # Arrange
    inner = repo / "data"
    # Act
    state = repo_state(inner)
    # Assert
    assert state["root"] == str(repo)


def test_repo_state_records_the_head_commit(repo):
    # Arrange
    head = git(repo, "rev-parse", "HEAD")
    # Act
    state = repo_state(repo)
    # Assert
    assert state["head"] == head


def test_repo_state_records_the_branch_name(repo):
    # Arrange
    expected = "main"
    # Act
    state = repo_state(repo)
    # Assert
    assert state["branch"] == expected


def test_clean_repo_state_is_not_dirty(repo):
    # Arrange
    root = repo
    # Act
    state = repo_state(root)
    # Assert
    assert state["dirty"] is False


def test_tracked_edit_makes_the_repo_dirty(repo):
    # Arrange
    (repo / "data" / "input.csv").write_text("changed\n")
    # Act
    state = repo_state(repo)
    # Assert
    assert state["dirty"] is True


def test_untracked_file_is_counted_but_not_dirty(repo):
    # Arrange
    (repo / "new.txt").write_text("n\n")
    # Act
    state = repo_state(repo)
    # Assert
    assert (state["dirty"], state["untracked"]) == (False, 1)


def test_invalid_git_file_gives_no_state(tmp_path):
    # Arrange
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / ".git").write_text("gitdir: /nonexistent\n")
    # Act
    state = repo_state(plain)
    # Assert
    assert state is None


def test_env_switch_disables_the_git_probes(repo):
    # Arrange: a real child process with SCITEX_CLEW_GIT=0
    env = {**os.environ, "SCITEX_CLEW_GIT": "0"}
    code = (
        "import json,sys; from scitex_clew._git._probe import repo_state; "
        "print(json.dumps(repo_state(sys.argv[1])))"
    )
    # Act
    out = subprocess.run(
        [sys.executable, "-c", code, str(repo)],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    # Assert
    assert json.loads(out.stdout) is None


@pytest.fixture
def states(repo, tmp_path):
    """file_states over a modified, a clean, an untracked, an ignored and an
    outside file; returns (states, first commit, second commit)."""
    first = git(repo, "rev-parse", "HEAD")
    (repo / "data" / "other.csv").write_text("o\n")
    second = commit(repo, "other", "data/other.csv")
    (repo / "data" / "input.csv").write_text("edited\n")
    (repo / "data" / "fresh.csv").write_text("f\n")
    (repo / "ignored").mkdir()
    (repo / "ignored" / "big.bin").write_bytes(b"\0")
    paths = [
        repo / "data" / "input.csv",
        repo / "data" / "other.csv",
        repo / "data" / "fresh.csv",
        repo / "ignored" / "big.bin",
        tmp_path / "outside.txt",
    ]
    return file_states(paths, repo), first, second


def test_modified_file_keeps_its_last_commit(states):
    # Arrange
    got, first, _ = states
    # Act
    entry = got["data/input.csv"]
    # Assert
    assert entry == {"commit": first, "state": "modified"}


def test_clean_file_has_its_last_commit(states):
    # Arrange
    got, _, second = states
    # Act
    entry = got["data/other.csv"]
    # Assert
    assert entry == {"commit": second, "state": "clean"}


def test_untracked_file_has_no_commit(states):
    # Arrange
    got, _, _ = states
    # Act
    entry = got["data/fresh.csv"]
    # Assert
    assert entry == {"commit": None, "state": "untracked"}


def test_file_in_ignored_directory_is_ignored(states):
    # Arrange
    got, _, _ = states
    # Act
    entry = got["ignored/big.bin"]
    # Assert
    assert entry == {"commit": None, "state": "ignored"}


def test_file_outside_the_repo_is_left_out(states):
    # Arrange
    got, _, _ = states
    # Act
    keys = sorted(got)
    # Assert
    assert keys == ["data/fresh.csv", "data/input.csv", "data/other.csv", "ignored/big.bin"]


def test_last_commits_match_git_log_per_file(repo):
    # Arrange
    for i in range(3):
        (repo / f"f{i}.txt").write_text(str(i))
        commit(repo, f"f{i}", f"f{i}.txt")
    expected = {
        f"f{i}.txt": git(repo, "log", "-1", "--format=%H", "--", f"f{i}.txt") for i in range(3)
    }
    # Act
    got = file_states([repo / f"f{i}.txt" for i in range(3)], repo)
    # Assert
    assert {k: v["commit"] for k, v in got.items()} == expected


def test_remote_token_is_not_recorded(repo):
    # Arrange: a credential in the remote (e.g. a CI insteadOf rewrite)
    git(repo, "remote", "add", "origin", "https://x-access:SECRET123@hub.example.org/yw/proj.git?t=SECRET456")
    # Act
    recorded = json.dumps(repo_state(repo))
    # Assert
    assert ("SECRET" in recorded, "https://hub.example.org/yw/proj.git" in recorded) == (False, True)


def test_web_links_never_carry_a_token():
    # Arrange
    url = "https://user:SECRET123@hub.example.org/yw/proj.git#SECRET456"
    # Act
    links = json.dumps(web_links(url, "abc1234"))
    # Assert
    assert "SECRET" not in links


def test_glob_like_file_name_is_read_literally(repo):
    # Arrange: "[1]" would be a glob class without literal pathspecs
    (repo / "data" / "run[1].csv").write_text("a\n")
    (repo / "data" / "run1.csv").write_text("b\n")
    head = commit(repo, "runs", "data/run1.csv")
    later = commit(repo, "run[1]", ":(literal)data/run[1].csv")
    # Act
    got = file_states([repo / "data" / "run[1].csv"], repo)
    # Assert
    assert (got["data/run[1].csv"]["commit"], head != later) == (later, True)


def test_option_like_commit_is_never_passed_to_git(repo):
    # Arrange
    bogus = "--output=/tmp/x"
    # Act
    exists = commit_exists(repo, bogus)
    # Assert
    assert exists is False


def test_deleted_tracked_file_is_modified_not_clean(repo):
    # Arrange
    (repo / "data" / "input.csv").unlink()
    # Act
    got = file_states([repo / "data" / "input.csv"], repo)
    # Assert
    assert got["data/input.csv"]["state"] == "modified"
