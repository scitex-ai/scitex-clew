#!/usr/bin/env python3
"""Re-key recorded paths after a directory moved.

A session manager may move its run directory at close (scitex-session >= 0.3.6
moves ``RUNNING/<ID>`` to ``FINISHED_*/<ID>`` and reports the move as
``relocations`` in the close-hook metadata). Recorded rows must then point at
the final paths, or ``verify`` reports every output of the run MISSING.

The same rewrite, applied to every record of a project, keeps lineage valid
when the whole project directory is moved, copied or mounted elsewhere (see
:mod:`._rebase_store`).
"""

from __future__ import annotations

import json
import os

from scitex_dev.store import ANY_REVISION

__all__ = [
    "RelocationMixin",
    "relocated",
    "relocated_hash_row",
    "relocated_json",
    "relocated_run_row",
    "relocated_tree",
]

#: Every non-scope field of a ``file_hashes`` row (see ``_schema.py``).
_FILE_HASH_FIELDS = (
    "session_id",
    "file_path",
    "role",
    "hash",
    "size_bytes",
    "frozen",
    "host",
    "recorded_at",
    "node_class",
    "derived_from",
    "external",
)


def relocated(path: str | None, old: str, new: str) -> str | None:
    """``path`` moved from under ``old`` to under ``new`` (None if not under)."""
    if not path:
        return None
    old, new = old.rstrip(os.sep), new.rstrip(os.sep)
    if path == old:
        return new
    if path.startswith(old + os.sep):
        return new + path[len(old) :]
    return None


def relocated_tree(obj, old: str, new: str):
    """``obj`` (a decoded JSON value) with every path string under ``old`` moved."""
    if isinstance(obj, str):
        return relocated(obj, old, new) or obj
    if isinstance(obj, list):
        return [relocated_tree(item, old, new) for item in obj]
    if isinstance(obj, dict):
        return {key: relocated_tree(value, old, new) for key, value in obj.items()}
    return obj


def relocated_json(text: str | None, old: str, new: str) -> str | None:
    """JSON ``text`` with its path leaves under ``old`` moved (as-is if none).

    Text that is not JSON is returned unchanged: it is not ours to rewrite.
    """
    if not text:
        return text
    try:
        decoded = json.loads(text)
    except (TypeError, ValueError):
        return text
    moved = relocated_tree(decoded, old, new)
    return text if moved == decoded else json.dumps(moved)


def relocated_hash_row(values, old: str, new: str) -> dict | None:
    """The full ``file_hashes`` payload of ``values`` moved, or None if unchanged.

    ``file_path`` (an identity field), the declared ``derived_from`` paths and
    the in-project ``via`` of an external input move; a path outside ``old``
    is kept exactly as recorded. Hashes are content and never change.
    """
    payload = {f: values.get(f) for f in _FILE_HASH_FIELDS}
    path = values.get("file_path")
    payload["file_path"] = relocated(path, old, new) or path
    for name in ("derived_from", "external"):
        payload[name] = relocated_json(values.get(name), old, new)
    moved = ("file_path", "derived_from", "external")
    if all(payload[f] == values.get(f) for f in moved):
        return None
    return payload


def relocated_run_row(values, old: str, new: str) -> dict | None:
    """The changed fields of a ``runs`` row moved, or None if unchanged."""
    payload = {"session_id": values.get("session_id")}
    script = relocated(values.get("script_path"), old, new)
    if script is not None:
        payload["script_path"] = script
    metadata = relocated_json(values.get("metadata"), old, new)
    if metadata != values.get("metadata"):
        payload["metadata"] = metadata
    return payload if len(payload) > 1 else None


class RelocationMixin:
    """Requires ``self._runs``, ``self._file_hashes`` and ``self._rows_for_session``."""

    def _put_relocated_hash_rows(self, rows, old: str, new: str) -> int:
        """Re-key each of ``rows`` that lies under ``old``; return how many moved.

        A moved ``file_path`` is an identity change: the row is written under
        its new key with every other field kept, and the old row is hidden (a
        Store never deletes).
        """
        changed = 0
        for row in rows:
            values = row.values
            payload = relocated_hash_row(values, old, new)
            if payload is None:
                continue
            self._file_hashes.put(payload, expected_revision=ANY_REVISION)
            if payload["file_path"] != values.get("file_path"):
                self._file_hashes.hide(
                    (
                        values.get("session_id"),
                        values.get("file_path"),
                        values.get("role"),
                    ),
                    expected_revision=ANY_REVISION,
                )
            changed += 1
        return changed

    def relocate_session_paths(
        self,
        session_id: str,
        old_prefix: str,
        new_prefix: str,
    ) -> int:
        """Move a session's recorded paths from ``old_prefix`` to ``new_prefix``.

        Rows whose ``file_path`` is ``old_prefix`` or lies below it are
        re-keyed to the same relative path under ``new_prefix`` (every other
        field kept; the old row is hidden — a Store never deletes). Declared
        ``derived_from`` entries of the session are rewritten the same way.
        Returns the number of rows changed.
        """
        with self._file_hashes.batch():
            return self._put_relocated_hash_rows(
                self._rows_for_session(session_id, None), old_prefix, new_prefix
            )

    def relocate_project_paths(
        self, old_prefix: str, new_prefix: str, *, dry_run: bool = False
    ) -> dict:
        """Move EVERY run and file record of this project from ``old_prefix``.

        The whole-project counterpart of :meth:`relocate_session_paths`, for a
        project directory that was moved, copied or mounted elsewhere (see
        :mod:`._rebase_store`). A run's ``script_path`` and the paths inside
        its metadata move too. Returns ``{"runs", "file_hashes"}``: how many
        rows moved (or would move, with ``dry_run``).
        """
        runs = []
        for row in self._runs.rows():
            payload = relocated_run_row(row.values, old_prefix, new_prefix)
            if payload is not None:
                runs.append(payload)
        hash_rows = self._file_hashes.rows()
        if dry_run:
            moved = sum(
                relocated_hash_row(r.values, old_prefix, new_prefix) is not None
                for r in hash_rows
            )
            return {"runs": len(runs), "file_hashes": moved}
        with self._runs.batch():
            for payload in runs:
                self._runs.put(payload, expected_revision=ANY_REVISION)
        with self._file_hashes.batch():
            moved = self._put_relocated_hash_rows(hash_rows, old_prefix, new_prefix)
        return {"runs": len(runs), "file_hashes": moved}


# EOF
