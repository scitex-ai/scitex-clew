"""render_graph, engine resolution and injection, and the graph-render port."""

from __future__ import annotations

import pytest
from scitex_clew._evidence_provider import GraphRenderEntry
from scitex_clew._viz._graph_render import (
    FigrecipeEngine,
    available_engines,
    render_graph,
    resolve_engine,
)

from ._graph import GRAPH, node


class _RecordingEngine:
    """A hand-written third-party engine (the injection point under test)."""

    name = "recording"
    version = "1"

    def __init__(self):
        self.scenes = []

    def render(self, scene):
        self.scenes.append(scene)
        return {
            "svg": "<svg/>",
            "width": 10,
            "height": 5,
            "nodes": {n.id: [0, 0, 1, 1] for n in scene.nodes},
        }


def test_render_graph_returns_a_contract_rendering():
    # Arrange
    keys = {"media_type", "data", "width", "height", "nodes", "engine"}
    # Act
    rendering = render_graph(GRAPH, engine="builtin")
    # Assert
    assert set(rendering) == keys and rendering["media_type"] == "image/svg+xml"


def test_render_graph_is_deterministic():
    # Arrange
    first = render_graph(GRAPH, engine="builtin")
    # Act
    second = render_graph(GRAPH, engine="builtin")
    # Assert
    assert first == second


def test_an_injected_engine_object_draws_the_scene():
    # Arrange
    engine = _RecordingEngine()
    # Act
    rendering = render_graph(GRAPH, engine=engine, state="supported")
    # Assert
    assert (rendering["engine"], len(engine.scenes)) == ("recording 1", 1)


def test_an_unknown_engine_name_raises_lookup_error():
    # Arrange
    name = "no-such-engine"
    # Act
    call = lambda: resolve_engine(name)
    # Assert
    with pytest.raises(LookupError):
        call()


def test_an_object_without_render_is_not_an_engine():
    # Arrange
    not_engine = object()
    # Act
    call = lambda: resolve_engine(not_engine)
    # Assert
    with pytest.raises(TypeError):
        call()


def test_auto_prefers_figrecipe_only_when_it_is_usable():
    # Arrange
    expected = "figrecipe" if FigrecipeEngine.available() else "builtin"
    # Act
    engine = resolve_engine("auto")
    # Assert
    assert engine.name == expected


def test_graph_render_port_draws_through_clew():
    # Arrange
    adapter = GraphRenderEntry.adapter
    # Act
    rendering = adapter.render_graph(GRAPH, {"engine": "builtin", "state": "supported"})
    # Assert
    assert (GraphRenderEntry.port, rendering["media_type"]) == (
        "graph-render",
        "image/svg+xml",
    )


def test_graph_render_port_reports_an_unusable_engine_as_an_error():
    # Arrange
    adapter = GraphRenderEntry.adapter
    # Act
    result = adapter.render_graph(GRAPH, {"engine": "no-such-engine"})
    # Assert
    assert set(result) == {"error"}
