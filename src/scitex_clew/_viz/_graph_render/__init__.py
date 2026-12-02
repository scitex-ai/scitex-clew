#!/usr/bin/env python3
"""Claim-graph rendering: clew owns how a provenance graph is drawn.

:func:`render_graph` turns a contract evidence graph (``nodes`` / ``edges``,
contract ``scitex-live-paper.evidence-report`` 1.x) into a contract
``rendering`` object (1.4.0)::

    {"media_type": "image/svg+xml", "data": "<svg ...>",
     "width": 612.0, "height": 180.0,
     "nodes": {"f1": [x, y, w, h], ...},   # same units, top-left origin
     "engine": "figrecipe 0.46.0"}

Consumers (live-paper) show ``data`` as an image and lay one control per
``nodes`` rectangle over it, so they need no drawing code of their own.

Engines
-------
An engine is any object with a ``name`` (str), an optional ``version`` and
``render(scene) -> {"svg", "width", "height", "nodes"}``, where ``scene`` is
:func:`build_scene`'s output. Built in: ``"figrecipe"`` (SciTeX styling;
needs figrecipe with ``Diagram.to_svg``) and ``"builtin"`` (standard library
only). ``"auto"`` picks figrecipe when available, else builtin. More engines
are injected without touching clew, either by passing the object as
``engine=`` or by name through the entry-point group
``scitex_clew.graph_engines`` (the entry point loads an engine object or a
zero-argument class).
"""

from __future__ import annotations

from collections.abc import Mapping
from importlib.metadata import entry_points
from typing import Any

from ._builtin import BuiltinEngine
from ._figrecipe import FigrecipeEngine
from ._scene import STYLES, Scene, SceneEdge, SceneNode, build_scene

__all__ = [
    "ENGINE_GROUP",
    "MEDIA_TYPE",
    "STYLES",
    "BuiltinEngine",
    "FigrecipeEngine",
    "Scene",
    "SceneEdge",
    "SceneNode",
    "available_engines",
    "build_scene",
    "render_graph",
    "resolve_engine",
]

#: Entry-point group for third-party graph engines.
ENGINE_GROUP = "scitex_clew.graph_engines"
MEDIA_TYPE = "image/svg+xml"
_BUILTIN = {"builtin": BuiltinEngine, "figrecipe": FigrecipeEngine}


def _installed() -> dict[str, Any]:
    return {point.name: point for point in entry_points(group=ENGINE_GROUP)}


def available_engines() -> list[str]:
    """Names usable as ``engine=``: usable built-ins, then installed plugins."""
    names = [name for name, cls in _BUILTIN.items() if cls.available()]
    return names + sorted(set(_installed()) - set(names))


def resolve_engine(engine: Any = "auto") -> Any:
    """An engine object for *engine* (a name, ``"auto"``, or an engine object)."""
    if not isinstance(engine, str):
        if not callable(getattr(engine, "render", None)):
            raise TypeError(
                f"a graph engine needs a render(scene) method, got {engine!r}"
            )
        return engine
    if engine == "auto":
        return FigrecipeEngine() if FigrecipeEngine.available() else BuiltinEngine()
    if engine in _BUILTIN:
        if not _BUILTIN[engine].available():
            raise LookupError(
                f"graph engine {engine!r} is not usable here "
                "(figrecipe with Diagram.to_svg is required)"
            )
        return _BUILTIN[engine]()
    point = _installed().get(engine)
    if point is None:
        raise LookupError(
            f"no graph engine {engine!r}; available: {available_engines()}"
        )
    loaded = point.load()
    return resolve_engine(loaded() if isinstance(loaded, type) else loaded)


def render_graph(
    graph: Mapping[str, Any],
    *,
    engine: Any = "auto",
    state: str | None = None,
    claim_type: str | None = None,
) -> dict:
    """Draw a contract evidence graph; returns a contract ``rendering`` object.

    *state* is the claim's contract state (``supported`` ...) and
    *claim_type* its type (``figure``, ``statistic`` ...); both only change
    how the claim and its sources are presented.
    """
    chosen = resolve_engine(engine)
    drawn = chosen.render(build_scene(graph, state=state, claim_type=claim_type))
    version = getattr(chosen, "version", None)
    return {
        "media_type": MEDIA_TYPE,
        "data": drawn["svg"],
        "width": float(drawn["width"]),
        "height": float(drawn["height"]),
        "nodes": {str(k): [float(v) for v in box] for k, box in drawn["nodes"].items()},
        "engine": f"{chosen.name} {version}" if version else str(chosen.name),
    }


# EOF
