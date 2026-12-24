#!/usr/bin/env python3
"""The level-1/2 backward walk of a pruned provenance graph (see :mod:`._prune`).

Split out of :mod:`._prune` (512-line limit). :func:`walk_demanded` walks back
from the target FILES: a run is kept only because one of its outputs is
demanded, and each demanded output is credited to its originating producer
(:mod:`._readback`), so a run that merely read a file back and rewrote it with
the same bytes never pulls in a second producer of those bytes.
"""

from __future__ import annotations

import os
from collections import defaultdict, deque

from ._readback import originating_producer
from ._routes import _session_bindings

LEVEL_ON_PATH = 1  # re-exported by ._prune (single definition)

__all__ = ["RunIndex", "unread_config_inputs", "walk_demanded"]


def unread_config_inputs(run: dict, inputs) -> set[str]:
    """Inputs of ``run`` that its session reported as config it never read.

    The report is ``metadata["config_access"]`` (scitex-session >= 0.8.0):
    ``unread_files`` lists the config files the session's loader read at
    start and nothing else in the run touched -- not the program through
    ``CONFIG`` (by name, or the whole mapping at once) and not a second load
    of the same file. The session cannot see a program that opens the file
    itself (``open``, ``yaml.safe_load``); the run's capture can, and lists it
    in ``metadata["capture"]["config_read_directly"]``. Such a file is kept,
    and a run WITHOUT that list (recorded before it existed, or without the
    audit hook) keeps every input: that nobody opened the file is not known.

    Only files that are recorded inputs of the run are returned; a report
    without ``unread_files`` (older sessions, or none at all) returns the
    empty set, so such runs keep every input too.
    """
    from ._prune_records import run_metadata_of

    metadata = run_metadata_of(run)
    report, capture = metadata.get("config_access"), metadata.get("capture")
    if not isinstance(report, dict):
        return set()
    listed = report.get("unread_files")
    if not isinstance(listed, list):
        return set()
    direct = capture.get("config_read_directly") if isinstance(capture, dict) else None
    if not isinstance(direct, list):
        return set()
    unread = {str(p) for p in listed} - {str(p) for p in direct}
    return {p for p in inputs if p in unread or os.path.realpath(p) in unread}


class RunIndex:
    """Lazily loaded file records + input bindings per run.

    ``keep_unread_config=False`` makes :meth:`inputs_on_path` leave out the
    run's unread config files (see :func:`unread_config_inputs`).
    """

    def __init__(self, db, *, keep_unread_config: bool = True):
        self.db = db
        self.keep_unread_config = keep_unread_config
        self._unread_config: dict[str, set[str]] = {}
        self._records: dict[str, list[dict]] = {}
        self._bindings: dict[str, dict[str, str]] = {}
        # Built once per run: the walk asks for a run's inputs once per
        # DEMANDED output, so rebuilding them made a run with many demanded
        # outputs cost outputs x inputs.
        self._inputs: dict[str, dict[str, str | None]] = {}
        self._outputs: dict[str, dict[str, dict]] = {}

    def records(self, sid: str, role: str) -> list[dict]:
        if sid not in self._records:
            self._records[sid] = self.db.get_file_records(sid)
        return [r for r in self._records[sid] if r.get("role") == role]

    def inputs(self, sid: str) -> dict[str, str | None]:
        """``{path: hash}`` of the run's inputs (shared; do not mutate)."""
        if sid not in self._inputs:
            self._inputs[sid] = {
                r["file_path"]: r.get("hash") for r in self.records(sid, "input")
            }
        return self._inputs[sid]

    def outputs(self, sid: str) -> dict[str, dict]:
        """``{path: record}`` of the run's outputs (shared; do not mutate)."""
        if sid not in self._outputs:
            self._outputs[sid] = {
                r["file_path"]: r for r in self.records(sid, "output")
            }
        return self._outputs[sid]

    def unread_config(self, sid: str) -> set[str]:
        """Recorded inputs of ``sid`` its session reported as unread config."""
        if sid not in self._unread_config:
            self._unread_config[sid] = unread_config_inputs(
                (self.db.get_run(sid) or {}), self.inputs(sid)
            )
        return self._unread_config[sid]

    def inputs_on_path(self, sid: str) -> list[str]:
        """The inputs a demanded output of ``sid`` rests on at level 1."""
        inputs = self.inputs(sid)
        if self.keep_unread_config:
            return list(inputs)
        unread = self.unread_config(sid)
        return [p for p in inputs if p not in unread]

    def external(self, sid: str) -> dict[str, dict]:
        """``{path: external payload}`` of the run's outside-the-project inputs."""
        return {
            r["file_path"]: r["external"]
            for r in self.records(sid, "input")
            if r.get("external")
        }

    def parent_of(self, sid: str, input_path: str) -> str | None:
        if sid not in self._bindings:
            bindings, _unbound = _session_bindings(self.db, sid)
            self._bindings[sid] = {b.file_path: b.parent for b in bindings}
        return self._bindings[sid].get(input_path)


def walk_demanded(index, seeds, level, max_depth):
    """Walk back from ``seeds`` (``(producer, path)``) keeping demanded files.

    Returns ``(kept_in, kept_out, parents, fallback, unrecorded)``: per run,
    the kept inputs / outputs, the kept parent runs, the level-2 fallback
    reasons and the declared-but-unrecorded inputs.
    """
    kept_in: dict[str, set[str]] = defaultdict(set)
    kept_out: dict[str, set[str]] = defaultdict(set)
    parents: dict[str, list[str]] = defaultdict(list)
    fallback: dict[str, str] = {}
    unrecorded: dict[str, set[str]] = defaultdict(set)

    queue: deque = deque(
        (originating_producer(index, sid, path), path, 0) for sid, path in seeds
    )
    seen: set[tuple[str, str]] = set()
    while queue:
        sid, out_path, depth = queue.popleft()
        if (sid, out_path) in seen:
            continue
        seen.add((sid, out_path))
        kept_out[sid].add(out_path)
        needed = _inputs_needed(
            index, sid, out_path, level, kept_out, fallback, unrecorded
        )
        for inp in needed:
            if inp in kept_in[sid]:
                continue
            kept_in[sid].add(inp)
            parent = index.parent_of(sid, inp)
            if parent is None:
                continue
            parent = originating_producer(index, parent, inp)
            if parent == sid:
                continue
            if parent not in parents[sid]:
                parents[sid].append(parent)
            if depth < max_depth:
                queue.append((parent, inp, depth + 1))
    return kept_in, kept_out, parents, fallback, unrecorded


def _inputs_needed(index, sid, out_path, level, kept_out, fallback, unrecorded):
    """Inputs of ``sid`` that the demanded output ``out_path`` rests on."""
    inputs = index.inputs(sid)
    if level == LEVEL_ON_PATH:
        return index.inputs_on_path(sid)
    outputs = index.outputs(sid)
    needed: list[str] = []
    stack, visited = [out_path], set()
    while stack:
        current = stack.pop()
        if current in visited:
            continue
        visited.add(current)
        declared = (outputs.get(current) or {}).get("derived_from")
        if declared is None:
            fallback.setdefault(
                sid, f"output {current} has no derived_from declaration"
            )
            return index.inputs_on_path(sid)
        for dep in declared:
            if dep in inputs:
                needed.append(dep)
            elif dep in outputs:
                kept_out[sid].add(dep)  # declared intermediate of the same run
                stack.append(dep)
            else:
                unrecorded[sid].add(dep)
    return needed


# EOF
