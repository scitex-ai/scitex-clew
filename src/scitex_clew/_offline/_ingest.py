#!/usr/bin/env python3
"""Ingest an offline-run manifest as a run node of the claim graph.

The run is recorded like a tracked session (a ``runs`` row and one
``file_hashes`` row per declared file), with two differences:

* ``provenance = "exception"`` and ``exception_reason`` = the declared reason
  (plus what the record itself shows is weak: a dirty script, size-only
  inputs). Clew's existing ``exception`` status means "matches its source,
  but a hand-declared step is not checked": verification checks the hashes
  of the files it declared that are present here, never re-runs it, and a
  claim whose lineage passes through it ends up ``exception``, not
  ``verified``.
* Paths come from the manifest project-relative and are stored in the same
  resolved form as every other record, against THIS host's project root.

Each output row carries the time its bytes were written (``mtime`` in
``files.csv``), so a local session that later read one of those outputs is
bound to this run by content hash, exactly like a tracked producer. Ingest
order does not matter: lineage is resolved when verifying.
"""

from __future__ import annotations

import socket
from pathlib import Path
from typing import Any

from .._core._times import CLOCK_KEY, clock_record, iso_of_epoch, local_stamp, stamp_of
from ._manifest import (
    SCHEMA,
    OfflineRun,
    read_offline_manifest,
    relative_to_root,
    to_utc_iso,
)

#: ``runs.metadata`` key of an ingested offline run.
METADATA_KEY = "offline_run"

_FAILED = {"failed", "error", "crashed", "cancelled", "canceled", "timeout"}


def _local_path(root: Path, path: str, remote_root: str | None) -> tuple[str, bool]:
    """``(resolved local path, inside the project)`` for a declared path."""
    rel, inside = relative_to_root(path, remote_root)
    if inside:
        return str((root / rel).resolve()), True
    return str(Path(rel).resolve()), False


def _times(run: OfflineRun) -> tuple[str | None, str | None]:
    header = run.header
    nested = header.get("run") if isinstance(header.get("run"), dict) else {}
    started = to_utc_iso(header.get("started_at") or nested.get("started_at"))
    finished = to_utc_iso(header.get("finished_at") or nested.get("finished_at"))
    return started, finished


def _fallback_time(run: OfflineRun, finished: str | None, started: str | None) -> str:
    """Record time for a file with no ``mtime``: the run's end, else the manifest's mtime."""
    if finished or started:
        return finished or started  # type: ignore[return-value]
    return iso_of_epoch(run.manifest_path.stat().st_mtime)


def _metadata(run: OfflineRun, root: Path, summary: dict[str, Any]) -> dict[str, Any]:
    h = run.header
    keep = {
        k: h[k]
        for k in (
            "host",
            "job",
            "partition",
            "status",
            "environment",
            "inputs",
            "outputs",
        )
        if k in h
    }
    try:
        manifest_ref = str(run.manifest_path.resolve().relative_to(root))
    except ValueError:
        manifest_ref = str(run.manifest_path.resolve())
    return {
        "clew_project_root": {
            "project_root": str(root),
            "project_root_source": "offline-ingest",
        },
        METADATA_KEY: {
            "schema": SCHEMA,
            "step": run.step,
            "reason": run.reason,
            "manifest": manifest_ref,
            "manifest_sha256": run.digest,
            "remote_project_root": h.get("project_root"),
            "code": run.code,
            "counts": run.counts(),
            "weak_inputs": summary["weak_inputs"],
            "non_provenance": summary["non_provenance"],
            "missing_inputs": summary["missing_inputs"],
            "header": {k: v for k, v in h.items() if k not in ("config", "code")},
            "external_files": summary["external_files"],
            "warnings": list(run.warnings),
            "ingested_at": local_stamp(),
            "ingested_on": socket.gethostname(),
            **keep,
        },
    }


def ingest_offline_run(
    manifest: str | Path,
    *,
    project_root: str | Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Record an offline run (``manifest.yaml`` + ``files.csv``) in the store.

    Parameters
    ----------
    manifest : str or Path
        ``manifest.yaml`` or its directory (see
        :mod:`scitex_clew._offline._manifest` for the format).
    project_root : str or Path, optional
        This host's project root, which the manifest's relative paths are
        resolved against (default: the project root Clew resolves here).
    dry_run : bool
        Check and summarise; write nothing.

    Returns
    -------
    dict
        ``session_id``, ``step``, ``exception_reason``, ``counts``,
        ``present_here`` / ``absent_here`` (declared files found / not found
        on this host), ``weak_inputs``, ``external_files``, ``warnings``,
        ``dry_run``.

    Raises
    ------
    OfflineManifestError
        The manifest or file list is malformed or inconsistent.
    """
    from .._db._paths import _find_project_root
    from .._db._paths import project_root as _project_root_cm

    run = read_offline_manifest(manifest)
    with _project_root_cm(project_root):
        root = _find_project_root().resolve()
    remote_root = run.header.get("project_root")
    started, finished = _times(run)
    fallback = _fallback_time(run, finished, started)

    rows = []
    present = external = 0
    for f in run.files:
        local, inside = _local_path(root, f.path, remote_root)
        exists = Path(local).exists()
        present += exists
        external += not inside
        rows.append((f, local, inside))

    code = run.code
    script_path = script_hash = None
    if code.get("script"):
        script_path, _ = _local_path(root, str(code["script"]), remote_root)
        script_hash = str(code.get("script_sha256") or "").lower() or None

    summary: dict[str, Any] = {
        "session_id": run.session_id,
        "step": run.step,
        "project_root": str(root),
        "exception_reason": run.exception_reason(),
        "script_path": script_path,
        "counts": run.counts(),
        "present_here": present,
        "absent_here": len(rows) - present,
        "weak_inputs": sum(1 for f in run.inputs if f.weak),
        "external_files": external,
        "non_provenance": dict(run.non_provenance),
        "missing_inputs": list(run.missing_inputs),
        "warnings": list(run.warnings),
        "dry_run": dry_run,
    }
    if dry_run:
        return summary

    from scitex_dev.store import ANY_REVISION

    from .._db import get_db

    db = get_db()
    host = str(run.header.get("host") or "") or None
    status = str(run.header.get("status") or "success").strip().lower()
    failed = status in _FAILED
    db.add_run(
        run.session_id,
        script_path=script_path or f"<offline:{run.step}>",
        script_hash=script_hash,
        metadata=_metadata(run, root, summary),
        provenance="exception",
        exception_reason=run.exception_reason(),
    )
    for f, local, inside in rows:
        db.add_file_hash(
            run.session_id,
            local,
            f.recorded_hash,
            f.kind,
            size_bytes=f.size,
            external=None
            if inside
            else {"via": None, "size": f.size, "mtime": f.mtime, "label": f.role},
            defer=True,
            recorded_at=f.mtime or fallback,
            host=host,
        )
    db._file_hashes.flush()
    db.finish_run(
        run.session_id,
        status="failed" if failed else "success",
        exit_code=1 if failed else 0,
    )
    # The run's own times, not the ingest time.
    begun, ended = stamp_of(started or fallback), stamp_of(finished or fallback)
    db._runs.put(
        {
            "session_id": run.session_id,
            "started_at": str(begun),
            "finished_at": str(ended),
        },
        expected_revision=ANY_REVISION,
    )
    files = [stamp_of(f.mtime or fallback) for f, _, _ in rows]
    clock = clock_record(begun, ended, *files)
    db.merge_run_metadata(run.session_id, {CLOCK_KEY: clock})
    return summary


def _has_metadata_key(run_info: dict, key: str) -> bool:
    meta = run_info.get("metadata")
    if isinstance(meta, dict):
        return key in meta
    return isinstance(meta, str) and f'"{key}"' in meta


def is_offline_run(run_info: dict | None) -> bool:
    """True for a run recorded by :func:`ingest_offline_run`."""
    if not run_info or run_info.get("provenance") != "exception":
        return False
    return _has_metadata_key(run_info, METADATA_KEY)


def files_may_be_elsewhere(run_info: dict | None) -> bool:
    """True when a run's declared files absent here stand as declared.

    Only for steps an author declared explicitly: an ingested offline run, or
    a recorded run declared with
    :func:`~scitex_clew._offline._declare.declare_exception`. A run merely
    marked ``exception`` keeps the strict rule (a missing file fails it).
    """
    from ._declare import DECLARED_KEY

    if not run_info or run_info.get("provenance") != "exception":
        return False
    return _has_metadata_key(run_info, METADATA_KEY) or _has_metadata_key(
        run_info, DECLARED_KEY
    )


__all__ = [
    "METADATA_KEY",
    "files_may_be_elsewhere",
    "ingest_offline_run",
    "is_offline_run",
]

# EOF
