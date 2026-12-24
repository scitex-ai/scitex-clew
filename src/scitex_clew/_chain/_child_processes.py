#!/usr/bin/env python3
"""Runs of a lineage that started programs whose reads were not recorded.

A run's ``metadata["capture"]["child_processes"]`` lists the programs it
started (:mod:`scitex_clew._capture._children`). A file only such a program
read has no input row, so a change to it cannot make the lineage stale: the
claim would verify although its evidence changed. :func:`child_process_findings`
names those runs and programs; ``clew verify`` reports them as
``CHILD_PROCESS_UNRECORDED``.

Not a finding:

* an entry marked ``ignored`` when it was recorded;
* an entry whose inputs the author declared,
  ``clew.record_input(path, read_by=program)`` (``declared_inputs``);
* a run declared a hand-made step (``clew declare-exception``): its reason is
  reported as ``EXCEPTION`` instead;
* a run without the field (recorded before it existed, or without the audit
  hook): nothing is known, so nothing is claimed.
"""

from __future__ import annotations

from ._prune_records import run_metadata_of

__all__ = ["child_process_findings"]


def _message(sid: str, entry: dict) -> str:
    program = entry.get("program")
    times = entry.get("count") or 1
    argv = " ".join(entry.get("argv") or [])
    example = f" (e.g. `{argv}`)" if argv else ""
    return (
        f"run {sid} started {program!r} {times} time(s){example}; the files it "
        "read were not recorded, so a change to them would not be noticed. Read "
        "the file in the run itself through stx.io.load, or call "
        f"clew.record_input(path, read_by={program!r}) for each file it reads, "
        "and run again"
    )


def child_process_findings(runs, db) -> list[dict]:
    """One dict per run and program: ``{"session_id", "script_path",
    "program", "argv", "count", "message"}``.

    ``runs`` are the lineage's run verifications; ``db`` answers ``get_run``.
    """
    findings: list[dict] = []
    for run in runs:
        # The run as recorded, not as judged here: an input that is withheld on
        # this machine makes the run read "exception" too, but declares nothing
        # about its other files.
        record = db.get_run(run.session_id) or {}
        if record.get("provenance") == "exception":
            continue
        capture = run_metadata_of(record).get("capture")
        entries = capture.get("child_processes") if isinstance(capture, dict) else None
        for entry in entries or []:
            if entry.get("ignored") or entry.get("declared_inputs"):
                continue
            findings.append(
                {
                    "session_id": run.session_id,
                    "script_path": run.script_path,
                    "program": entry.get("program"),
                    "argv": list(entry.get("argv") or []),
                    "count": entry.get("count") or 1,
                    "message": _message(run.session_id, entry),
                }
            )
    return findings


# EOF
