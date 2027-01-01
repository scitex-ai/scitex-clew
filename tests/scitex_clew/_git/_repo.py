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


def configure_origin(
    root: Path, remote: str | None, *, public: bool | None, fetched: str | None
) -> None:
    """Set a project flag and model the tracking ref left by an origin fetch."""
    if remote is not None:
        git(root, "remote", "add", "origin", remote)
    if fetched is not None:
        git(root, "update-ref", "refs/remotes/origin/main", fetched)
    if public is not None:
        config = root / ".scitex" / "clew" / "config.yaml"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(f"git:\n  public: {str(public).lower()}\n")


def record_run(root: Path, sid: str = "s1") -> Path:
    """A real recorded run: reads data/input.csv, writes out/result.csv."""
    import scitex_clew as clew
    from scitex_clew._tracker import SessionTracker, set_tracker

    (root / "out").mkdir(exist_ok=True)
    try:
        with clew.project_root(root):
            tracker = SessionTracker(sid, script_path=None)
            tracker.record_input(root / "data" / "input.csv")
            out = root / "out" / "result.csv"
            out.write_text("result,3\n")
            tracker.record_output(out)
            tracker.finalize()
    finally:
        set_tracker(None)
    return out


def run_git_record(root: Path, sid: str = "s1") -> dict | None:
    """The ``clew_git`` metadata stored for run ``sid``."""
    import json

    import scitex_clew as clew
    from scitex_clew._db import get_db

    with clew.project_root(root):
        meta = json.loads(get_db().get_run(sid)["metadata"])
    return meta.get("clew_git")


def verify(root: Path, sid: str = "s1") -> dict:
    import scitex_clew as clew

    with clew.project_root(root):
        return clew.verify_git(sid)


def file_statuses(result: dict) -> dict:
    return {f["relative_path"]: f["status"] for f in result["sessions"][0]["files"]}


def plain_project(tmp_path: Path) -> Path:
    """A project outside git (a pyproject marker, no repository)."""
    plain = tmp_path / "plain"
    (plain / "data").mkdir(parents=True)
    (plain / "pyproject.toml").write_text("[project]\nname='p'\n")
    (plain / "data" / "input.csv").write_text("x\n")
    return plain
