#!/usr/bin/env python3
"""Runs of a lineage that read files which were noticed but not recorded.

A run's ``metadata["capture"]["compiled_code"]``
(:mod:`scitex_clew._capture._native`) names files that were too large to hash
(``too_large``) and says when the watch lost events (a ``state`` that starts
with ``incomplete``). Such a file has no input row, so a change to it cannot
make the lineage stale. :func:`unrecorded_read_findings` names those runs;
``clew verify`` reports them as ``READ_UNRECORDED``.

Not a finding:

* a file the run recorded itself, ``clew.record_input(path)``: it is not in
  ``too_large``;
* a run declared a hand-made step (``clew declare-exception``): its reason is
  reported as ``EXCEPTION`` instead;
* a run without the watch (another system, switched off, or recorded before it
  existed) or with a watch on a part of the project (``partial``): no missing
  file is known, so nothing is claimed.
"""

from __future__ import annotations

from ._prune_records import run_metadata_of

__all__ = ["unrecorded_read_findings"]


def unrecorded_read_findings(runs, db) -> list[dict]:
    """One dict per file or lost watch: ``{"session_id", "script_path",
    "path", "message"}``; ``path`` is None when events were lost.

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
        native = capture.get("compiled_code") if isinstance(capture, dict) else None
        if not isinstance(native, dict):
            continue
        sid = run.session_id
        found = [
            (
                path,
                f"run {sid} read {path}, which is too large to be hashed "
                "automatically, so a change to it would not be noticed. Call "
                "clew.record_input(path) for it in the run, and run again",
            )
            for path in native.get("too_large") or []
        ]
        state = str(native.get("state") or "")
        if state.startswith("incomplete"):
            found.append(
                (
                    None,
                    f"run {sid}: the record of files read by compiled code is "
                    f"{state}, so a change to a missing file would not be "
                    "noticed. Run again",
                )
            )
        findings.extend(
            {
                "session_id": sid,
                "script_path": run.script_path,
                "path": path,
                "message": message,
            }
            for path, message in found
        )
    return findings


# EOF
