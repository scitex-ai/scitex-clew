#!/usr/bin/env python3
"""Shared provenance graphs of an evidence report (contract 1.5.0).

Many claims of one manuscript rest on the same provenance: the same source
file, written by the same runs from the same inputs. Their inline graphs
differ only in the claim node (its label is the claim id) and the edges into
it. Contract 1.5.0 stores the common part once, in the report's top-level
``graphs`` map, and each claim's ``graph`` refers to it:

* shared part = the claim graph without its ``kind == "claim"`` node(s) and
  without every edge touching them (``nodes`` and ``edges`` only);
* the claim's own object = ``{"ref": id, "nodes": [claim node(s)],
  "edges": [edges touching them], ...}`` plus every other key of the inline
  graph (``summary``, and ``rendering`` when drawings were asked for);
* graph id = ``"g" + sha256(canonical JSON of the shared part)[:16]``.

:func:`resolve_graph` is the reader's rule, kept here so clew's tests (and
any clew-side consumer) can turn a reference back into the inline graph.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

__all__ = ["graph_id", "resolve_graph", "share_graphs", "split_graph"]

CLAIM_KIND = "claim"
REF_KEY = "ref"


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def graph_id(shared: Mapping[str, Any]) -> str:
    """``"g"`` + the first 16 hex digits of the shared graph's SHA-256."""
    return "g" + hashlib.sha256(_canonical(shared).encode("utf-8")).hexdigest()[:16]


def split_graph(graph: Mapping[str, Any]) -> tuple[dict, dict]:
    """``(shared part, the claim's own object without its ref)``."""
    nodes = list(graph.get("nodes") or [])
    edges = list(graph.get("edges") or [])
    claim_ids = {n["id"] for n in nodes if n.get("kind") == CLAIM_KIND}

    def touches(edge: Mapping[str, Any]) -> bool:
        return edge.get("source") in claim_ids or edge.get("target") in claim_ids

    shared = {
        "nodes": [n for n in nodes if n["id"] not in claim_ids],
        "edges": [e for e in edges if not touches(e)],
    }
    own = {
        "nodes": [n for n in nodes if n["id"] in claim_ids],
        "edges": [e for e in edges if touches(e)],
    }
    own.update({k: v for k, v in graph.items() if k not in ("nodes", "edges")})
    return shared, own


def share_graphs(claims: list[dict]) -> dict[str, dict]:
    """Move each claim's common graph into a shared map; returns ``graphs``.

    Rewrites, in place, every claim whose ``graph`` is an inline graph into
    the reference form. A claim without a ``graph`` key or with
    ``graph: null`` is left as is. Identical shared parts get one entry.
    """
    graphs: dict[str, dict] = {}
    for claim in claims:
        graph = claim.get("graph")
        if not isinstance(graph, dict) or REF_KEY in graph:
            continue
        shared, own = split_graph(graph)
        gid = graph_id(shared)
        graphs.setdefault(gid, shared)
        claim["graph"] = {REF_KEY: gid, **own}
    return graphs


def resolve_graph(
    graph: Mapping[str, Any] | None, graphs: Mapping[str, Mapping[str, Any]]
) -> dict | None:
    """A claim's ``graph`` as an inline graph (the reader's 1.5.0 rule).

    ``None`` stays ``None``; an inline graph is returned as a copy. For a
    reference: the base nodes with any node the claim also lists replaced
    by the claim's version, then the claim's other nodes; the base edges
    then the claim's, exact duplicates dropped; every other key from the
    claim over the base; ``ref`` dropped. An unknown ref raises
    :class:`KeyError` (a contract error).
    """
    if graph is None:
        return None
    if REF_KEY not in graph:
        return dict(graph)
    ref = graph[REF_KEY]
    if ref not in graphs:
        raise KeyError(f"evidence graph refers to an unknown shared graph: {ref!r}")
    base = graphs[ref]
    own_nodes = list(graph.get("nodes") or [])
    own_by_id = {n["id"]: n for n in own_nodes}
    base_ids = {n["id"] for n in base.get("nodes") or []}
    nodes = [own_by_id.get(n["id"], n) for n in base.get("nodes") or []]
    nodes += [n for n in own_nodes if n["id"] not in base_ids]
    edges: list = []
    seen: set[str] = set()
    for edge in [*(base.get("edges") or []), *(graph.get("edges") or [])]:
        key = _canonical(edge)
        if key not in seen:
            seen.add(key)
            edges.append(edge)
    out = {k: v for k, v in base.items() if k not in ("nodes", "edges")}
    out.update({k: v for k, v in graph.items() if k not in ("nodes", "edges", REF_KEY)})
    return {"nodes": nodes, "edges": edges, **out}


# EOF
