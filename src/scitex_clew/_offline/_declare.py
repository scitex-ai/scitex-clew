#!/usr/bin/env python3
"""Declare a recorded run an ``exception``: a step that is not re-run, with a reason.

For a run that IS in the store — recorded on another machine into the same
store, or merged in with ``clew records import --rebase`` — but that cannot be
re-run or fully re-checked where the claims are verified (a heavy GPU job, a
licensed tool, a cluster-only dataset). The run keeps its recorded files and
hashes; declaring it:

* sets ``provenance = "exception"`` and ``exception_reason`` = the reason;
* lets its declared files that are not on this host stand as declared (the
  ones present are still hash-checked; a changed one still fails);
* makes ``clew rerun`` hash-check it instead of executing it;
* makes every claim downstream read ``exception`` (not ``verified``), with
  the reason, in ``clew verify``.

A run marked ``exception`` by hand WITHOUT this declaration (``add_run(...,
provenance="exception")``) keeps the stricter rule: a missing file fails it.
"""

from __future__ import annotations

import socket
from datetime import datetime
from typing import Any

#: ``runs.metadata`` key of a run declared with :func:`declare_exception`.
DECLARED_KEY = "declared_exception"


def declare_exception(
    session_id: str, reason: str, *, dry_run: bool = False
) -> dict[str, Any]:
    """Mark a recorded run as a hand-declared step that is not re-run.

    Parameters
    ----------
    session_id : str
        The run to declare.
    reason : str
        Why it is not re-run where claims are verified, e.g. "GPU computation
        is heavy; rerunning it under Clew is impractical". Required.
    dry_run : bool
        Report what would change; write nothing.

    Returns
    -------
    dict
        ``session_id``, ``script_path``, ``reason``, ``previous_provenance``,
        ``dry_run``.

    Raises
    ------
    ValueError
        Empty reason.
    LookupError
        No run with that id in this project's store.
    """
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("a reason is required: say why this step is not re-run")
    from scitex_dev.store import ANY_REVISION

    from .._db import get_db

    db = get_db()
    run = db.get_run(session_id)
    if run is None:
        raise LookupError(f"no run {session_id!r} in this project's store")
    result = {
        "session_id": session_id,
        "script_path": run.get("script_path"),
        "reason": reason,
        "previous_provenance": run.get("provenance") or "tracked",
        "dry_run": dry_run,
    }
    if dry_run:
        return result
    db._runs.put(
        {
            "session_id": session_id,
            "provenance": "exception",
            "exception_reason": reason,
        },
        expected_revision=ANY_REVISION,
    )
    db.merge_run_metadata(
        session_id,
        {
            DECLARED_KEY: {
                "reason": reason,
                "declared_at": datetime.now().isoformat(),
                "declared_on": socket.gethostname(),
            }
        },
    )
    return result


__all__ = ["DECLARED_KEY", "declare_exception"]

# EOF
