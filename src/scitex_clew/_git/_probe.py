#!/usr/bin/env python3
"""Read git version facts for clew's provenance records (plain ``git``, no deps).

WHY THIS EXISTS
---------------
A SciTeX Hub project is a git repository, so "which version of the sources
was this built from" already has a precise answer: a commit. A content hash
says the bytes are the same; a commit says where in the project's history
they sit, and gives a reader a link to that history. Clew records both.

Everything here shells out to ``git`` with a timeout and returns ``None`` (or
leaves the file out) when git is missing, the directory is not a work tree,
or a call fails or times out: a run outside git records exactly what it
recorded before. ``SCITEX_CLEW_GIT=0`` turns the probes off.

Probes never take git's index lock (``GIT_OPTIONAL_LOCKS=0``), so a run that
records provenance cannot collide with the user's own ``git`` commands, and
read every path literally (``GIT_LITERAL_PATHSPECS=1``): a file named
``data[1].csv`` or ``:(exclude)x`` is that file, never a glob or a magic
pathspec.
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
from pathlib import Path
from typing import Iterable

__all__ = [
    "GIT_ENV",
    "commit_exists",
    "enabled",
    "file_states",
    "head_commit",
    "repo_root",
    "repo_state",
    "run_git",
]

#: Opt-out switch: ``SCITEX_CLEW_GIT=0`` records no git facts.
GIT_ENV = "SCITEX_CLEW_GIT"
#: Seconds one git call may take before it is abandoned.
TIMEOUT_S = 5.0
#: Paths per ``git log`` / ``git status`` call (keeps argv bounded).
_CHUNK = 200
#: Environment that would point git at another repository (set inside git
#: hooks, for example): dropped so a probe reads the directory it is given.
_LOCATION_ENV = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_COMMON_DIR",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
)
_COMMIT_ID = re.compile(r"[0-9a-fA-F]{4,64}")


def _git_env() -> dict:
    env = {k: v for k, v in os.environ.items() if k not in _LOCATION_ENV}
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_NO_LAZY_FETCH"] = "1"
    env["GIT_LITERAL_PATHSPECS"] = "1"
    env["LC_ALL"] = "C"
    return env


def enabled() -> bool:
    """False when ``$SCITEX_CLEW_GIT`` is ``0`` / ``false`` / ``no`` / ``off``."""
    return os.environ.get(GIT_ENV, "1").strip().lower() not in ("0", "false", "no", "off")


def run_git(cwd: str | Path, *args: str, timeout: float = TIMEOUT_S) -> str | None:
    """``git -C cwd <args>`` stdout, or None on any failure or timeout."""
    env = _git_env()
    try:
        done = subprocess.run(
            ["git", "-C", str(cwd), "-c", "core.quotePath=false", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return done.stdout if done.returncode == 0 else None


def _directory(path: str | Path | None) -> Path | None:
    p = Path(path) if path is not None else Path.cwd()
    try:
        p = p.resolve()
    except (OSError, RuntimeError):
        return None
    while not p.is_dir():
        if p.parent == p:
            return None
        p = p.parent
    return p


def repo_root(path: str | Path | None = None) -> Path | None:
    """The top of the work tree holding ``path`` (default: cwd), else None."""
    if not enabled():
        return None
    directory = _directory(path)
    if directory is None:
        return None
    out = run_git(directory, "rev-parse", "--show-toplevel")
    return Path(out.strip()).resolve() if out and out.strip() else None


def head_commit(root: str | Path) -> str | None:
    """The full HEAD commit hash, or None for a repository with no commit."""
    out = run_git(root, "rev-parse", "--verify", "-q", "HEAD^{commit}")
    return out.strip() or None if out else None


def commit_exists(root: str | Path, commit: str) -> bool:
    """Whether ``commit`` is still a commit object in the repository."""
    if not commit or not _COMMIT_ID.fullmatch(commit):
        return False  # a stored value is data: never handed to git as an option
    return run_git(root, "cat-file", "-e", f"{commit}^{{commit}}") is not None


def origin_tracks_commit(root: str | Path, commit: str) -> bool:
    """Whether a locally known branch of origin contains the commit."""
    if not _COMMIT_ID.fullmatch(commit):
        return False
    refs = run_git(
        root,
        "for-each-ref",
        f"--contains={commit}",
        "--format=%(refname)",
        "refs/remotes/origin/",
    )
    return any(ref != "refs/remotes/origin/HEAD" for ref in (refs or "").splitlines())


def _sanitize_url(url: str | None) -> str | None:
    """A remote URL without credentials.

    ``user:token@`` is dropped (also when ``url.<base>.insteadOf`` rewrote
    the URL to carry one), and so are a ``?query`` and ``#fragment``, where
    an access token can ride too.
    """
    if not url:
        return None
    url = url.strip()
    if "://" in url:
        scheme, rest = url.split("://", 1)
        rest = re.split(r"[?#]", rest, maxsplit=1)[0]
        host, _, path = rest.partition("/")
        host = host.rsplit("@", 1)[-1]
        return f"{scheme}://{host}/{path}" if path else f"{scheme}://{host}"
    return url


def repo_state(path: str | Path | None = None) -> dict | None:
    """The repository holding ``path``: root, HEAD, branch, dirty, remote.

    Returns None outside a git work tree (or with the probes disabled).

    Returns
    -------
    dict or None
        ``root`` (absolute work-tree top), ``head`` (full commit hash, None
        before the first commit), ``branch`` (None when detached),
        ``committed_at`` (HEAD's committer date, ISO 8601), ``dirty``
        (a tracked file differs from HEAD, staged or not), ``untracked``
        (count of untracked, not ignored, files) and ``remote_url``
        (``origin``'s URL without credentials, else None).
    """
    root = repo_root(path)
    if root is None:
        return None
    head = head_commit(root)
    branch = run_git(root, "symbolic-ref", "--short", "-q", "HEAD")
    committed_at = run_git(root, "log", "-1", "--format=%cI", "HEAD") if head else None
    status = run_git(root, "status", "--porcelain=v1", "-z", "--untracked-files=normal")
    entries = _parse_status(status) if status is not None else {}
    remote = run_git(root, "remote", "get-url", "origin")
    return {
        "root": str(root),
        "head": head,
        "branch": branch.strip() or None if branch else None,
        "committed_at": committed_at.strip() or None if committed_at else None,
        "dirty": any(code != "??" for code in entries.values()) if status is not None else None,
        "untracked": sum(1 for code in entries.values() if code == "??"),
        "remote_url": _sanitize_url(remote),
    }


def _parse_status(out: str) -> dict[str, str]:
    """``git status --porcelain=v1 -z`` -> ``{relative path: XY code}``."""
    entries: dict[str, str] = {}
    fields = out.split("\0")
    i = 0
    while i < len(fields):
        item = fields[i]
        i += 1
        if len(item) < 4:
            continue
        code, rel = item[:2], item[3:]
        entries[rel] = code
        if code[0] in "RC":  # a rename/copy is followed by its source path
            i += 1
    return entries


def _relative(root: Path, path: str | Path) -> str | None:
    try:
        return Path(path).resolve().relative_to(root).as_posix()
    except (ValueError, OSError, RuntimeError):
        return None


def _last_commits(root: Path, rels: list[str]) -> dict[str, str]:
    """``{relative path: hash of the last commit touching it}`` (one walk).

    Equivalent to ``git log -1 --format=%H -- <file>`` per file, done in one
    history walk per chunk: the first commit listing a path is its last. The
    walk is read as it streams and stopped as soon as every path of the
    chunk has its commit, so a long history is only read back to the oldest
    "last commit" needed, and never past :data:`TIMEOUT_S` (paths not reached
    by then get no commit).
    """
    found: dict[str, str] = {}
    for start in range(0, len(rels), _CHUNK):
        chunk = rels[start : start + _CHUNK]
        args = ["log", "--no-renames", "--format=%x01%H", "--name-only", "HEAD", "--", *chunk]
        found.update(_stream_first_commits(root, args, set(chunk)))
    return found


def _stream_first_commits(root: Path, args: list[str], wanted: set[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    try:
        proc = subprocess.Popen(
            ["git", "-C", str(root), "-c", "core.quotePath=false", *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            env=_git_env(),
        )
    except (OSError, ValueError):
        return found
    # a silent walk (no matching commit for a while) still ends on time
    watchdog = threading.Timer(TIMEOUT_S, proc.kill)
    watchdog.start()
    commit = None
    try:
        for line in proc.stdout:
            line = line.rstrip("\n")
            if line.startswith("\x01"):
                commit = line[1:].strip()
            elif line and commit and line in wanted and line not in found:
                found[line] = commit
                if len(found) == len(wanted):
                    break
    finally:
        watchdog.cancel()
        proc.kill()
        proc.stdout.close()
        proc.wait()
    return found


def file_states(paths: Iterable[str | Path], root: str | Path) -> dict[str, dict]:
    """Per file under ``root``: its last commit and how it stands against HEAD.

    Parameters
    ----------
    paths
        Files to describe (absolute or relative to the cwd). Files outside
        ``root`` are left out.
    root
        The work-tree top (:func:`repo_root`).

    Returns
    -------
    dict
        ``{path relative to root: {"commit", "state"}}``. ``commit`` is the
        last commit that touched the path (None when never committed);
        ``state`` is ``clean`` (identical to HEAD), ``modified`` (differs
        from HEAD, staged or not), ``untracked``, ``ignored`` or ``missing``
        (tracked by nothing and absent from disk).
    """
    root = Path(root).resolve()
    rels = sorted({r for r in (_relative(root, p) for p in paths) if r})
    if not rels:
        return {}
    statuses: dict[str, str] = {}
    for start in range(0, len(rels), _CHUNK):
        out = run_git(
            root,
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=all",
            "--ignored=matching",
            "--",
            *rels[start : start + _CHUNK],
        )
        if out is None:
            return {}
        statuses.update(_parse_status(out))
    commits = _last_commits(root, rels) if head_commit(root) else {}
    states: dict[str, dict] = {}
    for rel in rels:
        code = statuses.get(rel)
        if code is None:
            # an untracked or ignored DIRECTORY is listed once, as "dir/"
            code = next(
                (c for key, c in statuses.items() if key.endswith("/") and rel.startswith(key)),
                None,
            )
        if code == "??":
            state = "untracked"
        elif code == "!!":
            state = "ignored"
        elif code is not None:
            state = "modified"
        elif (root / rel).exists():
            # git status lists every untracked, ignored or changed path, so a
            # present path it does not list is tracked and identical to HEAD
            # (decided without the history walk, which may stop early)
            state = "clean"
        else:
            state = "missing"
        states[rel] = {"commit": commits.get(rel), "state": state}
    return states


# EOF
