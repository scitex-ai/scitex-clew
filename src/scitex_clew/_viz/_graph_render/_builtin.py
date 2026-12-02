#!/usr/bin/env python3
"""The built-in engine: a scene drawn as plain SVG, standard library only.

Layered left-to-right layout (clew's own :func:`layered_layout`), boxes sized
from their text, cubic edges with arrowheads. Used when figrecipe is not
installed, or when asked for by name (``engine="builtin"``).
"""

from __future__ import annotations

from xml.sax.saxutils import escape, quoteattr

from .._image_layout import layered_layout
from ._scene import STYLES, Scene, SceneNode

__all__ = ["BuiltinEngine"]

_FONT_PX = 11.0
_LINE_PX = 15.0
_CHAR_PX = 6.6  # average advance of an 11 px sans-serif glyph
_PAD = 8.0
_MIN_W, _MAX_W = 120.0, 300.0
_COL_GAP, _ROW_GAP, _MARGIN = 56.0, 18.0, 12.0
_MAX_CHARS = int((_MAX_W - 2 * _PAD) / _CHAR_PX)


def _clip(text: str) -> str:
    """Keep the end of a long path (the file name is the informative part)."""
    return text if len(text) <= _MAX_CHARS else "…" + text[-(_MAX_CHARS - 1) :]


def _lines(node: SceneNode) -> list[str]:
    """Kind line, main text, and the failure line when the node failed."""
    rows = [_clip(node.kind_line), _clip(node.text)]
    if node.failure:
        rows.append(node.failure)
    return rows


def _size(node: SceneNode) -> tuple[float, float]:
    rows = _lines(node)
    width = max(len(text) for text in rows) * _CHAR_PX + 2 * _PAD
    return min(max(width, _MIN_W), _MAX_W), len(rows) * _LINE_PX + 2 * _PAD


def _shape(node: SceneNode, x: float, y: float, w: float, h: float) -> str:
    fill, stroke, stroke_w, dash, _bold = STYLES[node.style]
    line = f'stroke="{stroke}" stroke-width="{stroke_w:g}"'
    if dash:
        line += f' stroke-dasharray="{dash}"'
    style = f'{line} fill="{fill}"'
    if node.shape == "claim":
        d = min(12.0, w / 6)
        points = [
            (x + d, y),
            (x + w - d, y),
            (x + w, y + h / 2),
            (x + w - d, y + h),
            (x + d, y + h),
            (x, y + h / 2),
        ]
        pts = " ".join(f"{px:.1f},{py:.1f}" for px, py in points)
        return f'<polygon points="{pts}" {style}/>'
    radius = {"figure": h / 2, "database": 10.0, "process": 2.0}.get(node.shape, 6.0)
    out = f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{radius:.1f}" {style}/>'
    if node.shape == "process":  # double border marks a run
        out += (
            f'<rect x="{x + 4:.1f}" y="{y + 4:.1f}" width="{w - 8:.1f}" '
            f'height="{h - 8:.1f}" rx="1" fill="none" stroke-opacity="0.5" {line}/>'
        )
    return out


class BuiltinEngine:
    """Plain-SVG engine with no dependencies beyond the standard library."""

    name = "builtin"

    @property
    def version(self) -> str | None:
        from ... import __version__

        return __version__

    @staticmethod
    def available() -> bool:
        return True

    def render(self, scene: Scene) -> dict:
        sizes = {n.id: _size(n) for n in scene.nodes}
        layers = layered_layout(
            [{"id": n.id} for n in scene.nodes],
            [(e.source, e.target) for e in scene.edges],
            x_gap=1.0,
            y_gap=1.0,
        )
        columns: dict[int, list[str]] = {}
        for node_id, (lx, ly) in sorted(
            layers.items(), key=lambda kv: (kv[1][0], -kv[1][1])
        ):
            columns.setdefault(int(round(lx)), []).append(node_id)
        col_w = {c: max(sizes[i][0] for i in ids) for c, ids in columns.items()}
        col_h = {
            c: sum(sizes[i][1] for i in ids) + _ROW_GAP * (len(ids) - 1)
            for c, ids in columns.items()
        }
        height = max(col_h.values(), default=0.0) + 2 * _MARGIN
        boxes: dict[str, list[float]] = {}
        x = _MARGIN
        for c in sorted(columns):
            y = (height - col_h[c]) / 2
            for node_id in columns[c]:
                w, h = sizes[node_id]
                boxes[node_id] = [round(x + (col_w[c] - w) / 2, 1), round(y, 1), w, h]
                y += h + _ROW_GAP
            x += col_w[c] + _COL_GAP
        width = max(x - _COL_GAP + _MARGIN, 2 * _MARGIN)
        return {
            "svg": _svg(scene, boxes, width, height),
            "width": round(width, 1),
            "height": round(height, 1),
            "nodes": boxes,
        }


def _svg(
    scene: Scene, boxes: dict[str, list[float]], width: float, height: float
) -> str:
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.1f} {height:.1f}" '
        f'width="{width:.1f}" height="{height:.1f}" '
        f'font-family="DejaVu Sans, Arial, Helvetica, sans-serif" font-size="{_FONT_PX:g}">',
        '<defs><marker id="clew-arrow" viewBox="0 0 10 10" refX="10" refY="5" '
        'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        '<path d="M0,0 L10,5 L0,10 z" fill="#57606a"/></marker></defs>',
        f'<rect width="{width:.1f}" height="{height:.1f}" fill="#ffffff"/>',
    ]
    for edge in scene.edges:
        if edge.source not in boxes or edge.target not in boxes:
            continue
        sx, sy, sw, sh = boxes[edge.source]
        tx, ty, _tw, th = boxes[edge.target]
        x1, y1, x2, y2 = sx + sw, sy + sh / 2, tx, ty + th / 2
        bend = max((x2 - x1) / 2, 20.0)
        parts.append(
            f'<path class="edge" d="M{x1:.1f},{y1:.1f} C{x1 + bend:.1f},{y1:.1f} '
            f'{x2 - bend:.1f},{y2:.1f} {x2:.1f},{y2:.1f}" fill="none" stroke="#57606a" '
            'stroke-width="1.3" marker-end="url(#clew-arrow)"/>'
        )
        if edge.label:
            parts.append(
                f'<text x="{(x1 + x2) / 2:.1f}" y="{(y1 + y2) / 2 - 4:.1f}" text-anchor="middle" '
                f'font-style="italic" fill="#57606a">{escape(edge.label)}</text>'
            )
    for node in scene.nodes:
        x, y, w, h = boxes[node.id]
        parts.append(
            f'<g class="node" data-node-id={quoteattr(node.id)}>'
            f"<title>{escape(node.kind_line)}: {escape(node.text)}</title>"
        )
        parts.append(_shape(node, x, y, w, h))
        for row, text in enumerate(_lines(node)):
            weight = ' font-weight="bold"' if row == 2 else ""  # the failure line
            colour = "#24292f" if row else "#57606a"
            parts.append(
                f'<text x="{x + w / 2:.1f}" y="{y + _PAD + _LINE_PX * row + _FONT_PX:.1f}" '
                f'text-anchor="middle" fill="{colour}"{weight}>{escape(text)}</text>'
            )
        parts.append("</g>")
    parts.append("</svg>")
    return "".join(parts)


# EOF
