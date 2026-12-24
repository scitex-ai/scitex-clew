#!/usr/bin/env python3
"""Compare a run's recorded files with the repository as it is now.

The content hash answers "are these the same bytes?"; the recorded commit
answers "is this the same place in the history?". The two can disagree, and
that disagreement is worth telling apart from a real change:

``unchanged``
    same bytes, same last commit.
``recommitted``
    same bytes, but the file's last commit is no longer the recorded one:
    the history was rebased or amended, the file was committed after the run
    (it was modified or untracked then), or the repository moved under a new
    history. The result still holds; only its place in the history changed.
    ``recorded_commit_exists`` says whether the recorded commit is still in
    the repository (False after a rebase that dropped it).
``content_changed``
    the bytes differ from the recorded hash, whatever the commit says.
``missing``
    the file is gone.
``not_recorded``
    the run (or this file) carries no git record: recorded outside a work
    tree, before clew recorded git facts, or with ``SCITEX_CLEW_GIT=0``.

A frozen file is not re-read (its recorded hash is trusted, as everywhere
in clew); only its commit is compared.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from ._probe import commit_exists, file_states, head_commit, repo_root
from ._record import RUN_KEY

__all__ = ["GIT_STATUSES", "verify_git"]

#: Per-file verdicts, in display order.
GIT_STATUSES = ("unchanged", "recommitted", "content_changed", "missing", "not_recorded")
#: Verdicts that mean the recorded result no longer stands.
FAILING = frozenset({"content_changed", "missing"})


def _metadata(run: dict) -> dict:
    raw = run.get("metadata")
    if isinstance(raw, dict):
        return raw
    try:
        meta = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return meta if isinstance(meta, dict) else {}


def _relative(path: str, root: Path | None) -> str | None:
    if root is None:
        return None
    try:
        return Path(path).resolve().relative_to(root).as_posix()
    except (ValueError, OSError, RuntimeError):
        return None


def _session(db, session_id: str) -> dict:
    from .._hash import hash_file

    run = db.get_run(session_id)
    if run is None:
        return {"session_id": session_id, "found": False, "files": []}
    record = _metadata(run).get(RUN_KEY) or None
    recorded_root = Path(record["root"]) if record and record.get("root") else None
    recorded_files = (record or {}).get("files") or {}
    rows = db.session_file_records(session_id)
    paths = sorted({r["file_path"] for r in rows if r.get("file_path")})
    current_root = next((r for r in (repo_root(p) for p in paths) if r), None)
    if current_root is None and recorded_root is not None:
        current_root = repo_root(recorded_root)
    current = file_states(paths, current_root) if current_root and record else {}
    head = head_commit(current_root) if current_root else None
    exists_cache: dict[str, bool] = {}
    files = []
    for row in sorted(rows, key=lambda r: (r.get("role") or "", r.get("file_path") or "")):
        path = row["file_path"]
        rel = _relative(path, current_root) or _relative(path, recorded_root)
        entry = recorded_files.get(rel) if rel else None
        item = {
            "path": path,
            "relative_path": rel,
            "role": row.get("role"),
            "recorded_hash": row.get("hash"),
            "recorded_commit": entry.get("commit") if entry else None,
            "recorded_state": entry.get("state") if entry else None,
            "current_commit": None,
            "current_state": None,
        }
        if entry is None:
            item["status"] = "not_recorded"
            files.append(item)
            continue
        now = current.get(rel) or {}
        item["current_commit"] = now.get("commit")
        item["current_state"] = now.get("state")
        if not Path(path).exists():
            item["status"] = "missing"
        elif not row.get("frozen") and hash_file(path) != row.get("hash"):
            item["status"] = "content_changed"
        elif item["recorded_commit"] == item["current_commit"]:
            item["status"] = "unchanged"
        else:
            item["status"] = "recommitted"
        recorded_commit = item["recorded_commit"]
        if recorded_commit and current_root is not None:
            if recorded_commit not in exists_cache:
                exists_cache[recorded_commit] = commit_exists(current_root, recorded_commit)
            item["recorded_commit_exists"] = exists_cache[recorded_commit]
        if row.get("frozen"):
            item["frozen"] = True
        files.append(item)
    recorded_head = (record or {}).get("head")
    return {
        "session_id": session_id,
        "found": True,
        "recorded": (
            {k: v for k, v in record.items() if k != "files"} if record else None
        ),
        "current_head": head,
        "head_moved": bool(record) and recorded_head != head,
        "status": _session_status(files, record),
        "files": files,
    }


def _session_status(files: list[dict], record: dict | None) -> str:
    if not record:
        return "not_recorded"
    present = [f["status"] for f in files if f["status"] != "not_recorded"]
    for status in ("missing", "content_changed", "recommitted"):
        if status in present:
            return status
    return "unchanged"


def verify_git(
    session_ids: Iterable[str] | str | None = None,
    *,
    limit: int = 20,
) -> dict:
    """Recheck runs' files against their recorded commits and hashes.

    Parameters
    ----------
    session_ids
        One session id or several. Default: the ``limit`` most recent runs.
    limit
        How many recent runs to check when ``session_ids`` is not given.

    Returns
    -------
    dict
        ``ok`` (no file is ``content_changed`` or ``missing``), ``counts``
        (per-file verdicts, see :data:`GIT_STATUSES`) and ``sessions``: per
        run its ``recorded`` repository state, ``current_head``,
        ``head_moved``, an overall ``status`` and ``files`` (``path``,
        ``relative_path``, ``role``, ``status``, ``recorded_commit`` /
        ``current_commit``, ``recorded_state`` / ``current_state`` and,
        when a commit was recorded, ``recorded_commit_exists``).
    """
    from .._db import get_db

    db = get_db()
    if isinstance(session_ids, str):
        ids = [session_ids]
    elif session_ids is None:
        ids = [r["session_id"] for r in db.list_runs(limit=limit)]
    else:
        ids = list(session_ids)
    sessions = [_session(db, sid) for sid in ids]
    counts = {status: 0 for status in GIT_STATUSES}
    for session in sessions:
        for item in session["files"]:
            counts[item["status"]] += 1
    missing_runs = [s["session_id"] for s in sessions if not s["found"]]
    return {
        "ok": not missing_runs and not any(counts[s] for s in FAILING),
        "counts": counts,
        "sessions_not_found": missing_runs,
        "sessions": sessions,
    }


# EOF
