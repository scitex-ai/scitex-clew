#!/usr/bin/env python3
"""Claim graphs as drawings: clew supplies the data, figrecipe draws it.

Roles (operator decision 2026-12-02/03): clew produces the pruned graph and
says what each node *means* (:func:`build_scene`: kind line, text, shape,
state); figrecipe owns the graph-rendering engine (layout — Graphviz ``dot``
when installed, else its own layered layout — SVG and SciTeX styling,
``figrecipe.diagram.render_graph``); live-paper displays; the hub draws
nothing. clew has no layout or drawing code and no Graphviz dependency.

:func:`render_graph` returns a contract 1.4.0 ``rendering``::

    {"media_type": "image/svg+xml", "data": "<svg ...>",
     "width": 612.0, "height": 180.0,
     "nodes": {"f1": [x, y, w, h], ...},   # same units, top-left origin
     "engine": "figrecipe 0.47.0",
     "stacks": {"stack:f1": ["f1", "f2", "f3"]}}   # only when stacked

Sibling files -- the same parent directory, the same state and exactly the
same edges, e.g. a run's ``data/raw/*.csv`` -- are drawn as ONE box listing
them (``stack=True``, the default; figrecipe applies the rule). Every member
id in ``nodes`` then maps to that one box, and ``stacks`` names the members
of each stacked box. ``stack=False`` draws every file on its own (the
expanded view). The graph data itself is never changed.

Without figrecipe it raises :class:`GraphRendererMissing` ("install
figrecipe"); the evidence report then simply carries no drawing. Another
renderer can be injected with ``renderer=``: any callable taking
``(nodes, edges)`` in figrecipe's ``render_graph`` form and returning an
object with ``svg``, ``width``, ``height`` and ``boxes``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from ._scene import Scene, SceneEdge, SceneNode, build_scene

__all__ = [
    "MEDIA_TYPE",
    "GraphRendererMissing",
    "Scene",
    "SceneEdge",
    "SceneNode",
    "build_scene",
    "figrecipe_renderer",
    "render_graph",
]

MEDIA_TYPE = "image/svg+xml"
_INSTALL = (
    "claim-graph drawing needs figrecipe>=0.47.2 (diagram.render_graph): "
    "pip install 'scitex-clew[graph]'"
)


class GraphRendererMissing(LookupError):
    """No graph renderer: figrecipe (with ``diagram.render_graph``) is not installed."""


def figrecipe_renderer() -> tuple[Callable[..., Any], str]:
    """figrecipe's graph renderer and its engine label, or raise."""
    try:
        import figrecipe
        from figrecipe.diagram import render_graph as draw
    except ImportError as exc:
        raise GraphRendererMissing(_INSTALL) from exc
    return draw, f"figrecipe {getattr(figrecipe, '__version__', '')}".strip()


#: scene shape -> figrecipe box shape
_SHAPES = {
    "process": "box",
    "input": "file",
    "output": "file",
    "figure": "document",
    "database": "cylinder",
    "claim": "stadium",
}


def _figrecipe_form(
    scene: Scene, stack: bool = True
) -> tuple[list[dict], list[dict]]:
    nodes = [
        {
            "id": n.id,
            "title": n.text,
            "subtitle": n.kind_line,
            "lines": [n.failure] if n.failure else [],
            "shape": _SHAPES.get(n.shape, "rounded"),
            "state": n.style,
            **({"stack": n.stack, "kind": n.shape} if stack and n.stack else {}),
        }
        for n in scene.nodes
    ]
    edges = [
        {"source": e.source, "target": e.target, "label": e.label} for e in scene.edges
    ]
    return nodes, edges


def render_graph(
    graph: Mapping[str, Any],
    *,
    state: str | None = None,
    claim_type: str | None = None,
    renderer: Callable[..., Any] | None = None,
    stack: bool = True,
) -> dict:
    """Draw a contract evidence graph; returns a contract ``rendering`` object.

    *state* (the claim's contract state) and *claim_type* only change how the
    claim and its sources are presented. *renderer* overrides figrecipe.
    *stack* draws sibling files as one box (module docstring).
    """
    if renderer is None:
        renderer, engine = figrecipe_renderer()
    else:
        engine = getattr(renderer, "__qualname__", type(renderer).__name__)
    nodes, edges = _figrecipe_form(
        build_scene(graph, state=state, claim_type=claim_type), stack=stack
    )
    drawn = renderer(nodes, edges)
    stacks = {
        str(k): [str(m) for m in members]
        for k, members in (getattr(drawn, "stacks", None) or {}).items()
    }
    boxes = {str(k): [float(v) for v in box] for k, box in drawn.boxes.items()}
    for stack_id, members in stacks.items():
        box = boxes.pop(stack_id, None)
        if box is not None:
            boxes.update({member: list(box) for member in members})
    rendering = {
        "media_type": MEDIA_TYPE,
        "data": drawn.svg,
        "width": float(drawn.width),
        "height": float(drawn.height),
        "nodes": boxes,
        "engine": engine,
    }
    if stacks:
        rendering["stacks"] = stacks
    return rendering


# EOF
