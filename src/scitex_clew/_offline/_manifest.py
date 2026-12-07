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

Nothing here touches the store: :func:`read_offline_manifest` only parses and
checks, so it also runs on the remote host to validate before copying.
"""

from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from .._hash import STAT_HASH_PREFIX

#: Schema name written by :func:`scitex_clew.write_offline_manifest`.
SCHEMA = "scitex-clew.offline-run"
SCHEMA_VERSION = "1.0.0"


_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_KINDS = ("input", "output")
_REQUIRED_COLUMNS = ("path",)


class OfflineManifestError(ValueError):
    """The manifest or its file list is malformed or inconsistent."""


@dataclass
class OfflineFile:
    """One file of an offline run, as declared."""

    kind: str  # "input" | "output"
    role: str  # free label, e.g. "raw_ecog_h5"
    path: str  # as written in files.csv
    size: int | None
    mtime: str | None  # naive local ISO time, or None
    sha256: str | None  # lowercase hex, or None (size-only)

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
        return "; ".join(parts)

    def counts(self) -> dict[str, int]:
        """``{"input": n, "output": n, "<role>": n, ...}`` (config included)."""
        return _listed_counts(self.files)


def _truthy(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "dirty"}
    return bool(value)


def to_local_iso(value: Any) -> str | None:
    """Epoch seconds or ISO 8601 -> naive local ISO (how Clew stores times).

    Clew compares record times as naive local datetimes, so an aware time is
    converted to local time and its offset dropped. Empty -> None.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            return datetime.fromtimestamp(float(text)).isoformat()
        except ValueError:
            pass
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise OfflineManifestError(f"unreadable time {value!r}") from exc
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt.isoformat()


def _load_yaml(path: Path) -> dict[str, Any]:
    import yaml

    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise OfflineManifestError(f"{path}: not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise OfflineManifestError(f"{path}: top level must be a mapping")
    return data


def _sha256(value: Any, where: str) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if not _HEX64.match(text):
        raise OfflineManifestError(
            f"{where}: sha256 must be 64 hex characters, got {text!r}"
        )
    return text.lower()


def _check_header(header: dict[str, Any], where: Path) -> None:
    if not str(header.get("step") or "").strip():
        raise OfflineManifestError(f"{where}: 'step' is required")
    if not str(header.get("reason") or "").strip():
        raise OfflineManifestError(
            f"{where}: 'reason' is required — say why this step cannot be re-run "
            "where the claims are verified"
        )
    strictness = header.get("strictness")
    if strictness not in (None, "", "exception"):
        raise OfflineManifestError(
            f"{where}: strictness {strictness!r} is not supported; an offline run "
            "is always recorded as 'exception'"
        )
    code = header.get("code")
    if code is not None and not isinstance(code, dict):
        raise OfflineManifestError(f"{where}: 'code' must be a mapping")
    if code and code.get("script_sha256") is not None:
        _sha256(code.get("script_sha256"), f"{where}: code.script_sha256")
    config = header.get("config")
    if config is not None and not isinstance(config, list):
        raise OfflineManifestError(
            f"{where}: 'config' must be a list of {{path, sha256}}"
        )


def _read_files(path: Path) -> list[OfflineFile]:
    if not path.is_file():
        raise OfflineManifestError(f"file list not found: {path}")
    files: list[OfflineFile] = []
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
            if kind not in _KINDS:
                raise OfflineManifestError(
                    f"{where}: kind must be input or output, got {kind!r}"
                )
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
                mtime = to_local_iso(row.get("mtime"))
            except OfflineManifestError as exc:
                raise OfflineManifestError(f"{where}: {exc}") from exc
            files.append(OfflineFile(kind, role or kind, row["path"], size, mtime, sha))
    return files


def _check_counts(header: dict[str, Any], counts: dict[str, int], where: Path) -> None:
    """Every ``n_<x>`` the header states must match the file list.

    The guard against a truncated or partially copied ``files.csv``: a short
    list would otherwise be recorded as if it were the whole run.
    """
    aliases = {"inputs": "input", "outputs": "output"}
    for key, value in header.items():
        if not (isinstance(key, str) and key.startswith("n_")):
            continue
        name = key[2:]
        if name == "files":
            actual = counts["input"] + counts["output"]
        else:
            name = aliases.get(name, name)
            if name not in counts:
                continue  # a count of something not listed per file
            actual = counts[name]
        try:
            stated = int(value)
        except (TypeError, ValueError):
            continue
        if stated != actual:
            raise OfflineManifestError(
                f"{where}: {key}={stated} but files.csv lists {actual} — "
                "the file list is incomplete or the manifest is stale"
            )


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
    files = _read_files(files_csv)
    # Checked over files.csv rows only (config entries come from the header).
    _check_counts(header, _listed_counts(files), path)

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
    "to_local_iso",
]

# EOF
