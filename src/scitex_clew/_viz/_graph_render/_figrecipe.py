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

        diagram = Diagram(width_mm=170, height_mm=120)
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
                label=_plain(edge.label) if edge.label else None,
            )
        diagram.auto_layout(layout="lr", box_size_mm=_box_size(scene))
        drawn = diagram.to_svg(validate=False)
        return {
            "svg": drawn.svg,
            "width": round(drawn.width, 1),
            "height": round(drawn.height, 1),
            "nodes": {key: list(box) for key, box in drawn.boxes.items()},
        }


# EOF
