#!/usr/bin/env python3
"""A claim's level-1 pruned provenance graph as a contract evidence graph.

Node kinds (contract ``scitex-live-paper.evidence-report`` 1.x):

* each kept run -> ``process`` (label: the run's session id; an optional
  ``script`` identifies the recorded in-project script and its hash);
* each kept file -> ``output`` when some kept run wrote it, else ``input``
  (label: the path relative to the project root, ``hash``: its recorded
  SHA-256). An input read from outside the project has ``external: true``
  and is named by the in-project path it was read through, else
  ``<external>/<file name>``: a reader gets no path of the build host. The
  store keeps the full path;
* the claim itself -> ``claim``.

Edges: input file -> run (``input``), run -> output file (``output``) and
each pruned graph target (the claim's source file) -> claim (``supports``).
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

__all__ = ["is_external", "pruned_to_graph", "relative_to_root"]


def relative_to_root(path: str | None, root: Path) -> str | None:
    """``path`` relative to ``root`` when inside it, else unchanged.

    The shared export rule (:func:`.._exchange._relpaths.portable_path`):
    lexical first, so an in-project symlink keeps its in-project name.
    """
    from .._exchange._relpaths import portable_path

    return portable_path(path, root)[0] if path else path


def is_external(path: str | None, root: Path) -> bool:
    """Whether a recorded path lies outside ``root`` (kept absolute)."""
    from .._exchange._relpaths import portable_path

    return bool(path) and portable_path(path, root)[1]


def _external_labels(paths: list[str], sl, root: Path) -> dict[str, str]:
    """Reader-facing name of each external path.

    Two different files that would share a name are told apart by the start
    of their recorded hash (``<external>/summary.json [3fa2c1d0]``).
    """
    from .._exchange._relpaths import external_name

    names = {
        p: external_name(p, (sl.external.get(p) or {}).get("via"), root) for p in paths
    }
    shared = Counter(names.values())
    return {
        p: f"{name} [{digest[:8]}]"
        if shared[name] > 1 and (digest := sl.file_hashes.get(p))
        else name
        for p, name in names.items()
    }


def _unique(edges: list[dict]) -> list[dict]:
    """Edges without exact repeats (e.g. a run that read one file twice)."""
    seen: set[tuple] = set()
    out = []
    for edge in edges:
        key = (edge["source"], edge["target"], edge.get("kind"))
        if key not in seen:
            seen.add(key)
            out.append(edge)
    return out


def _script_of_run(run: dict, root: Path) -> dict:
    """The recorded script of a run, ``{file, hash}``, relative to the project.

    A script that is not known, or that lies outside the project, is
    ``{"file": None, "hash": None}``: a reader then says "not checked". Without
    the field the run would read as a step that never had a script.
    """
    script_path = run.get("script_path")
    if script_path:
        path = Path(script_path)
        # Paths are identified by the recorded absolute path. Resolving
        # today could swap an original script identity for a new symlink.
        if path.is_absolute() and path.is_relative_to(root) and ".." not in path.parts:
            return {
                "file": path.relative_to(root).as_posix(),
                "hash": run.get("script_hash") or None,
            }
    return {"file": None, "hash": None}


def pruned_to_graph(
    sl,
    claim_id: str,
    root: Path,
    *,
    run_lookup=None,
    file_ids: dict[str, str] | None = None,
) -> dict:
    """Convert a :class:`~scitex_clew._chain._prune.PrunedGraph`.

    ``file_ids``, when given, is filled with ``{recorded path: node id}``, so
    a caller finds a file's node by its path and not by its label.
    """
    nodes: list[dict] = []
    edges: list[dict] = []
    file_ids = {} if file_ids is None else file_ids
    written = {p for sid in sl.runs for p in sl.run_outputs.get(sid, [])}
    drawn = {*sl.targets}
    for sid in sl.runs:
        drawn.update(sl.run_inputs.get(sid, []), sl.run_outputs.get(sid, []))
    external = _external_labels(
        sorted(p for p in drawn if is_external(p, root)), sl, root
    )

    def file_node(path: str) -> str:
        if path not in file_ids:
            file_ids[path] = f"f{len(file_ids) + 1}"
            node = {
                "id": file_ids[path],
                "kind": "output" if path in written else "input",
                "label": external.get(path) or relative_to_root(path, root),
                "hash": sl.file_hashes.get(path),
            }
            if path in sl.external or is_external(path, root):
                node["external"] = True
            nodes.append(node)
        return file_ids[path]

    for index, sid in enumerate(sl.runs, start=1):
        pid = f"p{index}"
        process = {"id": pid, "kind": "process", "label": str(sid)}
        run = (run_lookup(sid) or {}) if run_lookup is not None else {}
        process["script"] = _script_of_run(run, root)
        nodes.append(process)
        for path in sl.run_inputs.get(sid, []):
            edges.append({"source": file_node(path), "target": pid, "kind": "input"})
        for path in sl.run_outputs.get(sid, []):
            edges.append({"source": pid, "target": file_node(path), "kind": "output"})

    for target in sl.targets:
        edges.append({"source": file_node(target), "target": "c", "kind": "supports"})
    # Last, so the graph equals the contract 1.5.0 resolution of its shared
    # form (the shared nodes, then the claim's own); see ._shared.
    nodes.append({"id": "c", "kind": "claim", "label": claim_id})

    return {
        "nodes": nodes,
        "edges": _unique(edges),
        "summary": f"level-{sl.level} pruned graph: {len(sl.runs)} run(s), "
        f"{len(file_ids)} file(s)",
    }


# EOF
