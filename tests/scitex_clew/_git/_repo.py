"""Real temporary git repositories for the git-provenance tests (no mocks)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

_ENV = {
    "GIT_AUTHOR_NAME": "Clew Test",
    "GIT_AUTHOR_EMAIL": "clew-test@example.invalid",
    "GIT_COMMITTER_NAME": "Clew Test",
    "GIT_COMMITTER_EMAIL": "clew-test@example.invalid",
    "GIT_CONFIG_NOSYSTEM": "1",
}


def git(root: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(_ENV)
    env["HOME"] = str(root.parent)  # no user config leaks in
    done = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=True,
    )
    return done.stdout.strip()


def make_repo(tmp_path: Path, name: str = "proj") -> Path:
    """A repository with one commit holding ``data/input.csv``."""
    root = (tmp_path / name).resolve()
    (root / "data").mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    (root / "data" / "input.csv").write_text("x,y\n1,2\n")
    (root / ".gitignore").write_text("ignored/\n")
    commit(root, "initial", "data/input.csv", ".gitignore")
    return root


def commit(root: Path, message: str, *paths: str) -> str:
    git(root, "add", "--", *(paths or (".",)))
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")
