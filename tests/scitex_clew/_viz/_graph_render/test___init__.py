"""render_graph: clew supplies graph data, figrecipe (or an injected renderer) draws."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from types import SimpleNamespace

import pytest
from scitex_clew._evidence_provider import GraphRenderEntry
from scitex_clew._viz._graph_render import GraphRendererMissing, render_graph

from ._graph import GRAPH


def _has_renderer() -> bool:
    """figrecipe with ``diagram.render_graph`` (older figrecipe lacks it)."""
    try:
        from figrecipe.diagram import render_graph  # noqa: F401
    except ImportError:
        return False
    return True


HAS_FIGRECIPE = _has_renderer()
needs_figrecipe = pytest.mark.skipif(
    not HAS_FIGRECIPE, reason="figrecipe with diagram.render_graph not installed"
)


class RecordingRenderer:
    """A hand-written renderer in figrecipe.diagram.render_graph form."""

    def __init__(self):
        self.calls = []

    def __call__(self, nodes, edges):
        self.calls.append((nodes, edges))
        return SimpleNamespace(
            svg="<svg/>",
            width=10,
            height=5,
            boxes={n["id"]: (0, 0, 1, 1) for n in nodes},
        )


def test_render_graph_returns_a_contract_rendering():
    # Arrange
    keys = {"media_type", "data", "width", "height", "nodes", "engine"}
    # Act
    rendering = render_graph(GRAPH, renderer=RecordingRenderer())
    # Assert
    assert set(rendering) == keys and rendering["media_type"] == "image/svg+xml"


def test_the_renderer_receives_clews_wording_and_states():
    # Arrange
    renderer = RecordingRenderer()
    # Act
    render_graph(GRAPH, renderer=renderer, state="supported")
    nodes = {n["id"]: n for n in renderer.calls[0][0]}
    # Assert
    assert (nodes["f2"]["state"], nodes["f2"]["lines"], nodes["c"]["state"]) == (
        "failing",
        ["FAILED: CHANGED"],
        "supported",
    )


def test_every_node_gets_a_box_in_the_rendering():
    # Arrange
    renderer = RecordingRenderer()
    # Act
    rendering = render_graph(GRAPH, renderer=renderer)
    # Assert
    assert sorted(rendering["nodes"]) == ["c", "f1", "f2", "p1"]


@pytest.mark.skipif(HAS_FIGRECIPE, reason="figrecipe with render_graph is installed")
def test_without_figrecipe_the_error_says_to_install_it():
    # Arrange
    graph = GRAPH
    # Act
    call = lambda: render_graph(graph)
    # Assert
    with pytest.raises(GraphRendererMissing, match="figrecipe"):
        call()


@needs_figrecipe
def test_figrecipe_draws_parseable_svg_with_a_box_per_node():
    # Arrange
    graph = GRAPH
    # Act
    rendering = render_graph(graph, state="not_supported")
    # Assert
    assert ET.fromstring(rendering["data"]).tag.endswith("svg") and sorted(
        rendering["nodes"]
    ) == ["c", "f1", "f2", "p1"]


def test_graph_render_port_reports_a_missing_renderer_as_an_error_or_draws():
    # Arrange
    adapter = GraphRenderEntry.adapter
    # Act
    result = adapter.render_graph(GRAPH, {"state": "supported"})
    # Assert
    expected = {"media_type"} if HAS_FIGRECIPE else {"error"}
    assert expected <= set(result) and GraphRenderEntry.port == "graph-render"
