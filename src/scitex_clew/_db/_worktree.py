#!/usr/bin/env python3
"""Where a LINKED git worktree's project lives in its main worktree.

WHY THIS EXISTS
---------------
The project id (:mod:`._scope`) is gitignored, so a linked worktree made with
``git worktree add`` starts without one. It is not a new project: it shares
the main worktree's object store, branches and history (``.git`` is a file
pointing into the main repository). Minting a fresh id there split one
project's provenance into two scopes — a paper built from a worktree saw an
empty claim store and re-registered every claim.

A linked worktree is told apart from the cases that must NOT inherit the id
by asking git, not by guessing from the layout:

* linked worktree   -> ``--git-dir`` (``<main>/.git/worktrees/<name>``)
  differs from ``--git-common-dir`` (``<main>/.git``): SAME repository;
* main worktree, separate clone, fork -> the two are equal: its own repository;
* template copy without ``.git``, or no git at all -> git fails: not a worktree.

The main worktree is the first entry of ``git worktree list --porcelain``.
A bare main repository has no checkout to share an id with, so its linked
worktrees keep minting their own (the pre-existing behaviour).
"""

from __future__ import annotations

import functools
import os
import subprocess
from pathlib import Path

__all__ = ["main_worktree_counterpart"]

#: Environment that would point git at a repository other than ``root``'s
#: (set inside git hooks, for example). Dropped for these probes.
_GIT_LOCATION_ENV = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_COMMON_DIR",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
)
_TIMEOUT_S = 10


def _git(root: Path, *args: str) -> str | None:
    env = {k: v for k, v in os.environ.items() if k not in _GIT_LOCATION_ENV}
    try:
        done = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_S,
            env=env,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def _main_toplevel(root: Path) -> Path | None:
    """The main worktree's checkout, or None when the repository is bare."""
    listing = _git(root, "worktree", "list", "--porcelain")
    if not listing:
        return None
    first = listing.split("\n\n", 1)[0].splitlines()
    if not first or not first[0].startswith("worktree ") or "bare" in first[1:]:
        return None
    return Path(first[0][len("worktree ") :]).resolve()


@functools.lru_cache(maxsize=64)
def main_worktree_counterpart(root: Path) -> Path | None:
    """``root``'s location in the main worktree, if ``root`` is in a linked one.

    ``root`` may be a subdirectory of the worktree (a project whose marker
    sits below the repository top); the same relative location in the main
    worktree is returned. None for a main worktree, a separate clone or fork,
    a directory outside git, or a bare main repository.

    Cached per root: the layout of a checkout does not change within a
    process, and the scope is resolved on every store construction.
    """
    out = _git(
        root,
        "rev-parse",
        "--path-format=absolute",
        "--git-dir",
        "--git-common-dir",
        "--show-toplevel",
    )
    if not out:
        return None
    lines = out.splitlines()
    if len(lines) != 3:
        return None
    git_dir, common_dir, toplevel = (Path(line).resolve() for line in lines)
    if git_dir == common_dir:
        return None
    main_top = _main_toplevel(root)
    if main_top is None or main_top == toplevel:
        return None
    try:
        relative = Path(root).resolve().relative_to(toplevel)
    except ValueError:
        return None
    return main_top / relative


# EOF
