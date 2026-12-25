#!/usr/bin/env python3
"""Runs of an older version of a script that was changed and run again.

A repaired script may save elsewhere. Its old run then stays the last producer
of the old path, and a check of the whole project would refuse or miss that
path for ever. Such a run is *superseded* when a later run

* of the same script, with the same arguments, from the same directory,
* ended well, and
* used another version of the script (another ``script_hash``).

Where the order of the two runs is not certain, nothing is superseded.

Runs of one unchanged script never supersede each other: they may be the tasks
of an array job, told apart only by their environment. Runs without recorded
arguments, notebooks, ``python -c`` and hand-declared steps are left alone.
"""

from __future__ import annotations

import json
import os

from .._db._order import choose_newest, say_uncertain


def _invocation(run: dict) -> tuple | None:
    """What identifies a repeat of ``run``, or None when it cannot be told."""
    script = run.get("script_path")
    raw = run.get("metadata")
    meta = json.loads(raw) if isinstance(raw, str) and raw else (raw or {})
    argv = meta.get("argv")
    if (
        not script
        or script.endswith(".ipynb")
        or not run.get("script_hash")
        or not isinstance(argv, list)
        or (meta.get("entry") or {}).get("kind") == "command"
        or run.get("provenance") == "exception"
    ):
        return None
    return script, tuple(str(a) for a in argv[1:]), meta.get("cwd")


def superseded_runs(runs: list[dict], db=None) -> dict[str, str]:
    """``{older session: the later session that replaced it}``.

    ``runs`` are run records, newest first (``list_runs``). ``db`` collects
    what is to be said where their order is not certain.
    """
    newest: dict[tuple, dict] = {}
    out: dict[str, str] = {}
    for run in runs:
        key = _invocation(run)
        if key is None:
            continue
        later = newest.get(key)
        if later is None:
            if run.get("status") == "success":
                newest[key] = run
        elif later["script_hash"] != run["script_hash"]:
            choice = choose_newest(
                [
                    {"session_id": r["session_id"], "recorded_at": r.get("started_at")}
                    for r in (later, run)
                ]
            )
            if choice.certain:
                out[run["session_id"]] = later["session_id"]
            else:  # its outputs stay in the check
                say_uncertain(db, run["script_path"], choice)
    return out


def project_outputs(db, *, rerun: bool = False) -> tuple[list[str], dict[str, str]]:
    """``(output files a whole-project check starts from, superseded runs)``.

    A re-run leaves the outputs of superseded runs out: their script is no
    longer there. A hash check leaves out only those that are gone; an old file
    that is still there is still checked. Only runs that lost an output this
    way are named.
    """
    runs = db.list_runs(limit=10_000)
    older = superseded_runs(runs, db)
    written = {
        r["session_id"]: list(db.get_file_hashes(r["session_id"], role="output"))
        for r in runs
    }
    current = {f for sid, files in written.items() if sid not in older for f in files}
    outputs: dict[str, None] = {}
    left_out: dict[str, str] = {}
    for sid, files in written.items():
        for path in files:
            if (
                sid not in older
                or path in current
                or (not rerun and os.path.exists(path))
            ):
                outputs[path] = None
            else:
                left_out[sid] = older[sid]
    return list(outputs), left_out


# EOF
