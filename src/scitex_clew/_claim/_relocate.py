#!/usr/bin/env python3
"""Apply a session's run-dir move to the CLAIMS that point into it (#191).

scitex-session >= 0.3.6 moves ``<script>_out/RUNNING/<ID>`` to
``FINISHED_*/<ID>`` before the close hooks and reports the move as
``relocations``. The session's ``file_hashes`` rows are re-keyed by
:meth:`VerificationDB.relocate_session_paths`; a claim registered DURING the
session against a file in the run dir (``clew.add_claim(...,
source_file=<RUNNING path>)``) must move with them, or ``verify`` reports it
``SOURCE_MISSING`` and its pruned graph has no producing run.

Every claim of the project whose ``source_file`` — or manuscript
``file_path`` — is the moved directory or lies below it is rewritten to the
same relative path under the new directory, in ONE store transaction. A
claim's ``source_keys`` are locators INTO the file (JSON pointers, row/column)
and its ``source_hash`` is content, so neither changes. A claim registered
before the run recorded its source (``source_session`` still empty) is bound
to this session when the session recorded the very bytes the claim hashed.
"""

from __future__ import annotations

import os
from pathlib import Path

from scitex_dev.store import ANY_REVISION

from .._db._paths import with_project_root
from .._db._relocate import relocated
from ._store import _open_store

__all__ = ["relocate_claim_paths", "relocate_claims"]

#: Path-valued claim fields a run-dir move rewrites.
_PATH_FIELDS = ("source_file", "file_path")


def relocate_claim_paths(
    old_prefix: str,
    new_prefix: str,
    *,
    session_id: str | None = None,
    outputs: dict[str, str] | None = None,
    store=None,
    dry_run: bool = False,
) -> list[str]:
    """Rewrite claim paths under ``old_prefix`` to ``new_prefix``.

    ``outputs`` (``{final path: hash}`` of the closing session, already
    relocated) lets a claim with no ``source_session`` be bound to
    ``session_id`` when its ``source_hash`` matches the recorded output.
    ``store`` is a claims store to use (and leave open) instead of opening
    one; ``dry_run`` writes nothing. Returns the ids of the claims changed
    (or that would change).
    """
    outputs = outputs or {}
    changed: list[str] = []
    owned = store is None
    if owned:
        store = _open_store()
    try:
        with store.batch():
            for row in store.rows():
                values = row.values
                payload = {}
                for name in _PATH_FIELDS:
                    moved = relocated(values.get(name), old_prefix, new_prefix)
                    if moved is not None:
                        payload[name] = moved
                if not payload:
                    continue
                if dry_run:
                    changed.append(values["claim_id"])
                    continue
                source = payload.get("source_file", values.get("source_file"))
                if (
                    session_id
                    and not values.get("source_session")
                    and values.get("source_hash")
                    and outputs.get(source) == values.get("source_hash")
                ):
                    payload["source_session"] = session_id
                store.put(
                    {"claim_id": values["claim_id"], **payload},
                    expected_revision=ANY_REVISION,
                )
                changed.append(values["claim_id"])
    finally:
        if owned:
            store.close()
    return changed


@with_project_root
def relocate_claims(old_prefix: str | Path, new_prefix: str | Path) -> list[str]:
    """Point this project's claims at a checkout that MOVED. Status is kept.

    Every claim of the project whose manuscript ``file_path`` or
    ``source_file`` lies under ``old_prefix`` is rewritten to the same
    relative path under ``new_prefix``. Nothing else changes: ``status``,
    ``verified_at``, hashes and locators stay as they were, because a move
    changes where the bytes are, not what they are. Re-registering with
    :func:`add_claim` instead would reset every claim to ``registered``.

    ``old_prefix`` is taken literally (made absolute, not resolved: after a
    move it usually no longer exists). Accepts ``project_root=`` like every
    claim call. Returns the ids of the claims changed; a second call with
    the same arguments changes nothing.
    """
    old = os.path.abspath(os.fspath(old_prefix))
    new = str(Path(new_prefix).resolve())
    changed = relocate_claim_paths(old, new)
    if changed:
        from ._mutate import _auto_export

        _auto_export("relocate_claims")
    return changed


# EOF
