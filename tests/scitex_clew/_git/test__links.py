#!/usr/bin/env python3
"""Commit / history links from remote URLs (pure functions, no mocks)."""

from __future__ import annotations

import os

import pytest
from scitex_clew._git import git_state
from scitex_clew._git._links import web_links, web_url

from ._repo import commit, configure_origin, git, make_repo


def test_github_scp_remote_gives_github_history_link(tmp_path):
    # Arrange
    remote = "git@github.com:org/repo.git"
    root = make_repo(tmp_path)
    head = git(root, "rev-parse", "HEAD")
    configure_origin(root, remote, public=True, fetched=head)
    # Act
    links = web_links(remote, head, start=root)
    # Assert
    assert links["history_url"] == f"https://github.com/org/repo/commits/{head}"


def test_gitlab_remote_gives_dash_commit_link(tmp_path):
    # Arrange
    remote = "https://gitlab.com/org/repo"
    root = make_repo(tmp_path)
    head = git(root, "rev-parse", "HEAD")
    configure_origin(root, remote, public=True, fetched=head)
    # Act
    links = web_links(remote, head, start=root)
    # Assert
    assert links["commit_url"] == f"https://gitlab.com/org/repo/-/commit/{head}"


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
    head = git(root, "rev-parse", "HEAD")
    configure_origin(
        root,
        "https://user:secret@hub.example.org/yw/proj.git",
        public=True,
        fetched=head,
    )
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
    # Act
    url = web_url(remote)
    # Assert
    assert url is None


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
def test_public_address_replaces_a_host_without_a_dot(public_address, remote, tmp_path):
    # Arrange
    public_address("https://git.example.org/")
    # Act
    url = web_url(remote, start=tmp_path)
    # Assert
    assert url == "https://git.example.org/yw/proj"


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


def test_unpushed_commit_has_no_web_links(tmp_path):
    # Arrange
    root = make_repo(tmp_path)
    fetched = git(root, "rev-parse", "HEAD")
    configure_origin(root, "https://github.com/org/repo", public=True, fetched=fetched)
    (root / "data/input.csv").write_text("x,y\n3,4\n")
    head = commit(root, "local change", "data/input.csv")

    # Act
    state = git_state(root)

    # Assert
    assert (state["head"], state["commit_url"], state["history_url"]) == (
        head,
        None,
        None,
    )


@pytest.mark.parametrize(
    ("remote_present", "public", "visible"),
    [
        (True, True, True),
        (True, False, False),
        (False, True, False),
        (True, None, False),
    ],
    ids=["pushed", "setting-off", "no-origin", "no-setting"],
)
def test_tracked_commit_links_require_a_declared_public_origin(
    tmp_path, remote_present, public, visible
):
    # Arrange
    root = make_repo(tmp_path)
    url = "https://github.com/org/repo"
    head = git(root, "rev-parse", "HEAD")
    configure_origin(root, url if remote_present else None, public=public, fetched=head)
    expected = (
        (url, f"{url}/commit/{head}", f"{url}/commits/{head}")
        if visible
        else (None,) * 3
    )

    # Act
    state = git_state(root)

    # Assert
    assert (
        state["head"],
        state["repository_url"],
        state["commit_url"],
        state["history_url"],
    ) == (head, *expected)


# EOF
