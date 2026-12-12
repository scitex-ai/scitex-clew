#!/usr/bin/env python3
"""clew as an evidence provider (contract ``scitex-live-paper.evidence-report`` 1.5.0).

Coupling is only through the published, provider-neutral contract: clew does
not import scitex-live-paper, and scitex-live-paper does not import clew. It
discovers :class:`EvidenceEntry` through the ``scitex.livepaper.renderers``
entry-point group (``port = "evidence"``, ``name = "clew"``)::

    [project.entry-points."scitex.livepaper.renderers"]
    clew = "scitex_clew._evidence_provider:EvidenceEntry"

Out of process, ``clew export-evidence --out report.json`` writes the same
report as a file. Graphs are data only: the provenance common to several
claims is stored once in the report's ``graphs`` map and each claim's graph
refers to it (contract 1.5.0, :mod:`._shared`), and the reader draws.
``render_graphs=True`` (``--with-drawings``) also adds a pre-rendered SVG
``rendering`` per claim (contract 1.4.0, drawn by
:func:`scitex_clew.render_graph`) for offline viewers that cannot draw.

clew also fills live-paper's ``graph-render`` port (:class:`GraphRenderEntry`,
``name = "clew"``): live-paper hands it a contract graph that arrived without
a rendering, clew draws it, and live-paper only displays the result::

    clew-graph = "scitex_clew._evidence_provider:GraphRenderEntry"

The schema this package implements is vendored, version-pinned, as
``evidence-report.schema.1.5.0.json`` (the same file as scitex-live-paper's
``src/scitex_live_paper/evidence/evidence-report.schema.json``, schema
``$id`` ``.../evidence-report/1.5.0``). Bump it only together with
:data:`SCHEMA_VERSION`.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ._report import (
    PROVIDER_NAME,
    SCHEMA_ID,
    SCHEMA_VERSION,
    build_evidence_graph,
    build_evidence_report,
)
from ._shared import resolve_graph
from ._states import OUTCOME_STATES, STATES, classify_outcome

__all__ = [
    "OUTCOME_STATES",
    "PROVIDER_NAME",
    "SCHEMA_ID",
    "SCHEMA_PATH",
    "SCHEMA_VERSION",
    "STATES",
    "EvidenceAdapter",
    "EvidenceEntry",
    "GraphRenderAdapter",
    "GraphRenderEntry",
    "build_evidence_graph",
    "build_evidence_report",
    "classify_outcome",
    "load_schema",
    "resolve_graph",
]

#: The vendored, version-pinned contract schema.
SCHEMA_PATH = Path(__file__).with_name(f"evidence-report.schema.{SCHEMA_VERSION}.json")


def load_schema() -> dict:
    """The vendored evidence-report JSON Schema (draft 2020-12)."""
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


class EvidenceAdapter:
    """The ``evidence`` port: an evidence report and on-demand graphs."""

    def evidence_report(
        self,
        project_root: str,
        claim_ids: Sequence[str] | None,
        options: Mapping[str, Any],
    ) -> dict:
        return build_evidence_report(project_root, claim_ids, options)

    def evidence_graph(
        self, project_root: str, claim_id: str, options: Mapping[str, Any]
    ) -> dict | None:
        return build_evidence_graph(project_root, claim_id, options)


class EvidenceEntry:
    """Entry-point object for the ``scitex.livepaper.renderers`` group."""

    port = "evidence"
    name = PROVIDER_NAME
    adapter = EvidenceAdapter()


class GraphRenderAdapter:
    """The ``graph-render`` port: clew's graph data, drawn by figrecipe.

    ``options``: ``state`` (the claim's contract state), ``claim_type`` and
    ``stack`` (default True; False draws every file on its own -- the
    expanded view of a stacked drawing).
    Without figrecipe, or for a graph that cannot be drawn, it returns
    ``{"error": ...}``; live-paper then shows the node list only.
    """

    def render_graph(
        self, graph: Mapping[str, Any], options: Mapping[str, Any]
    ) -> dict:
        from .._viz._graph_render import render_graph

        opts = options or {}
        try:
            return render_graph(
                graph,
                state=opts.get("state"),
                claim_type=opts.get("claim_type"),
                stack=bool(opts.get("stack", True)),
            )
        except (KeyError, TypeError, ValueError, LookupError) as exc:
            return {"error": f"clew could not draw the graph: {exc}"}


class GraphRenderEntry:
    """Entry-point object for live-paper's ``graph-render`` port."""

    port = "graph-render"
    name = PROVIDER_NAME
    adapter = GraphRenderAdapter()


# EOF
