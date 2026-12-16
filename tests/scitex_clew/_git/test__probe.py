#!/usr/bin/env python3
"""Git probes on real temporary repositories (no mocks)."""

from __future__ import annotations

from scitex_clew._git import git_state
from scitex_clew._git._links import web_links, web_url
from scitex_clew._git._probe import file_states, repo_state

from ._repo import commit, git, make_repo


def test_repo_state_records_root_head_branch_and_clean(tmp_path):
    root = make_repo(tmp_path)
    state = repo_state(root / "data")
    assert state["root"] == str(root)
    assert state["head"] == git(root, "rev-parse", "HEAD")
    assert state["branch"] == "main"
    assert state["dirty"] is False
    assert state["committed_at"]


def test_repo_state_is_dirty_after_a_tracked_edit(tmp_path):
    root = make_repo(tmp_path)
    (root / "data" / "input.csv").write_text("changed\n")
    assert repo_state(root)["dirty"] is True


def test_an_untracked_file_is_counted_but_not_dirty(tmp_path):
    root = make_repo(tmp_path)
    (root / "new.txt").write_text("n\n")
    state = repo_state(root)
    assert state["dirty"] is False
    assert state["untracked"] == 1


def test_outside_git_there_is_no_state(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / ".git").write_text("gitdir: /nonexistent\n")  # not a repository
    assert repo_state(plain) is None
    assert git_state(plain) is None


def test_disabled_by_env(tmp_path, monkeypatch):
    root = make_repo(tmp_path)
    monkeypatch.setenv("SCITEX_CLEW_GIT", "0")
    assert repo_state(root) is None


def test_file_states_give_last_commit_and_state(tmp_path):
    root = make_repo(tmp_path)
    first = git(root, "rev-parse", "HEAD")
    (root / "data" / "other.csv").write_text("o\n")
    second = commit(root, "other", "data/other.csv")
    (root / "data" / "input.csv").write_text("edited\n")
    (root / "data" / "fresh.csv").write_text("f\n")
    (root / "ignored").mkdir()
    (root / "ignored" / "big.bin").write_bytes(b"\0")
    states = file_states(
        [
            root / "data" / "input.csv",
            root / "data" / "other.csv",
            root / "data" / "fresh.csv",
            root / "ignored" / "big.bin",
            tmp_path / "outside.txt",
        ],
        root,
    )
    assert states["data/input.csv"] == {"commit": first, "state": "modified"}
    assert states["data/other.csv"] == {"commit": second, "state": "clean"}
    assert states["data/fresh.csv"] == {"commit": None, "state": "untracked"}
    assert states["ignored/big.bin"] == {"commit": None, "state": "ignored"}
    assert "outside.txt" not in states and len(states) == 4


def test_file_states_match_git_log_per_file(tmp_path):
    root = make_repo(tmp_path)
    for i in range(3):
        (root / f"f{i}.txt").write_text(str(i))
        commit(root, f"f{i}", f"f{i}.txt")
    states = file_states([root / f"f{i}.txt" for i in range(3)], root)
    for i in range(3):
        expected = git(root, "log", "-1", "--format=%H", "--", f"f{i}.txt")
        assert states[f"f{i}.txt"]["commit"] == expected


def test_git_state_links_from_a_gitea_remote_without_credentials(tmp_path):
    root = make_repo(tmp_path)
    git(root, "remote", "add", "origin", "https://user:secret@hub.example.org/yw/proj.git")
    state = git_state(root)
    head = state["head"]
    assert state["remote_url"] == "https://hub.example.org/yw/proj.git"
    assert state["short"] == head[:7]
    assert state["commit_url"] == f"https://hub.example.org/yw/proj/commit/{head}"
    assert state["history_url"] == f"https://hub.example.org/yw/proj/commits/commit/{head}"


def test_web_links_per_forge_and_no_guessing():
    gh = web_links("git@github.com:org/repo.git", "abc")
    assert gh["history_url"] == "https://github.com/org/repo/commits/abc"
    gl = web_links("https://gitlab.com/org/repo", "abc")
    assert gl["commit_url"] == "https://gitlab.com/org/repo/-/commit/abc"
    assert web_url("ssh://git@hub.example.org:2222/yw/p.git") == "https://hub.example.org/yw/p"
    assert web_url("gh-alias:org/repo.git") is None  # ~/.ssh/config alias
    assert web_url("/srv/git/repo.git") is None
    assert web_links(None, "abc")["history_url"] is None
