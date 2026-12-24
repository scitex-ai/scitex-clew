#!/usr/bin/env python3
"""A claim whose value now comes from another script than before.

Registering a claim again replaces its source. When the new source holds the
same value, every check passes, although the value is now the result of another
script: an edited copy, or a script picked by mistake. Clew cannot know which
script is the right one, so it reports the change and the author decides.

* Only another script (another path) is reported. The same script with other
  content is ordinary work, and its hash is part of the claim's lineage anyway.
* The notice stays through later registrations, because a build registers every
  claim again. It ends when the author confirms the new source
  (:func:`confirm_source`) or when the claim returns to the earlier script.
* It changes no outcome: the evidence of the claim holds.
* The first registration has nothing to be compared with.

Stored under a reserved key of the claim's ``metadata`` column, for the reason
given in :mod:`scitex_clew._claim._supports` (no schema change).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from ._supports import SOURCE_CHANGE_KEY

__all__ = ["SOURCE_CHANGE_KEY", "confirm_source", "describe", "source_change"]


def _producer(db, session, source_file, source_hash) -> dict | None:
    """The run and script behind a source, or None when none is recorded."""
    run = db.get_run(session) if session else None
    if not run or not run.get("script_path"):
        return None
    return {
        "script_path": run["script_path"],
        "script_hash": run.get("script_hash"),
        "source_session": session,
        "source_file": source_file,
        "source_hash": source_hash,
    }


def _shown(path: str) -> str:
    from .._db._paths import _find_project_root

    try:
        return str(Path(path).relative_to(_find_project_root()))
    except (ValueError, TypeError):
        return path


def source_change(db, previous, session, source_file, source_hash):
    """The notice to store with a claim that is registered again, or None.

    ``previous`` is the stored :class:`~._model.Claim`, or None for a new claim.
    """
    if previous is None:
        return None
    now = _producer(db, session, source_file, source_hash)
    open_notice = previous.source_change
    if now is None:
        return open_notice
    # With an open notice the comparison is with the last source the author
    # accepted, not with the one in between.
    before = (
        open_notice["before"]
        if open_notice
        else _producer(
            db, previous.source_session, previous.source_file, previous.source_hash
        )
    )
    if before is None or before["script_path"] == now["script_path"]:
        return None
    since = open_notice["since"] if open_notice else datetime.now().isoformat()
    return {"before": before, "now": now, "since": since}


def describe(notice: dict) -> str:
    """One line for a reader: which script it was, and which it is."""

    def name(side: dict) -> str:
        return (
            f"{_shown(side['script_path'])} ({(side['script_hash'] or 'no hash')[:8]})"
        )

    return (
        f"until {notice['since'][:10]} the value of this claim came from "
        f"{name(notice['before'])}; since then it comes from {name(notice['now'])}. "
        f"Confirm the new source if this is intended"
    )


def confirm_source(claim_id_or_location: str) -> bool:
    """The author accepts the claim's present source; the notice ends.

    Returns ``False`` when the claim is unknown or has no open notice.
    """
    from .._db._paths import with_project_root

    return with_project_root(_confirm)(claim_id_or_location)


def _confirm(claim_id_or_location: str) -> bool:
    import json

    from scitex_dev.store import ANY_REVISION

    from .._db import get_db
    from ._model import _decode_json, _resolve_claim
    from ._mutate import _auto_export
    from ._store import _open_store

    claim = _resolve_claim(claim_id_or_location, get_db())
    if claim is None or not claim.source_change:
        return False
    store = _open_store()
    try:
        key = {"claim_id": claim.claim_id}
        raw = _decode_json(store.get(key).values.get("metadata"))
        raw.pop(SOURCE_CHANGE_KEY)
        store.put(
            {**key, "metadata": json.dumps(raw) if raw else None},
            expected_revision=ANY_REVISION,
        )
    finally:
        store.close()
    _auto_export("confirm_source")
    return True
