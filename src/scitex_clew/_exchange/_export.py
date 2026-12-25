#!/usr/bin/env python3
"""Build an evidence bundle from the host store, for one project.

Which runs: by default the runs that produced the project AS IT IS ON DISK —
a recorded, successful run is kept when every in-project output it recorded
is present with the recorded hash, and it is the newest such producer of at
least one of them. Superseded history (an older run whose outputs were since
overwritten) is not evidence for this snapshot and is left out;
``all_runs=True`` exports every recorded run instead.

Claims come from clew's evidence-provider report (the same strict verdict,
4-state vocabulary and minimal graph ``clew export-evidence`` emits), plus
the claim's :func:`~._precision.precision_of` and the bundle runs that
produced it. Every path is made repo-relative (:mod:`._relpaths`).

Cited references (1.1.0, ``citations``) come from the project's citation
store (:func:`._citations.bundle_citations`): key, DOI, check outcome and
group, when and by which resolver it was checked, and the resolved record,
so ``clew bundle rerun`` can ask whether each work is still there.
"""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path

from .._db._order import choose_newest, moment_text, say_uncertain
from ._canonical import sha256_file
from ._citations import bundle_citations
from ._precision import precision_of
from ._relpaths import external_name, relative_argv, relative_or_none

__all__ = ["BUNDLE_SCHEMA", "BUNDLE_SCHEMA_VERSION", "build_bundle"]

BUNDLE_SCHEMA = "scitex-clew.evidence-bundle"
BUNDLE_SCHEMA_VERSION = "1.1.0"
_EVERY_RUN = 1_000_000


def _metadata(run: dict) -> dict:
    raw = run.get("metadata")
    if not raw:
        return {}
    return json.loads(raw) if isinstance(raw, str) else dict(raw)


def _all_runs(db) -> list[dict]:
    """Every run of the project, the one started last first."""
    return db.list_runs(limit=_EVERY_RUN)


def _portable_hash(recorded: str, path: Path) -> str:
    """The recorded hash, upgraded from the legacy 32-char width when the file
    on disk has exactly those bytes."""
    from .._hash import hashes_match

    if len(recorded) == 64 or not path.is_file():
        return recorded
    current = sha256_file(path)
    return current if hashes_match(recorded, current) else recorded


def _files(db, sid: str, root: Path) -> tuple[dict, dict, list]:
    inputs: dict[str, str] = {}
    outputs: dict[str, str] = {}
    external: list[dict] = []
    for rec in db.get_file_records(sid):
        rel = relative_or_none(rec["file_path"], root)
        payload = rec.get("external")
        if isinstance(payload, str):
            payload = json.loads(payload)
        if rec["role"] == "input" and (payload or rel is None):
            via = (payload or {}).get("via")
            name = external_name(rec["file_path"], via, root)
            external.append({"path": name, "sha256": rec["hash"] or None,
                             "size": rec.get("size_bytes")})  # fmt: skip
            continue
        if rel is None:
            continue  # an output outside the project cannot travel with it
        target = outputs if rec["role"] == "output" else inputs
        target[rel] = _portable_hash(rec["hash"], root / rel)
    return inputs, outputs, external


def _interpreter(meta: dict) -> dict:
    python = meta.get("python") or {}
    return {"name": "python", "version": python.get("version")}


def _run_entry(db, run: dict, root: Path) -> dict:
    sid = run["session_id"]
    meta = _metadata(run)
    entry = meta.get("entry") or {}
    cwd_abs = Path(meta["cwd"]) if meta.get("cwd") else root
    cwd_rel = relative_or_none(cwd_abs, root)
    outside = cwd_rel is None
    if outside:  # recorded outside the project: replay from the root
        cwd_rel, cwd_abs = ".", root
    command = entry.get("command") if entry.get("kind") == "command" else None
    script = None if command else relative_or_none(run.get("script_path"), root)
    recorded = [str(a) for a in meta.get("argv") or []]
    if command is not None:
        argv = ["-c", command, *recorded[1:]]
    elif recorded and outside and script is not None:
        # argv[0] was relative to a cwd that does not travel: name the script
        argv = [script, *relative_argv(recorded[1:], root, cwd_abs)]
    elif recorded:
        argv = relative_argv(recorded, root, cwd_abs)
    elif script is not None:
        argv = relative_argv([str(root / script)], root, cwd_abs)
    else:
        argv = []
    inputs, outputs, external = _files(db, sid, root)
    run_dir = meta.get("sdir_run_final")
    return {
        "run_id": sid,
        "script": script,
        "script_sha256": run.get("script_hash"),
        "command": command,
        "argv": argv,
        "interpreter": _interpreter(meta),
        "cwd": cwd_rel,
        "inputs": inputs,
        "outputs": outputs,
        "external_inputs": external,
        "run_dir": relative_or_none(run_dir, root) if run_dir else None,
        "status": run.get("status") or "unknown",
        "started_at": moment_text(run.get("started_at")),
        "finished_at": moment_text(run.get("finished_at")),
    }


def _is_current(entry: dict, root: Path) -> bool:
    from .._hash import hashes_match

    if entry["status"] != "success" or not entry["outputs"]:
        return False
    for rel, recorded in entry["outputs"].items():
        path = root / rel
        if not path.is_file() or not hashes_match(recorded, sha256_file(path)):
            return False
    return True


def _select_current(entries: list[dict], root: Path, started: dict) -> list[dict]:
    """The newest current producer of each output (see module doc).

    ``entries`` are in the order of :func:`_all_runs`: newest first. Where that
    order is a guess, it is said (``started``: ``{run_id: started_at}``).
    """
    claimed: dict[str, str] = {}
    keep = []
    for entry in entries:
        if not _is_current(entry, root):
            continue
        sid = entry["run_id"]
        fresh = set(entry["outputs"]) - set(claimed)
        for rel in sorted(set(entry["outputs"]) - fresh):
            pair = [
                {"session_id": s, "recorded_at": started.get(s)}
                for s in (claimed[rel], sid)
            ]
            say_uncertain(None, rel, choose_newest(pair))
        if fresh:
            keep.append(entry)
            claimed = {**dict.fromkeys(entry["outputs"], sid), **claimed}
    return keep


def _edges(db, entries: list[dict]) -> list[dict]:
    ids = {e["run_id"] for e in entries}
    producer = {}
    for e in entries:  # oldest first: the newest producer stays
        for rel, digest in e["outputs"].items():
            producer[(rel, digest)] = e["run_id"]
    pairs = set()
    for e in entries:
        for parent in db.get_parents(e["run_id"]):
            if parent in ids and parent != e["run_id"]:
                pairs.add((parent, e["run_id"]))
        for rel, digest in e["inputs"].items():
            parent = producer.get((rel, digest))
            if parent and parent != e["run_id"]:
                pairs.add((parent, e["run_id"]))
    return [{"parent": p, "child": c} for p, c in sorted(pairs)]


def _portable_graph(graph: dict | None, root: Path) -> dict | None:
    """The evidence graph with any host path label made portable."""
    if not graph:
        return graph
    nodes = []
    for node in graph.get("nodes", []):
        node = dict(node)
        label = node.get("label") or ""
        if node.get("kind") in ("input", "output") and Path(label).is_absolute():
            rel = relative_or_none(label, root)
            node["label"] = rel if rel is not None else external_name(label, None, root)
        nodes.append(node)
    return {**graph, "nodes": nodes}


def _claims(
    root: Path, entries: list[dict], *, include_source_references: bool
) -> list[dict]:
    from .._claim import list_claims
    from .._core._source_reference import normalize_source_reference
    from .._evidence_provider import build_evidence_report

    # The bundle is a verification record: it needs each claim's graph, not
    # the pre-rendered SVG drawing of it (a reader draws its own). Drawing
    # every graph made one paper's bundle 161 MB and its export minutes long.
    # Graphs stay inline: the bundle schema carries each claim's own graph.
    report = build_evidence_report(
        root,
        None,
        {"with_graphs": True, "render_graphs": False, "shared_graphs": False},
    )
    records = {c.claim_id: c for c in list_claims(limit=10_000)}
    by_output: dict[str, list[str]] = {}
    for e in entries:
        for rel in e["outputs"]:
            by_output.setdefault(rel, []).append(e["run_id"])
    claims = []
    for c in report["claims"]:
        record = records.get(c["claim_id"])
        source = dict(c.get("source") or {})
        src_file = source.get("file")
        if src_file and Path(src_file).is_absolute():
            source["file"] = external_name(src_file, None, root)
        entry = {
            "claim_id": c["claim_id"],
            "claim_type": c.get("claim_type"),
            "location": c["location"],
            "stated_text": c.get("stated_text"),
            "stated_value": c.get("stated_value"),
            "precision": precision_of(
                c.get("stated_value"),
                record.tolerance if record else None,
                source.get("locator"),
            ),
            "source": source,
            "state": c["state"],
            "reason": c["reason"],
            "producing_runs": sorted(by_output.get(src_file or "", [])),
            "graph": _portable_graph(c.get("graph"), root),
        }  # fmt: skip
        if include_source_references and record and record.source_references:
            entry["source_references"] = [
                normalize_source_reference(reference)
                for reference in record.source_references
            ]
        claims.append(entry)
    return claims


def _clew_version() -> str | None:
    from .. import __version__

    return __version__


def build_bundle(
    project_root: str | Path,
    *,
    all_runs: bool = False,
    include_source_references: bool = False,
) -> dict:
    """Build an unsigned bundle, optionally including recorded source references."""
    from .._db import get_db
    from .._db._paths import project_root as project_root_cm

    root = Path(project_root).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"clew project root is not a directory: {root}")
    with project_root_cm(root):
        db = get_db()
        runs = _all_runs(db)
        entries = [_run_entry(db, run, root) for run in runs]
        if not all_runs:
            started = {r["session_id"]: r.get("started_at") for r in runs}
            entries = _select_current(entries, root, started)
        entries.reverse()  # oldest first
        edges = _edges(db, entries)
        claims = _claims(
            root, entries, include_source_references=include_source_references
        )
        citations = bundle_citations(root)
        project_id = db._runs.project
    return {
        "schema": BUNDLE_SCHEMA,
        "schema_version": BUNDLE_SCHEMA_VERSION,
        "exported_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "clew_version": _clew_version(),
        "project": {"project_id": project_id, "root_name": root.name},
        "runs": entries,
        "edges": edges,
        "claims": claims,
        "citations": citations,
    }


# EOF
