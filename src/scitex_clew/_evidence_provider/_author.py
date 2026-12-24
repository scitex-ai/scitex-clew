#!/usr/bin/env python3
"""What the author vouches for, marked in the evidence report.

Clew vouches for the computation. Two things are the author's: how a sentence
reads the evidence it rests on (``evidence_relation`` on the claim, ``relation``
on the edges into it), and the files declared as trusted sources
(``author_registered`` on a file node).
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import scitex_logging as slogging

logger = slogging.getLogger(__name__)

__all__ = ["mark_registered", "mark_relation", "registered_sources", "relation"]


def relation(record) -> str | None:
    """How the claim is linked to its evidence, when that is the author's word."""
    from .._claim._legend import evidence_relation

    return evidence_relation(record.claim_type, record.metadata) if record else None


def mark_relation(graph: dict | None, linked: str | None) -> dict | None:
    """Say on every edge into the claim how it is linked to that evidence."""
    if graph is not None and linked:
        for edge in graph["edges"]:
            if edge["target"] == "c":
                edge["relation"] = linked
    return graph


def registered_sources() -> dict[str, str]:
    """``{absolute path: pinned SHA-256}`` of the project's registered sources.

    Empty without a manifest and for one that cannot be trusted. Call it
    inside the project's :func:`project_root` block.
    """
    from .._sources import load_sources_manifest

    try:
        manifest = load_sources_manifest()
    except ValueError as exc:  # verification reports a malformed manifest itself
        logger.warning("registered sources left unmarked: %s", exc)
        return {}
    if manifest is None or not manifest.trusted:
        return {}
    return {str(e.abspath): e.sha256 for e in manifest.valid_entries}


def mark_registered(
    graph: dict | None, root: Path, registered: Mapping[str, str] | None
) -> dict | None:
    """``author_registered`` on each file whose recorded bytes the author pinned."""
    from .._hash import hashes_match

    if graph is not None and registered:
        for node in graph["nodes"]:
            if node["kind"] not in ("input", "output") or node.get("external"):
                continue
            pinned = registered.get(str((root / node["label"]).resolve()))
            if pinned and hashes_match(node.get("hash"), pinned):
                node["author_registered"] = True
    return graph


# EOF
