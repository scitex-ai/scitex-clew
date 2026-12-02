#!/usr/bin/env python3
"""The figrecipe engine: a scene drawn with ``figrecipe.diagram.Diagram``.

Used by default when figrecipe is installed, so claim graphs share the
SciTeX figure styling. Needs ``Diagram.to_svg`` (figrecipe's fast in-memory
SVG path, which crops without a raster pass and reports box rectangles).
"""

from __future__ import annotations

from ._scene import STYLES, Scene

__all__ = ["FigrecipeEngine"]

#: scene shape -> figrecipe box shape
_SHAPES = {
    "process": "box",
    "input": "file",
    "output": "file",
    "figure": "document",
    "database": "cylinder",
    "claim": "stadium",
}
_MAX_CHARS = 44
_MM_PER_CHAR = 1.8  # bold box-title glyph advance at figrecipe's diagram size
_PAD_MM = 5.0
_GAP_MM = 10.0  # figrecipe auto_layout's default gap
_MARGIN_MM = 15.0  # and its default margin


def _plain(text: str) -> str:
    """matplotlib text without mathtext: a ``$`` pair would be parsed as TeX."""
    text = text if len(text) <= _MAX_CHARS else "…" + text[-(_MAX_CHARS - 1) :]
    return text.replace("$", r"\$")


def _box_size(scene: Scene) -> tuple[float, float]:
    """One box size (mm) that fits the longest line; uniform boxes read as a grid."""
    longest = max(
        (len(_plain(t)) for n in scene.nodes for t in (n.text, n.kind_line)), default=8
    )
    width = min(max(longest * _MM_PER_CHAR + 2 * _PAD_MM, 32.0), 84.0)
    rows = 3 if any(n.failure for n in scene.nodes) else 2
    return width, 8.0 + 5.0 * rows


def _canvas_mm(scene: Scene, box: tuple[float, float]) -> tuple[float, float]:
    """A canvas sized to the layered layout, so auto_layout need not stretch it.

    A fixed canvas is widened to its aspect ratio when a column is tall (a run
    reading 30 files), which spreads the columns far apart.
    """
    from collections import Counter

    from .._image_layout import layered_layout

    positions = layered_layout(
        [{"id": n.id} for n in scene.nodes],
        [(e.source, e.target) for e in scene.edges],
        x_gap=1.0,
        y_gap=1.0,
    )
    per_column = Counter(round(x) for x, _y in positions.values())
    columns, rows = len(per_column) or 1, max(per_column.values(), default=1)
    width = columns * box[0] + (columns - 1) * _GAP_MM + 2 * _MARGIN_MM
    height = rows * box[1] + (rows - 1) * _GAP_MM + 2 * _MARGIN_MM
    return width, height


class FigrecipeEngine:
    """Engine backed by figrecipe's diagram builder (optional dependency)."""

    name = "figrecipe"

    @property
    def version(self) -> str | None:
        import figrecipe

        return getattr(figrecipe, "__version__", None)

    @staticmethod
    def available() -> bool:
        try:
            from figrecipe.diagram import Diagram
        except ImportError:
            return False
        return hasattr(Diagram, "to_svg")

    def render(self, scene: Scene) -> dict:
        from figrecipe.diagram import Diagram

        box = _box_size(scene)
        width, height = _canvas_mm(scene, box)
        diagram = Diagram(width_mm=width, height_mm=height)
        for node in scene.nodes:
            fill, stroke, _width, _dash, _bold = STYLES[node.style]
            diagram.add_box(
                node.id,
                _plain(node.text),
                subtitle=_plain(node.kind_line),
                content=[node.failure] if node.failure else [],
                shape=_SHAPES.get(node.shape, "rounded"),
                fill_color=fill,
                border_color=stroke,
            )
        for edge in scene.edges:
            diagram.add_arrow(
                edge.source,
                edge.target,
                # Left-to-right layers: always leave right, enter left, so a
                # tall column fans in without arrows crossing boxes.
                source_anchor="right",
                target_anchor="left",
                label=_plain(edge.label) if edge.label else None,
            )
        diagram.auto_layout(layout="lr", box_size_mm=box)
        drawn = diagram.to_svg(validate=False)
        return {
            "svg": drawn.svg,
            "width": round(drawn.width, 1),
            "height": round(drawn.height, 1),
            "nodes": {key: list(box) for key, box in drawn.boxes.items()},
        }


# EOF
