"""The figrecipe engine (skips where figrecipe with Diagram.to_svg is absent)."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from scitex_clew._viz._graph_render import FigrecipeEngine, build_scene

pytestmark = pytest.mark.skipif(
    not FigrecipeEngine.available(),
    reason="figrecipe with Diagram.to_svg not installed",
)

from ._graph import GRAPH, node


def test_figrecipe_engine_boxes_everynode():
    # Arrange
    engine = FigrecipeEngine()
    # Act
    drawn = engine.render(build_scene(GRAPH))
    # Assert
    assert sorted(drawn["nodes"]) == ["c", "f1", "f2", "p1"]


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
