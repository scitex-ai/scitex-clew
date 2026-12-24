#!/usr/bin/env python3
"""MCP wrappers for the git version facts (``git_state`` / ``verify_git``)."""

from __future__ import annotations

import json
from typing import Optional

try:
    from fastmcp import FastMCP
except ImportError as exc:
    if exc.name != "fastmcp":
        raise
    raise ImportError(
        "fastmcp is required for MCP support; install with: pip install 'scitex-clew[all]'"
    ) from exc


def _json(data) -> str:
    return json.dumps(data, indent=2, default=str, ensure_ascii=False)


def register_tools(mcp: FastMCP) -> None:
    """Register clew_git_state / clew_git_verify."""

    @mcp.tool()
    async def clew_git_state(path: Optional[str] = None) -> str:
        """The git repository a path is in, as clew records it with a run.

        Mirrors ``scitex_clew.git_state``: root, HEAD commit, branch,
        committed_at, dirty, untracked count, remote URL and web links
        (repository / commit / history). ``null`` outside a git work tree.

        Parameters
        ----------
        path : str, optional
            A file or directory (default: the working directory).
        """
        from scitex_clew import git_state

        return _json(git_state(path))

    @mcp.tool()
    async def clew_git_verify(session_ids: Optional[str] = None, limit: int = 20) -> str:
        """Recheck runs' files against their recorded commits and hashes.

        Mirrors ``scitex_clew.verify_git``. Per file: ``unchanged``,
        ``recommitted`` (same bytes, the last commit moved: rebased, amended
        or committed after the run), ``content_changed``, ``missing`` or
        ``not_recorded``. ``ok`` is false when a file changed or is missing.

        Parameters
        ----------
        session_ids : str, optional
            Comma-separated session IDs (default: the ``limit`` latest runs).
        limit : int
            Recent runs to check when no session IDs are given.
        """
        from scitex_clew import verify_git

        ids = None
        if session_ids:
            ids = [s.strip() for s in session_ids.split(",") if s.strip()]
        return _json(verify_git(ids, limit=limit))


# EOF
