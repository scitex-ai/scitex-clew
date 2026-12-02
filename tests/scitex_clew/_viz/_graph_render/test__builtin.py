"""The built-in engine: standard-library SVG, always available."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from scitex_clew._viz._graph_render import BuiltinEngine, available_engines, build_scene

from ._graph import GRAPH, node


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


def test_builtin_is_always_available():
    # Arrange / no setup: the built-in engine has no dependencies.
    # Act
    names = available_engines()
    # Assert
    assert "builtin" in names
