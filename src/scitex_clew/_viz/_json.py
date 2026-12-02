#!/usr/bin/env python3
# Timestamp: "2026-02-01 (ywatanabe)"
# File: /home/ywatanabe/proj/scitex-python/src/scitex/verify/_viz/_json.py
"""JSON graph export for verification DAG."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

PathMode = Literal["name", "relative", "absolute"]


def format_path(path: str, mode: PathMode) -> str:
    """Format path according to display mode."""
    if not path or path == "unknown":
        return "unknown"
    p = Path(path)
    if mode == "name":
        return p.name
    elif mode == "relative":
        try:
            return str(p.relative_to(Path.cwd()))
        except ValueError:
            return str(p)
    else:  # absolute
        return str(p.resolve())


def verify_file_hash(path: str, stored_hash: str) -> bool:
    """Check if file's current hash matches stored hash."""
    from .._hash import hash_file

    try:
        current_hash = hash_file(path)
        return current_hash == stored_hash
    except (FileNotFoundError, OSError):
        return False


def file_to_node_id(file_path: str) -> str:
    """Convert file path to unique, valid node ID."""
    import hashlib

    h = hashlib.md5(file_path.encode()).hexdigest()[:8]
    name = Path(file_path).name.replace(".", "_").replace("-", "_").replace(" ", "_")
    return f"file_{name}_{h}"


def generate_dag_json(
    session_id: str | None = None,
    target_file: str | None = None,
    target_files: list[str] | None = None,
    claims: bool = False,
    path_mode: PathMode = "name",
    minimal: bool = False,
    level: int = 1,
) -> dict[str, Any]:
    """
    Generate JSON representation of verification DAG.

    Uses node-link format compatible with D3.js and other visualization libraries.

    Parameters
    ----------
    session_id : str, optional
        Start from this session
    target_file : str, optional
        Start from session that produced this file
    path_mode : str, optional
        Path display mode: "name", "relative", or "absolute"
    minimal : bool, optional
        Draw only the file-level pruned graph (runs and files on a path to
        the target(s); see ``scitex_clew.prune``). Ignored in session mode.
    level : int, optional
        Prune level when ``minimal``.

    Returns
    -------
    dict
        Graph in node-link format with keys:
        - nodes: list of {id, type, name, status, hash, ...}
        - links: list of {source, target, type}
        - metadata: {generated_at, target_file, ...}
    """
    from .._chain import verify_chain, verify_run
    from .._db import get_db

    db = get_db()
    nodes = []
    links = []
    node_ids = set()

    # Multi-target DAG mode
    if target_files or claims:
        return _generate_dag_json_multi(
            target_files=target_files,
            claims=claims,
            path_mode=path_mode,
            minimal=minimal,
            level=level,
        )

    # chain_ids is leaf-first (reversed below to draw sources first); both
    # branches come from the ONE lineage resolver (see _chain._routes).
    pruned = None
    if target_file:
        chain = verify_chain(target_file, minimal=minimal, level=level)
        pruned = chain.pruned
        chain_ids = [run.session_id for run in reversed(chain.runs)]
    elif session_id and db.get_run(session_id) is None:
        chain_ids = []  # unknown session: nothing to draw
    elif session_id:
        from .._chain._routes import resolve_lineage

        chain_ids = list(reversed(resolve_lineage([session_id], db=db).roots_first()))
    else:
        chain_ids = []

    if not chain_ids:
        return {
            "nodes": [],
            "links": [],
            "metadata": {"generated_at": datetime.now().isoformat(), "empty": True},
        }

    # Collect runs data
    runs_data = []
    for sid in chain_ids:
        run = db.get_run(sid)
        verification = verify_run(
            sid, pruned_files=pruned.run_files(sid) if pruned else None
        )
        inputs = restrict_to_pruned(
            db.get_file_hashes(sid, role="input"), pruned, sid, "input"
        )
        outputs = restrict_to_pruned(
            db.get_file_hashes(sid, role="output"), pruned, sid, "output"
        )
        runs_data.append(
            {
                "session_id": sid,
                "run": run,
                "verification": verification,
                "inputs": inputs,
                "outputs": outputs,
            }
        )

    # Process in reverse order (oldest first)
    runs_data = list(reversed(runs_data))

    for i, data in enumerate(runs_data):
        sid = data["session_id"]
        run = data["run"]
        verification = data["verification"]
        inputs = data["inputs"]
        outputs = data["outputs"]

        # Script node
        script_id = f"script_{i}"
        script_path = run.get("script_path", "unknown") if run else "unknown"
        nodes.append(
            {
                "id": script_id,
                "type": "script",
                "name": format_path(script_path, path_mode),
                "path": script_path,
                "session_id": sid,
                "status": "verified" if verification.is_verified else "failed",
                "verified_from_scratch": verification.is_verified_from_scratch,
                "hash": run.get("script_hash") if run else None,
            }
        )
        node_ids.add(script_id)

        # Input file nodes
        for fpath, stored_hash in inputs.items():
            file_id = file_to_node_id(fpath)
            if file_id not in node_ids:
                file_ok = verify_file_hash(fpath, stored_hash)
                nodes.append(
                    {
                        "id": file_id,
                        "type": "file",
                        "role": "input",
                        "name": format_path(fpath, path_mode),
                        "path": fpath,
                        "status": "verified" if file_ok else "failed",
                        "hash": stored_hash,
                    }
                )
                node_ids.add(file_id)
            links.append({"source": file_id, "target": script_id, "type": "input"})

        # Output file nodes
        for fpath, stored_hash in outputs.items():
            file_id = file_to_node_id(fpath)
            if file_id not in node_ids:
                file_ok = verify_file_hash(fpath, stored_hash)
                nodes.append(
                    {
                        "id": file_id,
                        "type": "file",
                        "role": "output",
                        "name": format_path(fpath, path_mode),
                        "path": fpath,
                        "status": "verified" if file_ok else "failed",
                        "hash": stored_hash,
                    }
                )
                node_ids.add(file_id)
            links.append({"source": script_id, "target": file_id, "type": "output"})

    return {
        "nodes": nodes,
        "links": links,
        "metadata": {
            "generated_at": datetime.now().isoformat(),
            "target_file": target_file,
            "session_id": session_id,
            "num_runs": len(runs_data),
            "num_files": len([n for n in nodes if n["type"] == "file"]),
            **_pruned_metadata(pruned),
        },
    }


def restrict_to_pruned(files: dict, pruned, sid: str, role: str) -> dict:
    """Keep only the files the pruned graph kept for ``sid`` (no-op without one)."""
    if pruned is None:
        return files
    keep = pruned.run_files(sid)[role]
    return {p: h for p, h in files.items() if p in keep}


def _pruned_metadata(pruned) -> dict:
    if pruned is None:
        return {}
    level, counts = pruned.level, pruned.counts()
    # ``slice_level`` / ``slice_counts`` are the deprecated 0.38 keys, kept
    # beside the new ones for JSON consumers until 1.0.0.
    return {
        "prune_level": level,
        "prune_counts": counts,
        "slice_level": level,
        "slice_counts": dict(counts),
    }


def _generate_dag_json_multi(
    target_files: list[str] | None = None,
    claims: bool = False,
    path_mode: PathMode = "name",
    minimal: bool = False,
    level: int = 1,
) -> dict[str, Any]:
    """Generate JSON DAG for multiple targets."""
    from datetime import datetime

    from .._db import get_db

    if claims:
        from .._claim import verify_claims_dag

        dag = verify_claims_dag(minimal=minimal, level=level)
    elif target_files:
        from .._chain import verify_dag

        dag = verify_dag(target_files, minimal=minimal, level=level)
    else:
        return {
            "nodes": [],
            "links": [],
            "metadata": {"generated_at": datetime.now().isoformat(), "empty": True},
        }

    if not dag.runs:
        return {
            "nodes": [],
            "links": [],
            "metadata": {"generated_at": datetime.now().isoformat(), "empty": True},
        }

    db = get_db()
    nodes = []
    links = []
    node_ids = set()
    verifications = {r.session_id: r for r in dag.runs}

    for i, sid in enumerate(dag.topological_order):
        run = db.get_run(sid)
        verification = verifications.get(sid)
        if not verification:
            continue
        inputs = restrict_to_pruned(
            db.get_file_hashes(sid, role="input"), dag.pruned, sid, "input"
        )
        outputs = restrict_to_pruned(
            db.get_file_hashes(sid, role="output"), dag.pruned, sid, "output"
        )

        script_id = f"script_{i}"
        script_path = run.get("script_path", "unknown") if run else "unknown"
        nodes.append(
            {
                "id": script_id,
                "type": "script",
                "name": format_path(script_path, path_mode),
                "path": script_path,
                "session_id": sid,
                "status": "verified" if verification.is_verified else "failed",
                "hash": run.get("script_hash") if run else None,
            }
        )
        node_ids.add(script_id)

        for fpath, stored_hash in inputs.items():
            file_id = file_to_node_id(fpath)
            if file_id not in node_ids:
                file_ok = verify_file_hash(fpath, stored_hash)
                nodes.append(
                    {
                        "id": file_id,
                        "type": "file",
                        "role": "input",
                        "name": format_path(fpath, path_mode),
                        "path": fpath,
                        "status": "verified" if file_ok else "failed",
                        "hash": stored_hash,
                    }
                )
                node_ids.add(file_id)
            links.append({"source": file_id, "target": script_id, "type": "input"})

        for fpath, stored_hash in outputs.items():
            file_id = file_to_node_id(fpath)
            if file_id not in node_ids:
                file_ok = verify_file_hash(fpath, stored_hash)
                nodes.append(
                    {
                        "id": file_id,
                        "type": "file",
                        "role": "output",
                        "name": format_path(fpath, path_mode),
                        "path": fpath,
                        "status": "verified" if file_ok else "failed",
                        "hash": stored_hash,
                    }
                )
                node_ids.add(file_id)
            links.append({"source": script_id, "target": file_id, "type": "output"})

    return {
        "nodes": nodes,
        "links": links,
        "metadata": {
            "generated_at": datetime.now().isoformat(),
            "target_files": target_files,
            "dag_mode": True,
            "topological_order": dag.topological_order,
            "num_runs": len(dag.runs),
            "num_files": len([n for n in nodes if n["type"] == "file"]),
            **_pruned_metadata(dag.pruned),
        },
    }


# EOF
