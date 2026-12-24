#!/usr/bin/env python3
"""MCP tool registration for scitex-clew."""

try:
    from fastmcp import FastMCP
except ImportError as exc:
    if exc.name != "fastmcp":
        raise
    raise ImportError(
        "fastmcp is required for MCP support; install with: pip install 'scitex-clew[all]'"
    ) from exc


def register_all_tools(mcp: FastMCP) -> None:
    """Register all clew MCP tools with the server."""
    from . import (
        citations,
        claims,
        git,
        hashing,
        offline,
        skills,
        stamping,
        store,
        verification,
    )

    verification.register_tools(mcp)
    claims.register_tools(mcp)
    citations.register_tools(mcp)
    hashing.register_tools(mcp)
    stamping.register_tools(mcp)
    skills.register_tools(mcp)
    store.register_tools(mcp)
    offline.register_tools(mcp)
    git.register_tools(mcp)


__all__ = ["register_all_tools"]

# EOF
