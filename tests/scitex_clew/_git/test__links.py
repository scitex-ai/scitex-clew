#!/usr/bin/env python3
"""Commit / history links from remote URLs (pure functions, no mocks)."""

from __future__ import annotations

from scitex_clew._git import git_state
from scitex_clew._git._links import web_links, web_url

from ._repo import git, make_repo


def test_github_scp_remote_gives_github_history_link():
    # Arrange
    remote = "git@github.com:org/repo.git"
    # Act
    links = web_links(remote, "abc")
    # Assert
    assert links["history_url"] == "https://github.com/org/repo/commits/abc"


def test_gitlab_remote_gives_dash_commit_link():
    # Arrange
    remote = "https://gitlab.com/org/repo"
    # Act
    links = web_links(remote, "abc")
    # Assert
    assert links["commit_url"] == "https://gitlab.com/org/repo/-/commit/abc"


def test_ssh_url_with_port_maps_to_https_host():
    # Arrange
    remote = "ssh://git@hub.example.org:2222/yw/p.git"
    # Act
    url = web_url(remote)
    # Assert
    assert url == "https://hub.example.org/yw/p"


def test_ssh_config_alias_gives_no_web_url():
    # Arrange
    remote = "gh-alias:org/repo.git"
    # Act
    url = web_url(remote)
    # Assert
    assert url is None


def test_local_path_remote_gives_no_web_url():
    # Arrange
    remote = "/srv/git/repo.git"
    # Act
    url = web_url(remote)
    # Assert
    assert url is None


def test_gitea_remote_links_drop_credentials(tmp_path):
    # Arrange
    root = make_repo(tmp_path)
    git(root, "remote", "add", "origin", "https://user:secret@hub.example.org/yw/proj.git")
    head = git(root, "rev-parse", "HEAD")
    # Act
    state = git_state(root)
    # Assert
    assert (state["remote_url"], state["history_url"]) == (
        "https://hub.example.org/yw/proj.git",
        f"https://hub.example.org/yw/proj/commits/commit/{head}",
    )
