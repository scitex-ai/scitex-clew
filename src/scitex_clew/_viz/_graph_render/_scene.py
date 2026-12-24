#!/usr/bin/env python3
"""What a claim graph says on screen, independent of any drawing engine.

A contract evidence graph (``nodes`` / ``edges``, contract
``scitex-live-paper.evidence-report`` 1.x) becomes a :class:`Scene`: per node
a kind line ("Processing · Script · 3fa1c2"), the main text, a shape and a
state; per edge an optional label. This is what the graph says; how it
looks (layout, colours, SVG) is figrecipe's job.

Text is plain (no symbol glyphs), so every font renders it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

__all__ = ["STATES", "Scene", "SceneEdge", "SceneNode", "build_scene"]


@dataclass(frozen=True)
class SceneNode:
    id: str
    kind_line: str
    text: str
    shape: str  # process | input | output | claim | database | figure | other
    style: str  # one of STATES
    failure: str | None = None  # e.g. "FAILED: CHANGED"
    #: Grouping label for drawing sibling files as one box: the file's parent
    #: directory ("data/raw/"). None for runs, claims and failing files.
    stack: str | None = None


@dataclass(frozen=True)
class SceneEdge:
    source: str
    target: str
    label: str | None = None


@dataclass(frozen=True)
class Scene:
    nodes: list[SceneNode] = field(default_factory=list)
    edges: list[SceneEdge] = field(default_factory=list)


#: The node states a scene uses; the drawing engine (figrecipe) owns their
#: colours. A failing node is also marked in text, never by colour alone.
STATES = frozenset(
    {
        "run",
        "file",
        "author_source",
        "supported",
        "not_supported",
        "not_checkable",
        "no_evidence_graph",
        "registered",
        "failing",
    }
)

_KIND = {
    "process": ("Processing", "run"),
    "input": ("Input", "file"),
    "output": ("Output", "file"),
    "claim": ("Claim", None),
}
_CLAIM_TYPES = {
    "text": "Sentence",
    "sentence": "Sentence",
    "figure": "Figure",
    "table": "Table",
    "statistic": "Statistic",
    "value": "Value",
}
_FAILURES = {
    "failed": "FAILED",
    "changed": "CHANGED",
    "missing": "MISSING",
    "mismatched": "MISMATCHED",
}
_DATABASE = {".db", ".sqlite", ".sqlite3", ".duckdb"}
_IMAGE = {".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif", ".tiff"}
_HEX = re.compile(r"[0-9a-fA-F]{6,64}")


def _file_shape(label: str, figure: bool) -> tuple[str, str]:
    suffix = PurePosixPath(str(label)).suffix.lower()
    if suffix in _DATABASE:
        return "database", "Database"
    if figure:
        return "figure", "Figure"
    if suffix in _IMAGE:
        return "figure", "Image"
    return "", ""


def _parent_dir(label: str) -> str:
    """``"data/raw/"`` for ``"data/raw/a.csv"``; ``"./"`` for a top-level file."""
    parent = PurePosixPath(str(label)).parent
    return f"{parent}/" if str(parent) not in {"", "."} else "./"


def _sources_of(graph: Mapping[str, Any], targets: set[str]) -> set[str]:
    return {e["source"] for e in graph["edges"] if e["target"] in targets}


def build_scene(
    graph: Mapping[str, Any],
    *,
    state: str | None = None,
    claim_type: str | None = None,
) -> Scene:
    """The scene for a contract graph; *state* is the claim's contract state."""
    claims = {n["id"] for n in graph["nodes"] if n["kind"] == "claim"}
    interpretations = {
        e["target"]
        for e in graph["edges"]
        if e.get("relation") == "author_interpretation"
    }
    feeding = _sources_of(graph, claims)
    figure_sources = feeding if claim_type == "figure" else set()
    statistic_sources = feeding if claim_type == "statistic" else set()

    nodes: list[SceneNode] = []
    for n in graph["nodes"]:
        role = n["kind"]
        kind, style = _KIND.get(role, (str(role).title(), "file"))
        shape, text, digest = role, str(n["label"]), n.get("hash")
        if role == "claim":
            style = state or "registered"
            if claim_type in _CLAIM_TYPES:
                kind += " · " + _CLAIM_TYPES[claim_type]
            if n["id"] in interpretations:
                kind += " · Author interpretation"
        elif role in {"input", "output"}:
            file_shape, artifact = _file_shape(text, n["id"] in figure_sources)
            if n["id"] in statistic_sources:
                file_shape, artifact = "figure", "Statistics"
            shape = file_shape or role
            if artifact:
                kind += " · " + artifact
            if n.get("author_registered") is True:
                kind += " · Author-registered source"
                style = "author_source"
        elif role == "process":
            script = n.get("script")
            if (
                isinstance(script, Mapping)
                and script.get("file")
                and script.get("hash")
            ):
                kind += " · Script"
                text, digest = str(script["file"]), script["hash"]
        if isinstance(digest, str) and _HEX.fullmatch(digest):
            kind += " · " + digest[:6]
        failure = None
        if n.get("failure"):
            style = "failing"
            failure = _FAILURES.get(n["failure"].get("kind"), "FAILED")
            failure = failure if failure == "FAILED" else f"FAILED: {failure}"
        if style not in STATES:
            style = "registered"
        stack = _parent_dir(text) if role in {"input", "output"} else None
        nodes.append(
            SceneNode(
                n["id"], kind, text, shape, style, failure, None if failure else stack
            )
        )

    edges = [
        SceneEdge(
            e["source"],
            e["target"],
            "Author interpretation"
            if e.get("relation") == "author_interpretation" and e["target"] in claims
            else None,
        )
        for e in graph["edges"]
    ]
    return Scene(nodes, edges)


# EOF
