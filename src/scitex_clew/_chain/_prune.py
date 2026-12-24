#!/usr/bin/env python3
"""Prune the provenance graph to what lies on a path to the target.

Clew records, per run, the files it LOADED (inputs) and SAVED (outputs), and
binds each input to the run that produced those exact bytes (see
:mod:`._routes`). The *run-level closure* of a target — every ancestor run
with all of its inputs and outputs — is what the back-trace views showed
until now. It over-approximates: a sibling output nobody downstream used, and
any input loaded by an off-path run, both appear.

``prune`` cuts that graph down to a :class:`PrunedGraph`. The idea is known
in the literature as provenance (or program) slicing (Weiser 1981; noWorkflow
for Python scripts); Clew calls the operation *prune* and its result a
*pruned graph*. It was named ``slice`` before scitex-clew 0.40.0; the old
names remain as deprecated aliases.

A pruned graph is a bipartite graph of **file nodes** and **run nodes** with
``file -> run`` (input) and ``run -> file`` (output) edges. Three levels,
each a subset of the previous one:

Level 0 — run-level closure (the historical view; :data:`LEVEL_RUN_CLOSURE`)
    Every run reachable backwards from the target's producer through
    hash-bound save->load handshakes, with ALL of each run's recorded inputs
    and outputs.

Level 1 — on-path (sound from recorded data alone; the default;
:data:`LEVEL_ON_PATH`, formerly ``LEVEL_PATH_PRUNED``)
    Walk backwards from the target FILE, not from its run. A run is kept only
    because one of its outputs is demanded (the target, or an input of a kept
    run); only demanded outputs are kept, so sibling outputs and every run
    that merely consumed them are dropped. Inside a kept run Clew cannot see
    which input produced which output without instrumentation, so ALL inputs
    of a kept run are kept — an input that was loaded but unused still
    appears if it was loaded by a run on the path. Level 1 is therefore exact
    at file granularity *between* runs and conservative *within* a run.
    One exception is measured, not guessed: config files a session loaded at
    start but the program never read (scitex-session's ``config_access``
    report; see :func:`~._prune_walk.unread_config_inputs` for the exact
    guarantee) are left out, listed in :attr:`PrunedGraph.unread_config`.
    ``keep_unread_config=True`` keeps them (the conservative graph).
    A demanded output is credited to its ORIGINATING producer: a run that
    read ``P`` and rewrote it with the same bytes is skipped in favour of the
    run that first produced those bytes (see :mod:`._readback`).

Level 2 — declared per-output dependencies (opt-in, trusts the writer;
:data:`LEVEL_DECLARED`)
    A writing tool may declare, per output, the files it was derived from
    (``record_output(path, derived_from=[...])``, i.e. the ``derived_from``
    column of an output row). For a kept output with a declaration, only the
    declared inputs (and, transitively, declared intermediate outputs of the
    same run) are kept. An output WITHOUT a declaration falls back to level 1
    for its run (reported in :attr:`PrunedGraph.fallback_runs`); a
    declared path that the run never recorded as an input is reported in
    :attr:`PrunedGraph.unrecorded_declarations`, never silently added.
    Level 2 is only as correct as the declarations: verification defaults to
    level 1.

Verification over a pruned graph checks only its files (a changed sibling
output no longer marks the target's lineage stale).

External inputs (files read from OUTSIDE the project root — shared datasets,
a sibling project's outputs, in-project symlinks to elsewhere; see
:mod:`scitex_clew._capture._external`) are ordinary input nodes at every
level, flagged in :attr:`PrunedGraph.external` and listed by
:meth:`PrunedGraph.required_external` (``required_not_bundled`` in
``to_dict``): a re-run needs them at their recorded paths with their recorded
hashes, and a pruned graph cannot carry them.

The software environment travels the same way: each kept run's recorded
``packages`` (``{distribution: version}``, refreshed at close by
scitex-session >= 0.3.6) and ``unresolved_imports`` (imported code no
distribution owns — an explicit gap) are collected in
:attr:`PrunedGraph.environment`; :meth:`PrunedGraph.requirements`
merges them into what a re-run must install, with each distribution's
recorded install provenance (scitex-session >= 0.5.0);
:meth:`PrunedGraph.environment_findings` lists the requirements that are
not reproducible from the record (see :mod:`._env_requirements`).

A kept notebook run has a recipe in ``reruns`` and the code it executes among
the files (see :mod:`scitex_clew._chain._notebook`); the notebook is no input.

Symlinks a kept run went THROUGH to reach a kept file (``alias -> data``, a
chain, a symlinked directory, a link to outside the project; #192) are in
:attr:`PrunedGraph.links` / ``to_dict()["links"]``: the link path, its
recorded target and what to recreate it as (see :mod:`scitex_clew._links`).
A materialized pruned graph must recreate them — the run opens the link path.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from ._env_requirements import environment_findings, merge_requirements
from ._prune_records import collect_links, collect_recipes, run_script
from ._prune_records import run_environment as _run_environment
from ._prune_walk import LEVEL_ON_PATH, RunIndex, walk_demanded
from ._routes import (
    DEFAULT_MAX_DEPTH,
    current_hash_or_none,
    order_roots_first,
    resolve_lineage,
    resolve_producer,
)

LEVEL_RUN_CLOSURE = 0
LEVEL_DECLARED = 2
LEVELS = (LEVEL_RUN_CLOSURE, LEVEL_ON_PATH, LEVEL_DECLARED)

#: Deprecated module attributes (renamed in 0.40.0): old -> new name here.
#: ``LEVEL_PATH_PRUNED`` read as "the pruned level of prune"; it is level 1.
_DEPRECATED = {"LEVEL_PATH_PRUNED": "LEVEL_ON_PATH"}


def __getattr__(name: str):
    """PEP 562: resolve a deprecated name to its replacement, with a warning."""
    if name in _DEPRECATED:
        from .._core._deprecation import warn_renamed

        new = _DEPRECATED[name]
        warn_renamed(f"{__name__}.{name}", f"{__name__}.{new}")
        return globals()[new]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "LEVELS",
    "LEVEL_DECLARED",
    "LEVEL_ON_PATH",
    "LEVEL_RUN_CLOSURE",
    "PrunedEdge",
    "PrunedGraph",
    "build_pruned_graph",
    "compare_levels",
    "resolve_prune_target",
]


def run_node(session_id: str) -> str:
    return f"run:{session_id}"


def file_node(path: str) -> str:
    return f"file:{path}"


@dataclass(frozen=True)
class PrunedEdge:
    """``file:<p> -> run:<sid>`` (``kind="input"``) or ``run -> file`` (output)."""

    source: str
    target: str
    kind: str


@dataclass
class PrunedGraph:
    """The provenance sub-graph that a set of target files rests on."""

    targets: list[str]
    level: int
    runs: list[str]
    run_inputs: dict[str, list[str]]
    run_outputs: dict[str, list[str]]
    file_hashes: dict[str, str | None]
    parents: dict[str, list[str]]
    unproduced_targets: list[str] = field(default_factory=list)
    dropped_inputs: dict[str, list[str]] = field(default_factory=dict)
    dropped_outputs: dict[str, list[str]] = field(default_factory=dict)
    fallback_runs: dict[str, str] = field(default_factory=dict)
    unrecorded_declarations: dict[str, list[str]] = field(default_factory=dict)
    #: Kept inputs read from OUTSIDE the project root:
    #: ``{path: {"via", "size", "mtime", "runs"}}``. A pruned graph can never bundle
    #: them — they are REQUIRED-BUT-NOT-BUNDLED (see :meth:`required_external`).
    external: dict[str, dict] = field(default_factory=dict)
    #: Per kept run: ``{"packages": {dist: version}, "unresolved_imports":
    #: {module: location}, "package_provenance": {dist: {...}} | None}`` from
    #: its recorded metadata (absent = not recorded).
    environment: dict[str, dict] = field(default_factory=dict)
    #: ``{link path: entry}`` — in-project symlinks a kept run went through to
    #: a kept file (see :mod:`scitex_clew._links`); recreate them.
    links: dict[str, dict] = field(default_factory=dict)
    #: ``{sid: [path, ...]}`` — config files a kept run loaded but never read
    #: (left out of the graph; empty with ``keep_unread_config=True``).
    unread_config: dict[str, list[str]] = field(default_factory=dict)
    #: ``{sid: recipe}`` — how to re-execute a kept NOTEBOOK run (run the
    #: notebook; see :mod:`scitex_clew._chain._notebook`). Other runs replay argv.
    reruns: dict[str, dict] = field(default_factory=dict)
    #: ``{sid: {"path", "hash", "project_root"}}`` — the script each kept run
    #: executed (the triplet's executable). A run attribute, not a file node:
    #: it adds nothing to :meth:`counts`.
    scripts: dict[str, dict] = field(default_factory=dict)

    def required_links(self) -> list[dict]:
        """Symlinks a materialized pruned graph must recreate, in path order:
        ``{"link", "target", "recreate", "resolved", "in_project", "kind",
        "files", "runs"}`` (links to outside the project included: their
        files are also in :meth:`required_external`)."""
        return [dict(self.links[p]) for p in sorted(self.links)]

    def requirements(self) -> dict:
        """What a re-run of the pruned graph must install, merged over its runs:
        ``packages``, ``conflicts``, ``unresolved_imports``,
        ``runs_without_environment``, ``provenance`` (install source +
        content fingerprint per distribution) and ``runs_without_provenance``
        (see :func:`scitex_clew._chain._env_requirements.merge_requirements`).
        """
        return merge_requirements(self.runs, self.environment)

    def environment_findings(self, **kwargs) -> list[dict]:
        """Requirements not reproducible from the record (a locally built,
        edited or differing distribution); see
        :func:`scitex_clew._chain._env_requirements.environment_findings`."""
        return environment_findings(self.requirements(), **kwargs)

    @property
    def files(self) -> list[str]:
        return sorted(self.file_hashes)

    @property
    def edges(self) -> list[PrunedEdge]:
        out: list[PrunedEdge] = []
        for sid in self.runs:
            for path in self.run_inputs.get(sid, []):
                out.append(PrunedEdge(file_node(path), run_node(sid), "input"))
            for path in self.run_outputs.get(sid, []):
                out.append(PrunedEdge(run_node(sid), file_node(path), "output"))
        return out

    @property
    def run_edges(self) -> list[tuple[str, str]]:
        """``(parent_sid, child_sid)`` pairs, the shape DAGVerification uses."""
        return [(p, c) for c in self.runs for p in self.parents.get(c, [])]

    def run_files(self, session_id: str) -> dict[str, set[str]]:
        """``{"input": {...}, "output": {...}}`` kept for one run."""
        return {
            "input": set(self.run_inputs.get(session_id, [])),
            "output": set(self.run_outputs.get(session_id, [])),
        }

    def counts(self) -> dict[str, int]:
        runs, files, edges = len(self.runs), len(self.file_hashes), len(self.edges)
        return {"runs": runs, "files": files, "nodes": runs + files, "edges": edges}

    def required_external(self) -> list[dict]:
        """Inputs a re-run needs that the pruned graph cannot carry, one dict each:
        ``{"path", "hash", "size", "via", "mtime", "runs"}`` (path order)."""
        return [
            {
                "path": p,
                "hash": self.file_hashes.get(p),
                "size": info.get("size"),
                "via": info.get("via"),
                "mtime": info.get("mtime"),
                "runs": list(info.get("runs", [])),
                "links": sorted(
                    link for link, e in self.links.items() if p in e.get("files", [])
                ),
            }
            for p, info in sorted(self.external.items())
        ]

    def to_dict(self) -> dict:
        return {
            "targets": list(self.targets),
            "level": self.level,
            "counts": self.counts(),
            "runs": list(self.runs),
            "files": [
                {
                    "path": p,
                    "hash": self.file_hashes[p],
                    "external": p in self.external,
                    **(
                        {"via": self.external[p].get("via")}
                        if p in self.external
                        else {}
                    ),
                }
                for p in self.files
            ],
            "required_not_bundled": self.required_external(),
            "links": self.required_links(),
            "reruns": {s: dict(r) for s, r in sorted(self.reruns.items())},
            "scripts": {
                s: dict(self.scripts[s]) for s in self.runs if s in self.scripts
            },
            "environment": self.requirements(),
            "environment_findings": self.environment_findings(),
            "edges": [
                {"source": e.source, "target": e.target, "kind": e.kind}
                for e in self.edges
            ],
            "unproduced_targets": list(self.unproduced_targets),
            "dropped_inputs": self.dropped_inputs,
            "dropped_outputs": self.dropped_outputs,
            "fallback_runs": self.fallback_runs,
            "unrecorded_declarations": self.unrecorded_declarations,
            "unread_config": self.unread_config,
        }


# ---------------------------------------------------------------------------
# Target resolution (file path or claim)
# ---------------------------------------------------------------------------

_LOCATION = re.compile(r"^(.+):L(\d+)$")


def resolve_prune_target(target: str | Path) -> tuple[str, str | None]:
    """``(resolved_path, content_hash)`` for a target file or claim.

    A claim id (or ``paper.tex:L42`` location) resolves to its source file and
    the hash the claim was registered against; anything else is a file path,
    hashed as it is on disk now.
    """
    text = str(target)
    if not Path(text).exists() or _LOCATION.match(text):
        claim = _lookup_claim(text)
        if claim is not None:
            if not claim.source_file:
                raise ValueError(f"claim {claim.claim_id} has no source_file to prune")
            return str(Path(claim.source_file).resolve()), claim.source_hash
    resolved = str(Path(text).resolve())
    return resolved, current_hash_or_none(resolved)


def _lookup_claim(text: str):
    from .._claim._model import _resolve_claim

    try:
        return _resolve_claim(text, None)
    except Exception:  # noqa: BLE001 - not a claim; treated as a file path
        return None


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------


def build_pruned_graph(
    targets: Iterable[str | Path],
    *,
    level: int = LEVEL_ON_PATH,
    db=None,
    max_depth: int = DEFAULT_MAX_DEPTH,
    keep_unread_config: bool = False,
    seeds: Iterable[tuple[str, str | None]] = (),
) -> PrunedGraph:
    """Prune the provenance graph of ``targets`` at ``level`` (see module doc).

    Parameters
    ----------
    targets : iterable of str or Path
        Target files, or claim ids / ``file.tex:L42`` locations (resolved to
        the claim's source file and registered hash). Several targets give
        ONE graph, in which shared runs and files appear once. A claim without
        a source file is followed to the claims it rests on.
    level : int
        0 (run-level closure), 1 (path-pruned, default) or 2 (declared
        per-output dependencies, falling back to 1 per run).
    db : VerificationDB, optional
        Defaults to the global DB.
    max_depth : int
        Maximum save->load hops walked back.
    keep_unread_config : bool
        Keep config files a run's session reported as never read (the
        conservative graph). Default False: they are left out at levels 1
        and 2 and listed in ``unread_config``. Level 0 keeps every input.
    seeds : iterable of (path, hash)
        Further targets given as a file and the hash it had, for a file that has
        changed or is gone since; its run is found by the hash.
    """
    if level not in LEVELS:
        raise ValueError(f"prune level must be one of {LEVELS}, got {level!r}")
    if db is None:
        from .._db import get_db

        db = get_db()
    from ._prune_targets import expand_prune_targets

    index = RunIndex(db, keep_unread_config=keep_unread_config)
    resolved_targets: list[str] = []
    producers: list[tuple[str, str]] = []
    unproduced: list[str] = []
    for path, content_hash in [*expand_prune_targets(targets), *seeds]:
        resolved_targets.append(path)
        producer = resolve_producer(db, path, content_hash)
        if producer is None:
            unproduced.append(path)
        else:
            producers.append((producer, path))

    if level == LEVEL_RUN_CLOSURE:
        kept_in: dict[str, set[str]] = defaultdict(set)
        kept_out: dict[str, set[str]] = defaultdict(set)
        parents: dict[str, list[str]] = defaultdict(list)
        fallback: dict[str, str] = {}
        unrecorded: dict[str, set[str]] = {}
        lineage = resolve_lineage([sid for sid, _ in producers], db=db, max_depth=max_depth)
        for sid in lineage.all_ids:
            kept_in[sid] = set(index.inputs(sid))
            kept_out[sid] = set(index.outputs(sid))
            parents[sid] = list(lineage.adjacency.get(sid, []))
    else:
        # Demanded outputs only; each credited to its ORIGINATING producer, so
        # a same-bytes read-back rewrite adds no producer (see ._readback).
        kept_in, kept_out, parents, fallback, unrecorded = walk_demanded(
            index, producers, level, max_depth
        )

    run_ids = set(kept_out) | set(kept_in)
    order = order_roots_first({s: parents.get(s, []) for s in run_ids}, run_ids)

    file_hashes: dict[str, str | None] = {
        p: current_hash_or_none(p) for p in unproduced
    }
    dropped_in: dict[str, list[str]] = {}
    dropped_out: dict[str, list[str]] = {}
    external: dict[str, dict] = {}
    unread_config: dict[str, list[str]] = {}
    for sid in order:
        ins, outs = index.inputs(sid), index.outputs(sid)
        ext = index.external(sid)
        for p in sorted(kept_in[sid]):
            file_hashes.setdefault(p, ins.get(p))
            if p in ext:
                entry = external.setdefault(p, {**ext[p], "runs": []})
                entry["runs"].append(sid)
        for p in kept_out[sid]:
            file_hashes[p] = outs[p].get("hash") if p in outs else file_hashes.get(p)
        if level != LEVEL_RUN_CLOSURE:
            d_in = sorted(set(ins) - kept_in[sid])
            d_out = sorted(set(outs) - kept_out[sid])
            if d_in:
                dropped_in[sid] = d_in
            if not keep_unread_config:
                unread = sorted(index.unread_config(sid) - kept_in[sid])
                if unread:
                    unread_config[sid] = unread
            if d_out:
                dropped_out[sid] = d_out

    reruns = collect_recipes(db, order, index.inputs, file_hashes)
    return PrunedGraph(
        targets=resolved_targets,
        level=level,
        runs=order,
        run_inputs={s: sorted(kept_in[s]) for s in order},
        run_outputs={s: sorted(kept_out[s]) for s in order},
        file_hashes=file_hashes,
        parents={s: list(parents.get(s, [])) for s in order},
        unproduced_targets=unproduced,
        dropped_inputs=dropped_in,
        dropped_outputs=dropped_out,
        fallback_runs=fallback,
        unrecorded_declarations={s: sorted(v) for s, v in unrecorded.items() if v},
        unread_config=unread_config,
        external=external,
        environment={s: env for s in order if (env := _run_environment(db, s))},
        links=collect_links(db, order, kept_in, kept_out),
        reruns=reruns,
        scripts={s: script for s in order if (script := run_script(db, s))},
    )


def compare_levels(
    targets: Iterable[str | Path], *, db=None, keep_unread_config: bool = False
) -> dict[int, dict[str, int]]:
    """Node/edge counts of the pruned graph at every level (for E2-style reporting)."""
    targets = list(targets)
    return {
        lvl: build_pruned_graph(
            targets, level=lvl, db=db, keep_unread_config=keep_unread_config
        ).counts()
        for lvl in LEVELS
    }


# EOF
