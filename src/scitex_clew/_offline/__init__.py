#!/usr/bin/env python3
"""Offline runs: steps computed where no Clew store was reachable.

A run on an HPC cluster or another machine is described there by a manifest
(:func:`write_offline_manifest`, or written by the job itself), copied to the
project, and ingested as a run node marked ``exception`` with its declared
reason (:func:`ingest_offline_run`). Downstream local sessions that read its
outputs link to it by content hash, and their claims verify as ``exception``
— the lowest passing level — instead of ``verified``.
"""

from ._declare import DECLARED_KEY, declare_exception
from ._ingest import (
    METADATA_KEY,
    files_may_be_elsewhere,
    ingest_offline_run,
    is_offline_run,
)
from ._manifest import (
    STAT_HASH_PREFIX,
    OfflineFile,
    OfflineManifestError,
    OfflineRun,
    read_offline_manifest,
)
from ._withheld import WITHHELD_KEY, declare_withheld
from ._write import write_offline_manifest

__all__ = [
    "DECLARED_KEY",
    "METADATA_KEY",
    "STAT_HASH_PREFIX",
    "WITHHELD_KEY",
    "OfflineFile",
    "OfflineManifestError",
    "OfflineRun",
    "declare_exception",
    "declare_withheld",
    "files_may_be_elsewhere",
    "ingest_offline_run",
    "is_offline_run",
    "read_offline_manifest",
    "write_offline_manifest",
]

# EOF
