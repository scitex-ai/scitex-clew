"""Claim-graph rendering: scene wording, engines, injection, contract shape.

Real engines only. The figrecipe engine tests skip where figrecipe (with
``Diagram.to_svg``) is not installed; the built-in engine always runs.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from scitex_clew._evidence_provider import GraphRenderEntry
from scitex_clew._viz._graph_render import (
    BuiltinEngine,
    FigrecipeEngine,
    available_engines,
    build_scene,
    render_graph,
    resolve_engine,
)

GRAPH = {
    "nodes": [
        {
            "id": "f1",
            "kind": "input",
            "label": "data/raw <&> x.csv",
            "hash": "a1b2c3d4e5f6",
        },
        {
            "id": "p1",
            "kind": "process",
            "label": "run-1",
            "script": {"file": "scripts/train.py", "hash": "0123456789abcdef"},
        },
        {
            "id": "f2",
            "kind": "output",
            "label": "results/m.json",
            "failure": {"kind": "changed", "detail": "hash differs"},
        },
        {"id": "c", "kind": "claim", "label": "acc"},
    ],
    "edges": [
        {"source": "f1", "target": "p1"},
        {"source": "p1", "target": "f2"},
        {"source": "f2", "target": "c"},
    ],
}

needs_figrecipe = pytest.mark.skipif(
    not FigrecipeEngine.available(),
    reason="figrecipe with Diagram.to_svg not installed",
)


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


def _node(scene, node_id):
    return next(n for n in scene.nodes if n.id == node_id)


def test_scene_names_a_script_run_by_its_script():
    # Arrange
    scene = build_scene(GRAPH)
    # Act
    run = _node(scene, "p1")
    # Assert
    assert (run.text, run.kind_line) == (
        "scripts/train.py",
        "Processing · Script · 012345",
    )


def test_scene_marks_a_failing_node_in_text_not_only_colour():
    # Arrange
    scene = build_scene(GRAPH)
    # Act
    node = _node(scene, "f2")
    # Assert
    assert (node.style, node.failure) == ("failing", "FAILED: CHANGED")


def test_scene_styles_the_claim_by_its_state():
    # Arrange
    scene = build_scene(GRAPH, state="supported", claim_type="figure")
    # Act
    claim = _node(scene, "c")
    # Assert
    assert (claim.style, claim.kind_line) == ("supported", "Claim · Figure")


def test_scene_shows_the_file_feeding_a_figure_claim_as_a_figure():
    # Arrange
    graph = {
        **GRAPH,
        "nodes": [n for n in GRAPH["nodes"] if n["id"] != "f2"]
        + [{"id": "f2", "kind": "output", "label": "fig.png"}],
    }
    # Act
    node = _node(build_scene(graph, claim_type="figure"), "f2")
    # Assert
    assert node.shape == "figure"


def test_builtin_engine_writes_parseable_svg_with_escaped_labels():
    # Arrange
    engine = BuiltinEngine()
    # Act
    drawn = engine.render(build_scene(GRAPH))
    # Assert
    assert ET.fromstring(drawn["svg"]).tag.endswith("svg")


def test_builtin_engine_boxes_every_node_inside_the_drawing():
    # Arrange
    engine = BuiltinEngine()
    # Act
    drawn = engine.render(build_scene(GRAPH))
    # Assert
    assert sorted(drawn["nodes"]) == ["c", "f1", "f2", "p1"] and all(
        x >= 0 and y >= 0 and x + w <= drawn["width"] and y + h <= drawn["height"]
        for x, y, w, h in drawn["nodes"].values()
    )


def test_builtin_engine_lays_a_chain_out_left_to_right():
    # Arrange
    engine = BuiltinEngine()
    # Act
    boxes = engine.render(build_scene(GRAPH))["nodes"]
    # Assert
    assert boxes["f1"][0] < boxes["p1"][0] < boxes["f2"][0] < boxes["c"][0]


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


def test_builtin_is_always_available():
    # Arrange / no setup: the built-in engine has no dependencies.
    # Act
    names = available_engines()
    # Assert
    assert "builtin" in names


def test_auto_prefers_figrecipe_only_when_it_is_usable():
    # Arrange
    expected = "figrecipe" if FigrecipeEngine.available() else "builtin"
    # Act
    engine = resolve_engine("auto")
    # Assert
    assert engine.name == expected


@needs_figrecipe
def test_figrecipe_engine_boxes_every_node():
    # Arrange
    engine = FigrecipeEngine()
    # Act
    drawn = engine.render(build_scene(GRAPH))
    # Assert
    assert sorted(drawn["nodes"]) == ["c", "f1", "f2", "p1"]


@needs_figrecipe
def test_figrecipe_engine_survives_dollar_signs_in_paths():
    # Arrange: a "$...$" pair would be parsed as mathtext by matplotlib.
    graph = {
        "nodes": [
            {"id": "a", "kind": "input", "label": "$HOME/x$y.csv"},
            {"id": "c", "kind": "claim", "label": "k"},
        ],
        "edges": [{"source": "a", "target": "c"}],
    }
    # Act
    drawn = FigrecipeEngine().render(build_scene(graph))
    # Assert
    assert ET.fromstring(drawn["svg"]).tag.endswith("svg")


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
