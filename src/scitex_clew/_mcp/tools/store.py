#!/usr/bin/env python3
"""MCP wrappers for where a project's records point (``_db/_rebase_store``).

One-for-one mirrors of ``scitex_clew.recorded_roots`` and
``scitex_clew.rebase_store`` (and of ``clew store list-roots`` /
``clew store rebase``). Output is indented JSON.
"""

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
    return json.dumps(data, indent=2, default=str)


def register_tools(mcp: FastMCP) -> None:
    """Register clew_recorded_roots / clew_rebase_store / clew_adopt_worktree."""

    @mcp.tool()
    async def clew_recorded_roots() -> str:
        """List the project roots this project's runs were recorded at.

        Mirrors ``scitex_clew.recorded_roots``. Each entry has ``root``,
        ``runs``, ``exists`` and ``current``; a root that no longer exists is
        the ``old_root`` to pass to ``clew_rebase_store`` after a move.
        """
        from scitex_clew import recorded_roots

        return _json({"roots": recorded_roots()})

    @mcp.tool()
    async def clew_rebase_store(
        old_root: str,
        new_root: str | None = None,
        dry_run: bool = False,
        resolve_by_disk: bool = False,
    ) -> str:
        """Point this project's records under ``old_root`` at ``new_root``.

        Mirrors ``scitex_clew.rebase_store``: every run, file-hash, claim and
        citation path under ``old_root`` is rewritten to the same relative
        path under ``new_root`` (default: the current project root). Hashes
        and statuses are kept; paths outside ``old_root`` stay absolute and
        are counted as ``external``. Idempotent. When ``new_root`` already
        records the same output files with different bytes the rebase is
        refused and ``conflicts`` lists them; ``resolve_by_disk`` keeps the
        rows whose hash is the bytes on disk and reports the rows it hides.

        Parameters
        ----------
        old_root : str
            The root the records were written at (need not exist any more).
        new_root : str, optional
            The root to point them at (default: the current project root).
        dry_run : bool
            Count what would move and list conflicts; write nothing.
        resolve_by_disk : bool
            Decide each conflict by the bytes on disk at ``new_root``.
        """
        from scitex_clew import rebase_store
        from scitex_clew._db._rebase_store import (
            ProjectRebaseError,
            RebaseConflictError,
        )

        try:
            return _json(
                rebase_store(
                    old_root,
                    new_root,
                    dry_run=dry_run,
                    resolve_by_disk_bytes=resolve_by_disk,
                )
            )
        except RebaseConflictError as exc:
            return _json(
                {"refused": True, "error": str(exc).split("\n")[0],
                 "conflicts": exc.conflicts}
            )  # fmt: skip
        except ProjectRebaseError as exc:
            return _json({"error": str(exc)})

    @mcp.tool()
    async def clew_adopt_worktree(
        worktree: str,
        into: str | None = None,
        dry_run: bool = False,
        resolve_by_disk: bool = False,
    ) -> str:
        """Copy a linked git worktree's records into the main checkout's scope.

        Mirrors ``scitex_clew.adopt_worktree`` / ``clew store adopt``: runs,
        file hashes, claims and citations are copied with paths re-keyed from
        the worktree root to the main root. A conflict (one claim id or output
        file with two producers, one session with two scripts, one cite key
        with two DOIs) refuses it; ``resolve_by_disk`` decides claim and file
        conflicts by the bytes on disk. ``dry_run`` writes nothing.
        """
        from scitex_clew import adopt_worktree
        from scitex_clew._db._adopt_worktree import AdoptError

        try:
            return _json(
                adopt_worktree(
                    worktree,
                    into,
                    dry_run=dry_run,
                    resolve_by_disk_bytes=resolve_by_disk,
                )
            )
        except AdoptError as exc:
            return _json(
                {"refused": True, "error": str(exc), "conflicts": exc.conflicts}
            )


# EOF
