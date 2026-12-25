#!/usr/bin/env python3
# Timestamp: "2026-02-01 (ywatanabe)"
# File: /home/ywatanabe/proj/scitex-python/src/scitex/clew/_chain/_types.py
"""Verification dataclasses and enumerations."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, List, Optional, Tuple

from .._core._deprecation import warn_renamed


class VerificationStatus(Enum):
    """Verification status for a run or file.

    SUSPECT is a specialization of MISMATCH for runs where every local file
    verifies on its own (hashes match the recorded values) but at least one
    UPSTREAM session that produced an input failed. The run itself is
    locally valid; the chain is not. Surfaces as a third colour
    ("upstream-failed-but-locally-valid", typically orange) so the DAG view
    can distinguish a locally-broken run from a chain-broken-only run.

    Callers that want the legacy 2-state colouring (treat upstream-only
    failures the same as local failures) opt back in via the
    ``collapse_suspect`` knob on the helpers that emit this enum — the
    default emits SUSPECT.

    FAILED marks a run whose recorded execution status is ``failed`` /
    ``error``: whatever files it left behind are not evidence, so it is never
    VERIFIED regardless of how its file hashes compare. Downstream consumers
    of a FAILED run's outputs are SUSPECT.
    """

    VERIFIED = "verified"
    MISMATCH = "mismatch"
    SUSPECT = "suspect"
    FAILED = "failed"
    MISSING = "missing"
    UNKNOWN = "unknown"


class VerificationLevel(Enum):
    """Level of verification performed.

    L1: CACHE     — Compare stored hashes vs current files (local only)
    L2: RERUN     — Re-execute pipeline and compare (local only)
    L3: REGISTERED — L2 + hash registered in Clew Registry with timestamp (scitex.ai)
    """

    CACHE = "cache"  # L1: Hash comparison only (fast)
    RERUN = "rerun"  # L2: Full re-execution (thorough)
    REGISTERED = "registered"  # L3: Registered with server-side timestamp


@dataclass
class FileVerification:
    """Verification result for a single file."""

    path: str
    role: str
    expected_hash: str
    current_hash: str | None
    status: VerificationStatus
    frozen: bool = False
    """True when verification trusted the recorded hash without re-reading the file.

    A frozen FileVerification counts as passing for chain purposes (it does not
    block the run) but is NEVER conflated with a fully hash-verified result —
    the flag propagates to CLI output and Mermaid nodes so the trust is always
    explicit and visible.
    """
    external: bool = False
    """True for an input read from OUTSIDE the project root (a shared dataset,
    a sibling project's output, an in-project symlink to elsewhere). It is
    hash-checked like any input; when absent it is reported as a MISSING
    external input — a dependency this machine lacks, never a silent pass."""
    link: bool = False
    """True for a SYMLINK the run went through to reach a recorded file (#192):
    ``path`` is the link, the hashes are ``symlink-><resolved target>``; it
    verifies when the link still exists and resolves to the recorded target."""
    declared: bool = False
    """True for a file of an OFFLINE run (:mod:`scitex_clew._offline`) that is
    not on this host: its recorded hash stands as the run's author declared
    it, unchecked here. It passes only because the run is itself an
    ``exception`` node, so a claim resting on it never reads ``verified``."""
    withheld: bool = False
    """True for an input declared WITHHELD whose real content is not here
    (absent, or a redacted stand-in): declared, and the run reads as an
    ``exception`` with the withheld reason."""

    @property
    def is_verified(self) -> bool:
        return self.status == VerificationStatus.VERIFIED

    @property
    def weak(self) -> bool:
        """True when the file is identified by its size only (no sha256)."""
        from .._hash import is_weak_hash

        return is_weak_hash(self.expected_hash)


@dataclass
class RunVerification:
    """Verification result for a session run."""

    session_id: str
    script_path: str | None
    status: VerificationStatus
    files: list[FileVerification]
    combined_hash_expected: str | None
    combined_hash_current: str | None
    level: VerificationLevel = VerificationLevel.CACHE
    provenance: str = "tracked"
    exception_reason: str | None = None
    #: Why a re-execution did not take place or did not end well (else None).
    reason: str | None = None

    @property
    def is_verified(self) -> bool:
        return self.status == VerificationStatus.VERIFIED

    @property
    def is_verified_from_scratch(self) -> bool:
        return self.is_verified and self.level == VerificationLevel.RERUN

    @property
    def inputs(self) -> list[FileVerification]:
        return [f for f in self.files if f.role == "input"]

    @property
    def outputs(self) -> list[FileVerification]:
        return [f for f in self.files if f.role == "output"]

    @property
    def mismatched_files(self) -> list[FileVerification]:
        return [f for f in self.files if f.status == VerificationStatus.MISMATCH]

    @property
    def missing_files(self) -> list[FileVerification]:
        return [f for f in self.files if f.status == VerificationStatus.MISSING]

    @property
    def declared_files(self) -> list[FileVerification]:
        """Offline-run files absent here, taken as declared (see FileVerification)."""
        return [f for f in self.files if f.declared]

    @property
    def weak_files(self) -> list[FileVerification]:
        """Files checked by size only (no sha256 was recorded)."""
        return [f for f in self.files if f.weak]

    @property
    def missing_external_files(self) -> list[FileVerification]:
        """External inputs absent on this machine (see FileVerification)."""
        return [f for f in self.missing_files if f.external]


def exception_nodes(runs) -> list[dict]:
    """The hand-declared (``exception``) runs among ``runs``, for reporting.

    Each: ``session_id``, ``script_path``, ``reason``, ``declared_files``
    (files absent here, taken as declared) and ``weak_files`` (checked by size
    only).
    """
    return [
        {
            "session_id": r.session_id,
            "script_path": r.script_path,
            "reason": r.exception_reason or "no reason given",
            "declared_files": len(r.declared_files),
            "weak_files": len(r.weak_files),
        }
        for r in runs
        if r.provenance == "exception"
    ]


def missing_external_paths(runs) -> list[str]:
    """Sorted paths of external inputs missing in any of ``runs``."""
    return sorted({f.path for r in runs for f in r.missing_external_files})


def only_external_missing(runs) -> bool:
    """True when the ONLY failures in ``runs`` are missing external inputs.

    Such a lineage is not stale — nothing recorded changed; the machine
    lacks data that lives outside the project. A failed run, a changed file
    or a missing in-project file makes this False.
    """
    found = False
    for r in runs:
        if r.status == VerificationStatus.FAILED:
            return False
        for f in r.files:
            if f.is_verified:
                continue
            if f.external and f.status == VerificationStatus.MISSING:
                found = True
                continue
            return False
    return found


def changed_files(runs, root: Path | None) -> list[dict]:
    """The files of ``runs`` that differ from their record, each once.

    Each: ``path``, ``role`` and ``change`` (``changed`` or ``missing``). A path is
    given relative to ``root``; of a file elsewhere only the name, because the
    answer may be shown to someone who should not see the folders of this machine.
    """
    found: dict[str, dict] = {}
    for run in runs:
        for files, change in (
            (run.mismatched_files, "changed"),
            (run.missing_files, "missing"),
        ):
            for file in files:
                path = Path(file.path)
                inside = root is not None and path.is_relative_to(root)
                found.setdefault(
                    file.path,
                    {
                        "path": path.relative_to(root).as_posix() if inside else path.name,
                        "role": file.role,
                        "change": change,
                    },
                )
    return sorted(found.values(), key=lambda f: (f["path"], f["change"]))


@dataclass
class ChainVerification:
    """Verification result for a dependency chain."""

    target_file: str
    runs: list[RunVerification]
    status: VerificationStatus
    #: The pruned graph the chain was verified over (``minimal=True``);
    #: ``None`` for the run-level closure.
    pruned: Any = None
    #: Sentences: where the order of the runs is a guess, not known.
    order_notes: list[str] = field(default_factory=list)

    @property
    def slice(self) -> Any:
        """Deprecated alias of :attr:`pruned` (renamed in 0.40.0)."""
        warn_renamed("ChainVerification.slice", "ChainVerification.pruned")
        return self.pruned

    @property
    def is_verified(self) -> bool:
        return self.status == VerificationStatus.VERIFIED

    @property
    def failed_runs(self) -> list[RunVerification]:
        return [r for r in self.runs if not r.is_verified]


@dataclass
class DAGVerification:
    """Verification result for a multi-target DAG."""

    target_files: list[str]
    runs: list[RunVerification]
    edges: list[tuple[str, str]]  # (parent_sid, child_sid)
    status: VerificationStatus
    topological_order: list[str]
    #: The pruned graph the DAG was verified over (``minimal=True``).
    pruned: Any = None
    #: ``{older session: later session}`` of the runs a whole-project check
    #: left out (see :mod:`._superseded`).
    superseded: dict[str, str] = field(default_factory=dict)
    #: Sentences: where the order of the runs is a guess, not known.
    order_notes: list[str] = field(default_factory=list)

    @property
    def slice(self) -> Any:
        """Deprecated alias of :attr:`pruned` (renamed in 0.40.0)."""
        warn_renamed("DAGVerification.slice", "DAGVerification.pruned")
        return self.pruned

    @property
    def is_verified(self) -> bool:
        return self.status == VerificationStatus.VERIFIED

    @property
    def failed_runs(self) -> list[RunVerification]:
        return [r for r in self.runs if not r.is_verified]


# EOF
