#!/usr/bin/env python3
"""What differs between two claim graphs of one claim, as ``git diff`` would say.

The graph of today is compared with the graph of an earlier source of the claim:

* the one in an earlier ``claims.json`` (``against=``), for example the file that
  was committed with the first submission of a paper; or
* the last source the author accepted, when the claim has an open notice
  (:mod:`._source_change`).

No graph is stored for this. An earlier source is a file and its hash; the run
that wrote it is still in the record, and its graph is built from there.

Files and scripts are matched by path and compared by recorded hash, so nothing
is executed. Two graphs that differ do not mean that a result is wrong: the
comparison shows what to look at.
"""

from __future__ import annotations

import json
from pathlib import Path

__all__ = ["claim_diff", "format_claim_diff"]


def _nodes(graph) -> dict[str, dict[str, str | None]]:
    """``{"script": {path: hash}, "file": {path: hash}}`` of a pruned graph."""
    scripts = {s["path"]: s.get("hash") for s in graph.scripts.values()}
    files = {p: h for p, h in graph.file_hashes.items() if p not in scripts}
    return {"script": scripts, "file": files}


def _compare(before: dict, now: dict) -> list[dict]:
    out = []
    for kind in ("script", "file"):
        a, b = before[kind], now[kind]
        for path in sorted(a.keys() | b.keys()):
            if path not in b:
                change = "removed"
            elif path not in a:
                change = "added"
            elif a[path] != b[path]:
                change = "changed"
            else:
                continue
            out.append(
                {
                    "kind": kind,
                    "path": path,
                    "change": change,
                    "before": a.get(path),
                    "now": b.get(path),
                }
            )
    return out


def _earlier_source(claim, against) -> tuple[str, str | None]:
    """``(file, hash)`` of the source to compare with."""
    if against is None:
        if not claim.source_change:
            raise ValueError(
                f"claim {claim.claim_id!r} has no earlier source on record; name an "
                f"earlier claims.json with against="
            )
        before = claim.source_change["before"]
        return before["source_file"], before.get("source_hash")
    document = json.loads(Path(against).read_text())
    for entry in document.get("claims") or []:
        if entry.get("claim_id") == claim.claim_id:
            break
    else:
        raise ValueError(f"claim {claim.claim_id!r} is not in {against}")
    source = entry.get("source_file")
    if not source:
        raise ValueError(f"claim {claim.claim_id!r} has no source file in {against}")
    from .._db._paths import _find_project_root

    return str(Path(_find_project_root()) / source), entry.get("source_hash")


def claim_diff(claim_id_or_location: str, against=None, level: int = 1) -> dict:
    """The difference between a claim's earlier and present claim graph.

    Returns ``{"claim_id", "before", "now", "changes"}``; ``changes`` lists
    ``{"kind": "script"|"file", "path", "change": "added"|"removed"|"changed",
    "before", "now"}`` with the hashes. An earlier run that is not in this record
    raises ``ValueError``: an empty list always means "no difference".
    """
    from .._db._paths import with_project_root

    return with_project_root(_claim_diff)(claim_id_or_location, against, level)


def _claim_diff(claim_id_or_location, against, level) -> dict:
    from .._chain._prune import build_pruned_graph
    from .._db import get_db
    from ._model import _resolve_claim

    db = get_db()
    claim = _resolve_claim(claim_id_or_location, db)
    if claim is None:
        raise ValueError(f"no claim found for {claim_id_or_location!r}")
    if not claim.source_file:
        raise ValueError(f"claim {claim.claim_id!r} has no source file")
    sides = {}
    for side, seed in (
        ("before", _earlier_source(claim, against)),
        ("now", (claim.source_file, claim.source_hash)),
    ):
        graph = build_pruned_graph([], seeds=[seed], level=level, db=db)
        if graph.unproduced_targets:
            raise ValueError(f"the run that wrote {seed[0]} ({side}) is not on record")
        sides[side] = (seed, _nodes(graph))
    return {
        "claim_id": claim.claim_id,
        **{
            side: {"source_file": seed[0], "source_hash": seed[1]}
            for side, (seed, _) in sides.items()
        },
        "changes": _compare(sides["before"][1], sides["now"][1]),
    }


def format_claim_diff(diff: dict) -> str:
    """``- removed``, ``+ added``, ``~ changed``; one line per script or file."""
    from ._source_change import _shown

    def short(value) -> str:
        return (value or "no hash")[:8]

    if not diff["changes"]:
        return f"{diff['claim_id']}: same scripts and files"
    lines = [f"{diff['claim_id']}: {len(diff['changes'])} difference(s)"]
    for c in diff["changes"]:
        mark = {"removed": "-", "added": "+", "changed": "~"}[c["change"]]
        hashes = (
            f"{short(c['before'])} -> {short(c['now'])}"
            if c["change"] == "changed"
            else short(c["before"] if c["change"] == "removed" else c["now"])
        )
        lines.append(f"  {mark} {c['kind']:<6} {_shown(c['path'])} ({hashes})")
    return "\n".join(lines)
