"""Sibling files are drawn as one box: clew's grouping hint and the rendering."""

from __future__ import annotations

from types import SimpleNamespace

from scitex_clew._evidence_provider import GraphRenderEntry
from scitex_clew._viz._graph_render import build_scene, render_graph

CONFIG_GRAPH = {
    "nodes": [
        {"id": "f1", "kind": "input", "label": "config/A.yaml", "hash": "a" * 64},
        {"id": "f2", "kind": "input", "label": "config/B.yaml", "hash": "b" * 64},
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
    graph = CONFIG_GRAPH
    # Act
    stacks = {n.id: n.stack for n in build_scene(graph).nodes}
    # Assert
    assert stacks == {
        "f1": "config/",
        "f2": "config/",
        "f3": "./",
        "p1": None,
        "f4": "out/",
    }


def test_a_failing_file_is_never_stacked():
    # Arrange
    graph = {
        **CONFIG_GRAPH,
        "nodes": [
            {**n, "failure": {"kind": "changed"}} if n["id"] == "f2" else n
            for n in CONFIG_GRAPH["nodes"]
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
    rendering = render_graph(CONFIG_GRAPH, renderer=renderer)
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
    rendering = render_graph(CONFIG_GRAPH, renderer=renderer, stack=False)
    # Assert
    assert ("stacks" in rendering, any("stack" in n for n in renderer.calls[0])) == (
        False,
        False,
    )


def test_graph_render_port_draws_the_expanded_view_on_request():
    # Arrange
    adapter = GraphRenderEntry.adapter
    # Act
    rendering = adapter.render_graph(CONFIG_GRAPH, {"stack": False})
    # Assert
    assert "stacks" not in rendering
