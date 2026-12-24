#!/usr/bin/env python3
"""Commit / history links from remote URLs (pure functions, no mocks)."""

from __future__ import annotations

import os

import pytest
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


@pytest.mark.parametrize(
    "remote",
    [
        "http://gitea:3000/yw/proj.git",
        "http://gitea/yw/proj.git",
        "https://gitea:3000/yw/proj.git",
        "https://gitea/yw/proj.git",
        "http://localhost:3000/yw/proj.git",
        "ssh://git@gitea:2222/yw/proj.git",
    ],
)
def test_host_without_a_dot_gives_no_link(remote):
    # Arrange
    commit = "abc"
    # Act
    links = web_links(remote, commit)
    # Assert
    assert set(links.values()) == {None}


@pytest.fixture
def public_address(tmp_path):
    """The user-scope config names the Git service's public address."""
    prev = os.environ.get("SCITEX_DIR")
    folder = tmp_path / "user" / "clew"
    folder.mkdir(parents=True)
    os.environ["SCITEX_DIR"] = str(folder.parent)

    def write(address):
        (folder / "config.yaml").write_text(f"git:\n  public_url: {address}\n")

    yield write
    if prev is None:
        os.environ.pop("SCITEX_DIR", None)
    else:
        os.environ["SCITEX_DIR"] = prev


@pytest.mark.parametrize(
    "remote", ["http://gitea:3000/yw/proj.git", "ssh://git@gitea:2222/yw/proj.git"]
)
def test_public_address_replaces_a_host_without_a_dot(public_address, remote):
    # Arrange
    public_address("https://git.example.org/")
    # Act
    links = web_links(remote, "abc")
    # Assert
    assert links["commit_url"] == "https://git.example.org/yw/proj/commit/abc"


@pytest.mark.parametrize(
    "remote, expected",
    [
        ("https://github.com/org/repo.git", "https://github.com/org/repo"),
        ("gh-alias:org/repo.git", None),
    ],
)
def test_public_address_leaves_other_remotes_alone(public_address, remote, expected):
    # Arrange
    public_address("https://git.example.org")
    # Act
    url = web_url(remote)
    # Assert
    assert url == expected


def test_public_address_that_is_no_web_address_raises(public_address):
    # Arrange
    public_address("git.example.org")
    # Act
    raised = pytest.raises(ValueError, match="git.public_url")
    # Assert
    with raised:
        web_url("http://gitea:3000/yw/proj.git")


# EOF
