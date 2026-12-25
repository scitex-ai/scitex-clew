#!/usr/bin/env python3
"""Write an offline-run manifest on the host where the step ran.

The counterpart of :func:`~scitex_clew._offline._ingest.ingest_offline_run`:
run it at the end of a job that could not reach a Clew store (no store, no
database, nothing but the files and this package). It hashes the declared
files, records the code identity (git commit of the script, whether the
working tree was dirty) and writes ``manifest.yaml`` + ``files.csv`` in the
format :mod:`scitex_clew._offline._manifest` reads. Paths are written
project-relative, so the manifest stays valid wherever the project is checked
out.
"""

from __future__ import annotations

import csv
import hashlib
import os
import socket
import subprocess
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from .._core._times import iso_of_epoch, now_iso, to_utc_iso
from ._manifest import SCHEMA, SCHEMA_VERSION


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _at(root: Path, path: str | Path) -> Path:
    """``path``, a relative one taken relative to the project root."""
    p = Path(path)
    return p if p.is_absolute() else root / p


def _expand(paths: Iterable[str | Path], root: Path) -> list[Path]:
    """Files named, and every file under a named directory (sorted)."""
    out: list[Path] = []
    for p in paths:
        p = _at(root, p)
        if p.is_dir():
            out.extend(sorted(q for q in p.rglob("*") if q.is_file()))
        elif p.is_file():
            out.append(p)
        else:
            raise FileNotFoundError(f"declared file not found: {p}")
    return out


def _rel(path: Path, root: Path) -> str:
    """Project-relative POSIX path, or the absolute path when outside the root."""
    resolved = path.resolve()
    try:
        return resolved.relative_to(root).as_posix()
    except ValueError:
        return resolved.as_posix()


def _git(root: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def _code_identity(script: Path, root: Path) -> dict[str, Any]:
    rel = _rel(script, root)
    code: dict[str, Any] = {"script": rel, "script_sha256": _sha256_file(script)}
    head = _git(root, "rev-parse", "HEAD")
    if head:
        code["repo_head"] = head
        code["script_last_commit"] = _git(root, "log", "-1", "--format=%H", "--", rel)
        dirty = _git(root, "status", "--porcelain", "--", rel)
        code["script_dirty"] = bool(dirty)
    return code


def write_offline_manifest(
    out_dir: str | Path,
    *,
    step: str,
    reason: str,
    inputs: Mapping[str, Iterable[str | Path]],
    outputs: Mapping[str, Iterable[str | Path]],
    script: str | Path | None = None,
    config: Iterable[str | Path] = (),
    project_root: str | Path | None = None,
    hash_inputs: bool = True,
    started_at: str | None = None,
    finished_at: str | None = None,
    status: str = "success",
    extra: Mapping[str, Any] | None = None,
) -> Path:
    """Hash the declared files and write ``manifest.yaml`` + ``files.csv``.

    Parameters
    ----------
    out_dir : str or Path
        Directory to write into (created).
    step : str
        Name of the step (e.g. ``"calc_pac"``).
    reason : str
        Why the step cannot be re-run where its claims are verified.
    inputs, outputs : mapping
        ``{role label: [files or directories]}``; a directory contributes
        every file under it.
    script : str or Path, optional
        The script that ran; its sha256 and git commit are recorded.
    config : iterable, optional
        Config files the step read (recorded with their sha256).
    project_root : str or Path, optional
        Root the paths are written relative to, and relative declared paths
        are taken from (default: the current directory).
    hash_inputs : bool
        False records inputs by size and mtime only (for inputs too large to
        hash); outputs are always hashed, since that is what links downstream
        sessions to this run.
    started_at, finished_at : str, optional
        ISO times of the computation (default: unset / now). A time without
        a zone is taken as local time of this machine.
    status : str
        ``success`` or ``failed``.
    extra : mapping, optional
        More header fields (``job``, ``partition``, ``environment``, ...).

    Returns
    -------
    Path
        The written ``manifest.yaml``.
    """
    import yaml

    root = Path(project_root or os.getcwd()).resolve()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    for kind, groups, do_hash in (
        ("input", inputs, hash_inputs),
        ("output", outputs, True),
    ):
        for role, paths in groups.items():
            for p in _expand(paths, root):
                st = p.stat()
                rows.append(
                    {
                        "role": role,
                        "kind": kind,
                        "path": _rel(p, root),
                        "size": st.st_size,
                        "mtime": iso_of_epoch(st.st_mtime),
                        "sha256": _sha256_file(p) if do_hash else "",
                    }
                )
    with (out / "files.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["role", "kind", "path", "size", "mtime", "sha256"]
        )
        writer.writeheader()
        writer.writerows(rows)

    header: dict[str, Any] = {
        "schema": SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "step": step,
        "strictness": "exception",
        "reason": reason,
        "project_root": root.as_posix(),
        "host": os.environ.get("SCITEX_CLEW_HOST") or socket.gethostname(),
        "status": status,
    }
    if started_at:
        header["started_at"] = to_utc_iso(started_at)
    header["finished_at"] = to_utc_iso(finished_at) or now_iso()
    if script is not None:
        header["code"] = _code_identity(_at(root, script), root)
    cfg = [
        {"path": _rel(_at(root, c), root), "sha256": _sha256_file(_at(root, c))}
        for c in config
    ]
    if cfg:
        header["config"] = cfg
    header["n_inputs"] = sum(1 for r in rows if r["kind"] == "input")
    header["n_outputs"] = sum(1 for r in rows if r["kind"] == "output")
    header["files_csv"] = "files.csv"
    for key, value in (extra or {}).items():
        header.setdefault(key, value)

    manifest = out / "manifest.yaml"
    manifest.write_text(yaml.safe_dump(header, sort_keys=False), encoding="utf-8")
    return manifest


__all__ = ["write_offline_manifest"]

# EOF
