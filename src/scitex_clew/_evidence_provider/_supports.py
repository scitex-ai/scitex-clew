#!/usr/bin/env python3
"""The claims a claim rests on, as nodes of its evidence graph (contract 1.6.0).

A claim with ``supports`` (see :mod:`scitex_clew._claim._supports`) gets, in
its graph, one node per support reached from it, transitively:

* a registered claim -> a ``claim`` node (label: its id);
* a citation (``cite:<key>``) -> a ``claim`` node (label: ``cite:<key>``);
* a code or config file (``file:<path>``) -> an ``input`` node (label: the
  path, ``hash``: the SHA-256 pinned when the claim was registered).

Each support node carries its own ``state`` (contract vocabulary), and an
edge of kind ``supports`` runs from the supporting node to the supported one.
The claim node itself (``"c"``) carries the claim's state too.
"""

from __future__ import annotations

from collections.abc import Mapping

from ._states import (
    NO_EVIDENCE_GRAPH,
    NOT_CHECKABLE,
    NOT_SUPPORTED,
    SUPPORTED,
    classify_outcome,
)

__all__ = ["add_support_nodes"]

_CITATION_STATES = {
    "verified": SUPPORTED,
    "suspect": NOT_CHECKABLE,
    "failed": NOT_SUPPORTED,
    # A reference an author declared real by hand (no lookup found it): the
    # author's word, shown with its reason, never "supported".
    "exception": NOT_CHECKABLE,
}


def _claim_state(claim_id: str, rows: Mapping) -> str:
    row = rows.get(claim_id)
    if row is None:
        return NOT_SUPPORTED  # not a registered claim: nothing backs it
    return classify_outcome(row.outcome, row.details or [])[0]


def _finding_state(finding: Mapping | None) -> str:
    if finding is None:
        return NO_EVIDENCE_GRAPH
    if finding.get("kind") == "citation":
        return _CITATION_STATES.get(finding.get("group"), NOT_SUPPORTED)
    return SUPPORTED if finding["outcome"] == "OK" else NOT_SUPPORTED


def add_support_nodes(
    graph: dict | None,
    claim_id: str,
    records: Mapping,
    rows: Mapping,
    *,
    state: str,
) -> dict | None:
    """Add the support closure of ``claim_id`` to ``graph`` (in place).

    ``records`` maps claim id -> :class:`~scitex_clew._claim.Claim`; ``rows``
    maps claim id -> its :class:`~scitex_clew._claim.ClaimVerification` in
    this report. A claim without supports returns ``graph`` unchanged; one
    with supports and no graph of its own gets a graph of its claim nodes.
    """
    record = records.get(claim_id)
    if record is None or not record.supports:
        return graph
    if graph is None:
        graph = {
            "nodes": [{"id": "c", "kind": "claim", "label": claim_id}],
            "edges": [],
            "summary": "rests on other claims; no source file of its own",
        }
    for node in graph["nodes"]:
        if node["id"] == "c":
            node["state"] = state

    ids: dict[str, str] = {claim_id: "c"}
    pending = [claim_id]
    while pending:
        current = pending.pop(0)
        rec = records.get(current)
        if rec is None:
            continue
        row = rows.get(current)
        findings = {f["entry"]: f for f in (getattr(row, "supports", None) or [])}
        for entry in rec.supports:
            if entry not in ids:
                ids[entry] = f"s{len(ids)}"
                graph["nodes"].append(
                    _node(ids[entry], entry, rec, findings.get(entry), rows)
                )
                if not entry.startswith(("cite:", "file:")):
                    pending.append(entry)
            graph["edges"].append(
                {"source": ids[entry], "target": ids[current], "kind": "supports"}
            )
    n = len(ids) - 1
    graph["summary"] = (
        f"{graph.get('summary') or ''}; rests on {n} supporting node(s)".lstrip("; ")
    )
    return graph


def _node(node_id: str, entry: str, rec, finding, rows) -> dict:
    if entry.startswith("file:"):
        return {
            "id": node_id,
            "kind": "input",
            "label": entry[len("file:") :],
            "hash": (rec.support_files or {}).get(entry),
            "state": _finding_state(finding),
        }
    if entry.startswith("cite:"):
        return {
            "id": node_id,
            "kind": "claim",
            "label": entry,
            "state": _finding_state(finding),
        }
    return {
        "id": node_id,
        "kind": "claim",
        "label": entry,
        "state": _claim_state(entry, rows),
    }


# EOF
