#!/usr/bin/env python3
"""The git facts clew stores with a run, a claim and a stamp.

Where they live (no schema change; every field is optional):

* a run -> ``runs.metadata["clew_git"]``: the repository at the run's start
  (``root``, ``head``, ``branch``, ``committed_at``, ``dirty``,
  ``untracked``, ``remote_url``) and, once the run closes, ``files``: per
  recorded input / output / script under the repository, its last commit
  and its ``state`` against HEAD (see :func:`._probe.file_states`). Paths
  are relative to the repository root, so the record survives a move of the
  project directory (``clew store rebase``).
* a claim -> the reserved ``metadata["clew:git"]`` (read back as
  ``Claim.git``): the same repository fields plus ``files`` for the claim's
  document and its source file.
* a stamp -> ``metadata["git"]``: the repository fields at stamping time.

Outside git, or with ``SCITEX_CLEW_GIT=0``, nothing is added.

Registering many claims in one process asks git about the same repository
again and again; those answers are reused while git's own state files
(index, HEAD and its reflog) and the file itself are unchanged. The
repository-wide ``dirty`` flag is reused for at most :data:`_REPO_TTL_S`.
"""

from __future__ import annotations

import functools
import os
import time
from pathlib import Path
from typing import Iterable

from .._core import getLogger
from ._links import web_links
from ._probe import enabled, file_states, repo_root, repo_state, run_git

__all__ = [
    "CLAIM_KEY",
    "RUN_KEY",
    "claim_record",
    "describe",
    "record_run_files",
    "run_files_record",
    "run_record",
    "start_git_record",
]

#: Key of the git record in a run's metadata.
RUN_KEY = "clew_git"
#: Reserved key of the git record in a claim's metadata.
CLAIM_KEY = "clew:git"
_logger = getLogger(__name__)
_REPO_TTL_S = 2.0
_repo_cache: dict = {}
_file_cache: dict = {}


def run_record(path: str | Path | None) -> dict | None:
    """The repository holding ``path`` at a run's start, or None."""
    return repo_state(path) if enabled() else None


def run_files_record(state: dict | None, paths: Iterable[str | Path]) -> dict:
    """``{relative path: {"commit", "state"}}`` for a run's files under its repo."""
    if not state or not state.get("root"):
        return {}
    return file_states(paths, state["root"])


def start_git_record(metadata: dict, script_path: str | None) -> dict | None:
    """Put the repository state into a run's opening ``metadata``; return it.

    The repository is the one holding the run's project root, else the one
    holding its script. None (and ``metadata`` untouched) outside git.
    """
    try:
        root_info = metadata.get("clew_project_root") or {}
        state = run_record(root_info.get("project_root"))
        if state is None and script_path:
            state = run_record(Path(script_path).parent)
    except Exception as exc:  # noqa: BLE001 - provenance extra, never fatal
        _logger.warning("scitex-clew: git state not recorded: %s", exc)
        return None
    if state is not None:
        metadata[RUN_KEY] = state
    return state


def record_run_files(tracker) -> None:
    """At a run's close: each recorded file's last commit and state.

    Bound as ``SessionTracker._record_git_files``; merges ``files`` into the
    run's ``clew_git`` metadata. A failure is logged, never raised.
    """
    state = getattr(tracker, "_git", None)
    if state is None:
        return
    paths = [*tracker._inputs, *tracker._outputs]
    if tracker.script_path:
        paths.append(str(Path(tracker.script_path).resolve()))
    try:
        files = run_files_record(state, paths)
        tracker._db.merge_run_metadata(
            tracker.session_id, {RUN_KEY: {**state, "files": files}}
        )
    except Exception as exc:  # noqa: BLE001 - provenance extra, never fatal
        _logger.warning("scitex-clew: git file record skipped: %s", exc)


@functools.lru_cache(maxsize=64)
def _git_dir(root: str) -> str | None:
    out = run_git(root, "rev-parse", "--absolute-git-dir")
    return out.strip() if out else None


def _stat(path: str | Path) -> tuple | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size, st.st_ino)


def _repo_key(root: str) -> tuple | None:
    git_dir = _git_dir(root)
    if git_dir is None:
        return None
    return tuple(_stat(Path(git_dir) / name) for name in ("index", "HEAD", "logs/HEAD"))


def _cached_repo_state(root: str) -> dict | None:
    key = (root, _repo_key(root))
    hit = _repo_cache.get(key)
    if hit is not None and time.monotonic() - hit[0] < _REPO_TTL_S:
        return hit[1]
    state = repo_state(root)
    _repo_cache.clear()
    _repo_cache[key] = (time.monotonic(), state)
    return state


def _cached_file_states(root: str, paths: list[str]) -> dict:
    repo_key = _repo_key(root)
    out: dict = {}
    missing: list[str] = []
    keys: dict[str, tuple] = {}
    for p in paths:
        keys[p] = (root, repo_key, p, _stat(p))
        hit = _file_cache.get(keys[p])
        if hit is None:
            missing.append(p)
        else:
            out.update(hit)
    if missing:
        fresh = file_states(missing, root)
        if len(_file_cache) > 4096:
            _file_cache.clear()
        for p in missing:
            rel = Path(p).resolve().relative_to(root).as_posix() if _inside(p, root) else None
            entry = {rel: fresh[rel]} if rel in fresh else {}
            _file_cache[keys[p]] = entry
            out.update(entry)
    return out


def _inside(path: str, root: str) -> bool:
    try:
        Path(path).resolve().relative_to(root)
    except (ValueError, OSError, RuntimeError):
        return False
    return True


@functools.lru_cache(maxsize=256)
def _dir_root(directory: str) -> Path | None:
    """The work tree holding ``directory`` (asked once per directory).

    Registering many claims asks for the same few directories; whether a
    directory sits in a work tree does not change within a process.
    """
    return repo_root(directory)


def claim_record(*paths: str | None) -> dict | None:
    """The repository state and per-file commits for a claim's files, or None."""
    files = [str(Path(p).resolve()) for p in paths if p]
    if not enabled() or not files:
        return None
    root = next((r for r in (_dir_root(str(Path(p).parent)) for p in files) if r), None)
    if root is None:
        return None
    state = _cached_repo_state(str(root))
    if state is None:
        return None
    return {**state, "files": _cached_file_states(str(root), files)}


def describe(state: dict | None, *, repository_url: str | None = None) -> dict | None:
    """A recorded repository state plus a short hash and web links.

    The shape Live Paper and the CLI show: ``commit`` / ``short`` /
    ``committed_at`` / ``branch`` / ``dirty`` / ``repository_url`` /
    ``commit_url`` / ``history_url`` (links None unless the commit is on a declared public origin).
    """
    if not state or not state.get("head"):
        return None
    head = state["head"]
    return {
        "vcs": "git",
        "commit": head,
        "short": head[:7],
        "committed_at": state.get("committed_at"),
        "branch": state.get("branch"),
        "dirty": state.get("dirty"),
        **web_links(
            state.get("remote_url"),
            head,
            start=state.get("root"),
            repository_url=repository_url,
        ),
    }


# EOF
