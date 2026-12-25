#!/usr/bin/env python3
"""Read and check an offline-run manifest (``manifest.yaml`` + ``files.csv``).

An offline run is a computation that was executed where no Clew store was
reachable (a GPU job on an HPC cluster, a collaborator's machine). Its author
describes it in two files written on that host:

``manifest.yaml`` (the header)::

    step: calc_pac_around_seizures        # required: what the step is
    reason: "GPU PAC on the cluster; no store reachable there"   # required
    strictness: exception                 # optional; only "exception" is accepted
    project_root: /remote/path/to/project # optional: the root on THAT host
    host: login-node-1                    # optional (host of the job that wrote the manifest)
    job: "123456"                         # optional
    partition: gpu                        # optional
    started_at: 2026-12-01T10:00:00       # optional: start of the computation
    finished_at: 2026-12-01T18:00:00      # optional: end of the computation
    status: success                       # optional: success / failed / ...
    code:                                 # optional, recommended
      script: scripts/calc_pac.py         #   project-relative
      script_sha256: <64 hex>
      script_last_commit: <git sha>       #   last commit touching the script
      repo_head: <git sha>
      script_dirty: false                 #   uncommitted changes at run time
    config:                               # optional: config files the step read
      - {path: config/PAC.yaml, sha256: <64 hex>}
    environment: {...}                    # optional, kept as-is
    inputs: ...                           # optional summaries, kept as-is
    outputs: ...
    n_inputs: 120                         # optional counts, CHECKED against files.csv
    n_outputs: 17648                      #   (n_<role> too, e.g. n_pac_db)
    files_csv: files.csv                  # default: files.csv beside the manifest

``files.csv`` (one row per file; scales to tens of thousands of rows)::

    role,kind,path,size,mtime,sha256
    raw_ecog_h5,input,data/raw/p01.h5,104857600,1764547200.0,
    pac_db,output,pac_db/3fa1.db,24117248,2026-12-01T17:59:01,9b0c...

* ``kind`` is ``input`` or ``output`` (a ``role`` of ``input``/``output`` is
  accepted when ``kind`` is absent); ``role`` is a free label kept per file.
* ``path`` is project-relative. An absolute path under ``project_root`` is
  made relative to it; any other absolute path is a file OUTSIDE the project
  (recorded as external, checked when reachable here).
* ``sha256`` may be empty for an input too large to hash: the file is then
  recorded by size only (a weaker check, reported as such). ``size`` is then
  required. An output without ``sha256`` cannot link a downstream session to
  this run, which is reported.
* ``mtime`` (epoch seconds or ISO 8601) is when the bytes were written; it
  orders this run before the sessions that later read its outputs.
* A ``kind`` other than input/output (e.g. ``sidecar`` for SQLite -shm/-wal
  files) is listed but not provenance: counted and reported, not recorded.
* ``counts: [{role_kind: "pac_db/output", n: 9250}, ...]`` in the header is
  checked exactly per ``role/kind``; with it present a disagreeing legacy
  ``n_<x>`` is only a warning.
* ``missing_inputs: [...]`` in the header, or ``missing_inputs.txt`` beside
  it (``missing: <path>`` per line), names inputs the step referenced but
  that were absent: reported, and stated in the exception reason.

Nothing here touches the store: :func:`read_offline_manifest` only parses and
checks, so it also runs on the remote host to validate before copying.
"""

from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from .._core._times import is_naive
from .._hash import STAT_HASH_PREFIX
from ._checks import (
    _KINDS,
    OfflineManifestError,
    _check_counts,
    _check_header,
    _load_yaml,
    _missing_inputs,
    _sha256,
    _truthy,
    to_utc_iso,
)

#: Schema name written by :func:`scitex_clew.write_offline_manifest`.
SCHEMA = "scitex-clew.offline-run"
SCHEMA_VERSION = "1.0.0"


_REQUIRED_COLUMNS = ("path",)


@dataclass
class OfflineFile:
    """One file of an offline run, as declared."""

    kind: str  # "input" | "output"
    role: str  # free label, e.g. "raw_ecog_h5"
    path: str  # as written in files.csv
    size: int | None
    mtime: str | None  # UTC, offset written out, or None
    sha256: str | None  # lowercase hex, or None (size-only)
    zone_guessed: bool = False  # mtime named no zone: taken as local time here

    @property
    def weak(self) -> bool:
        """True when only the size identifies the file (no sha256)."""
        return self.sha256 is None

    @property
    def recorded_hash(self) -> str:
        """The value stored as the file's hash."""
        return self.sha256 if self.sha256 else f"{STAT_HASH_PREFIX}{self.size}"


@dataclass
class OfflineRun:
    """A parsed, checked offline-run manifest."""

    manifest_path: Path
    files_csv_path: Path
    header: dict[str, Any]
    files: list[OfflineFile]
    digest: str  # sha256 over manifest.yaml + files.csv bytes
    warnings: list[str] = field(default_factory=list)
    #: ``"role/kind" -> n`` of listed rows that are not provenance (a kind
    #: other than input/output, e.g. SQLite ``sidecar`` -shm/-wal files).
    non_provenance: dict[str, int] = field(default_factory=dict)
    #: Inputs the step referenced but that were absent when the manifest was
    #: written (``missing_inputs`` in the header, or ``missing_inputs.txt``).
    missing_inputs: list[str] = field(default_factory=list)

    @property
    def step(self) -> str:
        return str(self.header["step"])

    @property
    def reason(self) -> str:
        return str(self.header["reason"]).strip()

    @property
    def code(self) -> dict[str, Any]:
        return dict(self.header.get("code") or {})

    @property
    def script_dirty(self) -> bool:
        return _truthy(self.code.get("script_dirty"))

    @property
    def inputs(self) -> list[OfflineFile]:
        return [f for f in self.files if f.kind == "input"]

    @property
    def outputs(self) -> list[OfflineFile]:
        return [f for f in self.files if f.kind == "output"]

    @property
    def session_id(self) -> str:
        """Deterministic id: re-ingesting the same files gives the same node."""
        slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", self.step).strip("-") or "step"
        return f"offline-{slug[:48]}-{self.digest[:12]}"

    def exception_reason(self) -> str:
        """The declared reason, plus what the record itself says is weak."""
        parts = [self.reason]
        if self.script_dirty:
            parts.append("the script had uncommitted changes when it ran")
        weak_in = sum(1 for f in self.inputs if f.weak)
        if weak_in:
            parts.append(f"{weak_in} input(s) identified by size only (no sha256)")
        if self.missing_inputs:
            parts.append(
                f"{len(self.missing_inputs)} referenced input(s) absent when recorded: "
                + ", ".join(self.missing_inputs[:3])
            )
        return "; ".join(parts)

    def counts(self) -> dict[str, int]:
        """``{"input": n, "output": n, "<role>": n, ...}`` (config included)."""
        return _listed_counts(self.files)


def _read_files(path: Path) -> tuple[list[OfflineFile], dict[str, int]]:
    """``(files, rows)``: provenance files, and ``"role/kind" -> n`` over EVERY row.

    A row whose ``kind`` is neither input nor output (e.g. ``sidecar``) is
    listed but not provenance: it is counted, not recorded.
    """
    if not path.is_file():
        raise OfflineManifestError(f"file list not found: {path}")
    files: list[OfflineFile] = []
    rows: dict[str, int] = {}
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        columns = [c.strip() for c in (reader.fieldnames or [])]
        missing = [c for c in _REQUIRED_COLUMNS if c not in columns]
        if missing or not ({"kind", "role"} & set(columns)):
            raise OfflineManifestError(
                f"{path}: needs columns path and kind (or role input/output); "
                f"found {columns}"
            )
        for lineno, raw in enumerate(reader, start=2):
            row = {(k or "").strip(): (v or "").strip() for k, v in raw.items()}
            where = f"{path}:{lineno}"
            kind = row.get("kind", "").lower()
            role = row.get("role", "")
            if not kind and role.lower() in _KINDS:
                kind = role.lower()
            if not kind:
                raise OfflineManifestError(
                    f"{where}: kind must be input or output, got {kind!r}"
                )
            key = f"{role or kind}/{kind}"
            rows[key] = rows.get(key, 0) + 1
            if kind not in _KINDS:
                continue  # listed, not provenance (e.g. a SQLite sidecar)
            if not row.get("path"):
                raise OfflineManifestError(f"{where}: empty path")
            size_text = row.get("size", "")
            try:
                size = int(float(size_text)) if size_text else None
            except ValueError as exc:
                raise OfflineManifestError(
                    f"{where}: size {size_text!r} is not a number"
                ) from exc
            sha = _sha256(row.get("sha256"), where)
            if sha is None and size is None:
                raise OfflineManifestError(
                    f"{where}: a file needs sha256, or at least size"
                )
            try:
                mtime = to_utc_iso(row.get("mtime"))
            except OfflineManifestError as exc:
                raise OfflineManifestError(f"{where}: {exc}") from exc
            guessed = is_naive(row.get("mtime"))
            files.append(
                OfflineFile(kind, role or kind, row["path"], size, mtime, sha, guessed)
            )
    return files, rows


def read_offline_manifest(manifest: str | Path) -> OfflineRun:
    """Parse and check an offline-run manifest without touching any store.

    Parameters
    ----------
    manifest : str or Path
        ``manifest.yaml``, or the directory holding it.

    Returns
    -------
    OfflineRun
        The header, the file list and a content digest.

    Raises
    ------
    OfflineManifestError
        Missing required field, malformed row, bad sha256, or a stated
        ``n_*`` count that the file list does not match.
    """
    path = Path(manifest)
    if path.is_dir():
        path = path / "manifest.yaml"
    if not path.is_file():
        raise OfflineManifestError(f"manifest not found: {path}")
    header = _load_yaml(path)
    _check_header(header, path)
    files_csv = path.parent / str(header.get("files_csv") or "files.csv")
    files, rows = _read_files(files_csv)
    # Checked over files.csv rows only (config entries come from the header).
    count_warnings = _check_counts(header, rows, path)

    for i, entry in enumerate(header.get("config") or []):
        if not isinstance(entry, dict) or not entry.get("path"):
            raise OfflineManifestError(f"{path}: config[{i}] needs a path")
        sha = _sha256(entry.get("sha256"), f"{path}: config[{i}]")
        if sha is None:
            raise OfflineManifestError(f"{path}: config[{i}] needs a sha256")
        files.append(
            OfflineFile("input", "config", str(entry["path"]), None, None, sha)
        )

    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    digest.update(b"\0")
    digest.update(files_csv.read_bytes())
    run = OfflineRun(path, files_csv, header, files, digest.hexdigest())
    run.warnings.extend(count_warnings)
    run.non_provenance = {
        k: n for k, n in rows.items() if k.rpartition("/")[2] not in _KINDS
    }
    if run.non_provenance:
        run.warnings.append(
            "listed but not provenance (not recorded): "
            + ", ".join(f"{k} {n}" for k, n in sorted(run.non_provenance.items()))
        )
    run.missing_inputs = _missing_inputs(header, path)
    if run.missing_inputs:
        run.warnings.append(
            f"{len(run.missing_inputs)} referenced input(s) absent when the manifest "
            f"was written: {', '.join(run.missing_inputs[:5])}"
        )

    guessed = [k for k in ("started_at", "finished_at") if is_naive(header.get(k))]
    n_files = sum(1 for f in files if f.zone_guessed)
    if n_files:
        guessed.append(f"the mtime of {n_files} file(s)")
    if guessed:
        run.warnings.append(
            f"no time zone given for {', '.join(guessed)}: taken as local time of "
            "this machine; write the offset, as in 2026-12-25T18:03:00+09:00"
        )

    weak_out = sum(1 for f in run.outputs if f.weak)
    if weak_out:
        run.warnings.append(
            f"{weak_out} output(s) have no sha256: a session that reads them "
            "cannot be linked to this run"
        )
    if run.script_dirty:
        run.warnings.append("the script had uncommitted changes when it ran")
    if not run.code.get("script_sha256"):
        run.warnings.append("no code.script_sha256: the code identity is not recorded")
    return run


def _listed_counts(files: list[OfflineFile]) -> dict[str, int]:
    """``{"input": n, "output": n, "<role>": n, ...}`` over ``files``."""
    out: dict[str, int] = {
        "input": sum(1 for f in files if f.kind == "input"),
        "output": sum(1 for f in files if f.kind == "output"),
    }
    for f in files:
        out[f.role] = out.get(f.role, 0) + 1
    return out


def relative_to_root(path: str, remote_root: str | None) -> tuple[str, bool]:
    """``(path, inside)``: a project-relative POSIX path, or an outside absolute one.

    A relative path is inside the project. An absolute path under the remote
    ``project_root`` is made relative to it; any other absolute path is outside.
    """
    p = PurePosixPath(path)
    if not p.is_absolute():
        if ".." in p.parts:
            raise OfflineManifestError(f"path {path!r} leaves the project root")
        return str(p), True
    if remote_root:
        root = PurePosixPath(remote_root)
        try:
            return str(p.relative_to(root)), True
        except ValueError:
            pass
    return str(p), False


__all__ = [
    "SCHEMA",
    "SCHEMA_VERSION",
    "STAT_HASH_PREFIX",
    "OfflineFile",
    "OfflineManifestError",
    "OfflineRun",
    "read_offline_manifest",
    "relative_to_root",
    "to_utc_iso",
]

# EOF
