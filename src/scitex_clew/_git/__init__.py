#!/usr/bin/env python3
"""Git version facts in clew's provenance (runs, claims, stamps, Live Paper).

See :mod:`._record` for what is stored where, :mod:`._verify` for the
``recommitted`` vs ``content_changed`` verdicts and :mod:`._links` for the
commit / history links a reader is shown.
"""

from __future__ import annotations

from pathlib import Path

from ._record import CLAIM_KEY, RUN_KEY, describe
from ._verify import GIT_STATUSES, verify_git

__all__ = [
    "CLAIM_KEY",
    "GIT_STATUSES",
    "RUN_KEY",
    "describe",
    "git_state",
    "verify_git",
]


def git_state(path: str | Path | None = None) -> dict | None:
    """The git repository holding ``path`` (default: cwd), as clew records it.

    Returns None outside a git work tree (or with ``SCITEX_CLEW_GIT=0``).

    Returns
    -------
    dict or None
        ``root``, ``head``, ``short``, ``branch``, ``committed_at``,
        ``dirty``, ``untracked``, ``remote_url`` and the web links
        ``repository_url`` / ``commit_url`` / ``history_url`` (None without
        a declared public origin containing the commit on a local tracking branch).
    """
    from ._links import web_links
    from ._probe import repo_state

    state = repo_state(path)
    if state is None:
        return None
    head = state.get("head")
    return {
        **state,
        "short": head[:7] if head else None,
        **web_links(state.get("remote_url"), head, start=state.get("root")),
    }


# EOF
