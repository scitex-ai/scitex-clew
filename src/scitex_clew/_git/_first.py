#!/usr/bin/env python3
"""Since when a file has been committed as it is now."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ._probe import repo_root, run_git

__all__ = ["FirstCommit", "first_commit"]


@dataclass(frozen=True)
class FirstCommit:
    """The oldest commit of HEAD's history that holds exactly this file.

    ``commit`` and ``date`` are None when no commit does. ``shallow``: the
    clone does not hold the whole history, so an older commit may exist.
    The date is the one the committer gave; anyone who commits can set it.
    """

    commit: str | None
    date: str | None
    shallow: bool = False


def first_commit(path: str | Path) -> FirstCommit | None:
    """The first commit with exactly the present content at ``path``.

    None outside a git work tree, with ``SCITEX_CLEW_GIT=0``, or when git
    does not answer.
    """
    path = Path(path).absolute()
    if repo_root(path) is None:
        return None
    folder, name = path.parent, path.name
    blob = run_git(folder, "hash-object", "--", name)
    if not blob or not blob.strip():
        return None
    shallow = run_git(folder, "rev-parse", "--is-shallow-repository")
    shallow = bool(shallow) and shallow.strip() == "true"
    found = run_git(
        folder,
        "log",
        "--format=%H %cI",
        "--no-show-signature",
        "-m",
        "--no-patch",
        f"--find-object={blob.strip()}",
        "HEAD",
        "--",
        name,
    )
    lines = [line for line in (found or "").splitlines() if line.strip()]
    if not lines:
        return FirstCommit(None, None, shallow)
    commit, _, date = lines[-1].partition(" ")
    return FirstCommit(commit, date, shallow)


# EOF
