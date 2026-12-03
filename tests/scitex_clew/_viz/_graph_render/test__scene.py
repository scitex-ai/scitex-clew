"""Scene wording: what a claim graph says, independent of any engine."""

from __future__ import annotations

from scitex_clew._viz._graph_render import build_scene

from ._graph import GRAPH, node


def test_scene_names_a_script_run_by_its_script():
    # Arrange
    scene = build_scene(GRAPH)
    # Act
    run = node(scene, "p1")
    # Assert
    assert (run.text, run.kind_line) == (
        "scripts/train.py",
        "Processing · Script · 012345",
    )


def test_scene_marks_a_failing_node_in_text_not_only_colour():
    # Arrange
    scene = build_scene(GRAPH)
    # Act
    found = node(scene, "f2")
    # Assert
    assert (found.style, found.failure) == ("failing", "FAILED: CHANGED")


def test_scene_styles_the_claim_by_its_state():
    # Arrange
    scene = build_scene(GRAPH, state="supported", claim_type="figure")
    # Act
    claim = node(scene, "c")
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
    found = node(build_scene(graph, claim_type="figure"), "f2")
    # Assert
    assert found.shape == "figure"


def test_scene_labels_an_author_interpretation_edge_and_source():
    # Arrange (moved from live-paper's mermaid test: the wording lives here now)
    graph = {
        "nodes": [
            {
                "id": "raw",
                "label": "data.csv",
                "kind": "input",
                "author_registered": True,
            },
            {"id": "said", "label": "The method is reliable", "kind": "claim"},
        ],
        "edges": [
            {"source": "raw", "target": "said", "relation": "author_interpretation"}
        ],
    }
    # Act
    scene = build_scene(graph, state="supported")
    # Assert
    assert (
        node(scene, "raw").kind_line,
        node(scene, "said").kind_line,
        scene.edges[0].label,
    ) == (
        "Input · Author-registered source",
        "Claim · Author interpretation",
        "Author interpretation",
    )
