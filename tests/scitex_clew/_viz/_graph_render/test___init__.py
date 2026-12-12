"""render_graph: clew supplies graph data, figrecipe (or an injected renderer) draws."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from types import SimpleNamespace

import pytest
from scitex_clew._evidence_provider import GraphRenderEntry
from scitex_clew._viz._graph_render import (
    GraphRendererMissing,
    GraphTooLarge,
    build_scene,
    render_graph,
)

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


# --- sibling files drawn as one box -------------------------------------

SIBLING_GRAPH = {
    "nodes": [
        {"id": "f1", "kind": "input", "label": "data/raw/a.csv", "hash": "a" * 64},
        {"id": "f2", "kind": "input", "label": "data/raw/b.csv", "hash": "b" * 64},
        {"id": "f3", "kind": "input", "label": "data.csv", "hash": "c" * 64},
        {"id": "p1", "kind": "process", "label": "run"},
        {"id": "f4", "kind": "output", "label": "out/result.csv", "hash": "d" * 64},
    ],
    "edges": [
        {"source": "f1", "target": "p1", "kind": "input"},
        {"source": "f2", "target": "p1", "kind": "input"},
        {"source": "f3", "target": "p1", "kind": "input"},
        {"source": "p1", "target": "f4", "kind": "output"},
    ],
}


class StackingRenderer:
    """A hand-written renderer that stacks nodes sharing a ``stack`` label."""

    def __init__(self):
        self.calls = []

    def __call__(self, nodes, edges):
        self.calls.append(nodes)
        by_label = {}
        for n in nodes:
            if n.get("stack"):
                by_label.setdefault(n["stack"], []).append(n["id"])
        stacks = {f"stack:{m[0]}": m for m in by_label.values() if len(m) > 1}
        stacked = {m for members in stacks.values() for m in members}
        boxes = {n["id"]: (0, 0, 1, 1) for n in nodes if n["id"] not in stacked}
        boxes.update({k: (5, 5, 2, 2) for k in stacks})
        return SimpleNamespace(
            svg="<svg/>", width=10, height=5, boxes=boxes, stacks=stacks
        )


def test_file_nodes_carry_their_parent_directory_as_stack_label():
    # Arrange
    graph = SIBLING_GRAPH
    # Act
    stacks = {n.id: n.stack for n in build_scene(graph).nodes}
    # Assert
    assert stacks == {
        "f1": "data/raw/",
        "f2": "data/raw/",
        "f3": "./",
        "p1": None,
        "f4": "out/",
    }


def test_a_failing_file_is_never_stacked():
    # Arrange
    graph = {
        **SIBLING_GRAPH,
        "nodes": [
            {**n, "failure": {"kind": "changed"}} if n["id"] == "f2" else n
            for n in SIBLING_GRAPH["nodes"]
        ],
    }
    # Act
    stacks = {n.id: n.stack for n in build_scene(graph).nodes}
    # Assert
    assert stacks["f2"] is None


def test_every_member_of_a_stack_maps_to_the_stacked_box():
    # Arrange
    renderer = StackingRenderer()
    # Act
    rendering = render_graph(SIBLING_GRAPH, renderer=renderer)
    # Assert
    assert (
        rendering["stacks"],
        rendering["nodes"]["f1"],
        rendering["nodes"]["f2"],
        sorted(rendering["nodes"]),
    ) == (
        {"stack:f1": ["f1", "f2"]},
        [5.0, 5.0, 2.0, 2.0],
        [5.0, 5.0, 2.0, 2.0],
        ["f1", "f2", "f3", "f4", "p1"],
    )


def test_stack_false_sends_no_stack_labels():
    # Arrange
    renderer = StackingRenderer()
    # Act
    rendering = render_graph(SIBLING_GRAPH, renderer=renderer, stack=False)
    # Assert
    assert ("stacks" in rendering, any("stack" in n for n in renderer.calls[0])) == (
        False,
        False,
    )


def test_graph_render_port_draws_the_expanded_view_on_request():
    # Arrange
    adapter = GraphRenderEntry.adapter
    # Act
    rendering = adapter.render_graph(SIBLING_GRAPH, {"stack": False})
    # Assert
    assert "stacks" not in rendering


# --- drawing once per export, and a limit on drawn boxes -----------------


def test_a_shared_memo_draws_an_identical_graph_once():
    # Arrange
    renderer, memo = RecordingRenderer(), {}
    # Act
    first = render_graph(GRAPH, renderer=renderer, memo=memo)
    second = render_graph(GRAPH, renderer=renderer, memo=memo)
    # Assert
    assert (len(renderer.calls), first == second) == (1, True)


def test_a_different_state_is_drawn_again():
    # Arrange
    renderer, memo = RecordingRenderer(), {}
    # Act
    render_graph(GRAPH, renderer=renderer, memo=memo, state="supported")
    render_graph(GRAPH, renderer=renderer, memo=memo, state="not_supported")
    # Assert
    assert len(renderer.calls) == 2


def test_a_drawing_over_the_box_limit_is_refused():
    # Arrange
    renderer = RecordingRenderer()

    # Act
    def draw():
        render_graph(GRAPH, renderer=renderer, max_boxes=2)

    # Assert
    with pytest.raises(GraphTooLarge):
        draw()


def test_stacked_members_count_as_one_box_against_the_limit():
    # Arrange: 5 drawn nodes, two of them stacked into one box -> 4 boxes.
    renderer = StackingRenderer()
    # Act
    rendering = render_graph(SIBLING_GRAPH, renderer=renderer, max_boxes=4)
    # Assert
    assert rendering["stacks"] == {"stack:f1": ["f1", "f2"]}


def test_one_box_over_the_limit_after_stacking_is_refused():
    # Arrange
    renderer = StackingRenderer()

    # Act
    def draw():
        render_graph(SIBLING_GRAPH, renderer=renderer, max_boxes=3)

    # Assert
    with pytest.raises(GraphTooLarge):
        draw()
