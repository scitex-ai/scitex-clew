#!/usr/bin/env python3
# Timestamp: "2026-02-01 (ywatanabe)"
# File: /home/ywatanabe/proj/scitex-python/src/scitex/verify/_tracker.py
"""Session tracker for automatic verification."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from ._core._times import local_stamp
from ._db import get_db
from ._journal._lifecycle import install_signal_handlers, open_journal
from ._db._file_hashes import _stat_size
from ._hash import combine_hashes, hash_code, hash_file
from ._tracker_batch import _MAX_UNBOUND, _captured_hash, _flush_pending
from ._tracker_batch import _explicit_external, warn_external_inputs
from ._tracker_batch import explicit_links, note_links, write_links
from ._tracker_batch import record_hashed_inputs as _record_hashed_inputs
from ._tracker_batch import relocate as _relocate
from ._git._record import record_run_files, start_git_record


class SessionTracker:
    """
    Track inputs/outputs during a session for verification.

    Automatically records file hashes when files are loaded or saved
    through stx.io, and stores them in the verification database.

    Examples
    --------
    >>> tracker = SessionTracker("2025Y-11M-18D-09h12m03s_HmH5")
    >>> tracker.record_input("data.csv")
    >>> tracker.record_output("result.png")
    >>> tracker.finalize()
    """

    def __init__(
        self,
        session_id: str,
        script_path: str | None = None,
        parent_session: str | None = None,
        metadata: dict[str, Any] | None = None,
        db=None,
    ):
        """
        Initialize a session tracker.

        Parameters
        ----------
        session_id : str
            Unique session identifier
        script_path : str, optional
            Path to the script being run
        parent_session : str, optional
            Parent session ID for chain tracking
        metadata : dict, optional
            Additional metadata (e.g. notebook_path, cell_index)
        db : VerificationDB, optional
            Database instance to use.  Defaults to the global DB instance.
        """
        self.session_id = session_id
        self.script_path = script_path
        self._parent_session = parent_session

        self._inputs: dict[str, str] = {}
        #: resolved path -> ``external`` payload of inputs read from OUTSIDE
        #: the project root (see :mod:`scitex_clew._capture._external`).
        self._external: dict[str, dict] = {}
        self._outputs: dict[str, str] = {}
        #: link path -> in-project symlink traversed to a recorded file (#192).
        self._links: dict[str, dict] = {}
        # path -> (hash, declared derived_from) of outputs recorded WITH a
        # declaration, so a same-bytes re-record cannot erase it.
        self._declared: dict[str, tuple[str, list[str]]] = {}
        #: program -> files declared as read by it (record_input(read_by=...)).
        self._child_inputs: dict[str, set[str]] = {}
        self._script_hash: str | None = None
        #: path -> (hash, recorded_at) of inputs whose producer is bound at
        #: the next flush (one lookup for all; see flush_pending).
        self._unbound: dict[str, tuple[str, str]] = {}
        self._finalized = False
        #: The process that owns this run (a forked child never closes it).
        self._pid = os.getpid()
        self._parent_sessions: set = set()
        if parent_session:
            self._parent_sessions.add(parent_session)

        self._db = db if db is not None else get_db()

        # Compute script hash if provided
        if script_path and Path(script_path).exists():
            # a notebook's identity is its code cells (scitex_clew._chain._notebook)
            self._script_hash = hash_code(script_path)

        # Record WHICH project root (and which rule chose it) this run's
        # store scope resolved from — the session's, an explicit one, or
        # the standalone detection (see scitex_clew._core._project_root).
        from ._db._paths import project_root_info

        metadata = {**(metadata or {}), "clew_project_root": project_root_info()}
        # The git version of the project at the run's start (None outside
        # git); per-file commits are added at finalize (scitex_clew._git).
        self._git = start_git_record(metadata, script_path)

        # The journal exists BEFORE the run record, so a run marked
        # ``running`` always has one: every row queued from here on survives
        # a kill (see scitex_clew._journal).
        self._journal = open_journal(self)

        # Register run in database
        self._db.add_run(
            session_id=session_id,
            script_path=script_path or "",
            script_hash=self._script_hash,
            parent_session=parent_session,
            metadata=metadata,
        )
        install_signal_handlers()
        _recover_dead_sessions()

    @property
    def parent_session(self) -> str | None:
        """The run's primary parent (explicit, else its first bound producer).

        Producers are bound when queued inputs are flushed; reading this
        flushes first, so it answers exactly as an immediate binding would.
        """
        if self._unbound:
            self.flush_pending()
        return self._parent_session

    @parent_session.setter
    def parent_session(self, value: str | None) -> None:
        self._parent_session = value

    def record_input(
        self,
        path: str | Path,
        track: bool = True,
        read_by: str | None = None,
    ) -> str | None:
        """
        Record a file as an input.

        Parameters
        ----------
        path : str or Path
            Path to the input file
        track : bool, optional
            Whether to track this file (default: True)
        read_by : str, optional
            The program this run starts that reads the file, as ``clew
            verify`` names it (``"tail"``, ``"multiprocessing"``). clew cannot
            see a child process's reads; declaring every file it reads
            settles ``CHILD_PROCESS_UNRECORDED`` for that program in this
            run. The declaration is kept in the run's
            ``metadata["capture"]["child_processes"]``.

        Returns
        -------
        str or None
            Hash of the file, or None if not tracked
        """
        if not track or self._finalized:
            return None

        path = Path(path)
        if not path.exists():
            return None

        path_str = str(path.resolve())
        self.note_links(explicit_links(path, path_str))
        if read_by:
            self._child_inputs.setdefault(str(read_by), set()).add(path_str)
        if path_str not in self._inputs:
            # The open() capture may have hashed these very bytes a moment ago
            # (stx.io.load opens the file): reuse that, never hash twice.
            file_hash = _captured_hash(path_str) or hash_file(path)
            self._inputs[path_str] = file_hash
            external = _explicit_external(path)
            if external is not None:
                self._external[path_str] = external
            recorded_at = local_stamp()
            # Queued, not committed: the session's rows reach the store in one
            # transaction (scitex_clew._db._deferred), not one commit per file.
            self._db.add_file_hash(
                session_id=self.session_id,
                file_path=path_str,
                hash_value=file_hash,
                role="input",
                size_bytes=_stat_size(path_str),
                external=external,
                defer=True,
                recorded_at=recorded_at,
                journal=self._journal,
            )
            # Its producer (the run that recorded THESE bytes before this
            # load) is bound at the next flush, all inputs in one lookup.
            self._unbound[path_str] = (file_hash, recorded_at)
            if len(self._unbound) >= _MAX_UNBOUND:
                self.flush_pending()

        return self._inputs[path_str]

    #: Bind queued inputs to their producers and write the queued rows.
    flush_pending = _flush_pending

    #: Bulk counterpart of :meth:`record_input` for pre-hashed paths.
    record_hashed_inputs = _record_hashed_inputs
    #: Apply a session manager's run-dir move (``relocations``) to the record.
    relocate = _relocate
    #: Remember in-project symlinks traversed to recorded files (#192).
    note_links = note_links
    #: Add each recorded file's last commit + state to the run's git record.
    _record_git_files = record_run_files

    def record_output(
        self,
        path: str | Path,
        track: bool = True,
        derived_from: list[str | Path] | None = None,
    ) -> str | None:
        """
        Record a file as an output.

        Parameters
        ----------
        path : str or Path
            Path to the output file
        track : bool, optional
            Whether to track this file (default: True)
        derived_from : list of str or Path, optional
            The files this output was computed from (inputs of this run, or
            earlier outputs of it). Declaring it lets the level-2 minimal
            pruned graph (:func:`scitex_clew.prune`) drop this run's other inputs
            from the output's back-trace. ``None`` = undeclared (the pruned graph
            keeps every input of the run). An empty list declares "derived
            from no file".

            Recording the SAME bytes of the same path again in this run
            (e.g. a figure tool records its image, then the ``stx.io.save``
            that called it fires its hook for the same file) never erases a
            declaration: an undeclared re-record keeps it and a second
            declaration is unioned with it. New bytes replace it.

        Returns
        -------
        str or None
            Hash of the file, or None if not tracked
        """
        if not track or self._finalized:
            return None

        path = Path(path)
        if not path.exists():
            return None

        path_str = str(path.resolve())
        file_hash = hash_file(path)
        self._outputs[path_str] = file_hash
        self.note_links(explicit_links(path, path_str))
        declared = (
            None
            if derived_from is None
            else [str(Path(p).resolve()) for p in derived_from]
        )
        declared = self._merge_declaration(path_str, file_hash, declared)
        self._db.add_file_hash(
            session_id=self.session_id,
            file_path=path_str,
            hash_value=file_hash,
            role="output",
            size_bytes=_stat_size(path_str),
            derived_from=declared,
            defer=True,
            journal=self._journal,
        )

        return file_hash

    def _merge_declaration(
        self, path_str: str, file_hash: str, declared: list[str] | None
    ) -> list[str] | None:
        """Combine ``declared`` with an earlier declaration of the same bytes."""
        previous = self._declared.get(path_str)
        if previous is not None and previous[0] == file_hash:
            if declared is None:
                return list(previous[1])
            declared = previous[1] + [p for p in declared if p not in previous[1]]
        if declared is None:
            self._declared.pop(path_str, None)
        else:
            self._declared[path_str] = (file_hash, list(declared))
        return declared

    def record_inputs(
        self,
        paths: list[str | Path],
        track: bool = True,
    ) -> dict[str, str]:
        """Record multiple input files."""
        result = {}
        for path in paths:
            h = self.record_input(path, track=track)
            if h:
                result[str(path)] = h
        return result

    def record_outputs(
        self,
        paths: list[str | Path],
        track: bool = True,
    ) -> dict[str, str]:
        """Record multiple output files."""
        result = {}
        for path in paths:
            h = self.record_output(path, track=track)
            if h:
                result[str(path)] = h
        return result

    @property
    def inputs(self) -> dict[str, str]:
        """Get all recorded inputs."""
        return self._inputs.copy()

    @property
    def outputs(self) -> dict[str, str]:
        """Get all recorded outputs."""
        return self._outputs.copy()

    @property
    def combined_hash(self) -> str:
        """Get combined hash of all inputs, script, and outputs."""
        all_hashes = {}
        all_hashes.update({f"input:{k}": v for k, v in self._inputs.items()})
        if self._script_hash:
            all_hashes["script"] = self._script_hash
        all_hashes.update({f"output:{k}": v for k, v in self._outputs.items()})
        return combine_hashes(all_hashes)

    def finalize(
        self,
        status: str = "success",
        exit_code: int = 0,
    ) -> dict[str, Any]:
        """
        Finalize the session tracking.

        Parameters
        ----------
        status : str, optional
            Final status (success, failed, error)
        exit_code : int, optional
            Exit code of the script

        Returns
        -------
        dict
            Summary of the tracked session
        """
        if self._finalized:
            return self.summary()

        # Every queued row is durable before the run is marked finished.
        self.flush_pending()
        combined = self.combined_hash
        warn_external_inputs(self.session_id, self._external)
        write_links(self)
        self._record_git_files()

        self._db.finish_run(
            session_id=self.session_id,
            status=status,
            exit_code=exit_code,
            combined_hash=combined,
        )

        self._finalized = True
        # The store now holds the whole run: the journal has done its job.
        if self._journal is not None:
            self._journal.close(delete=True)
            self._journal = None

        return self.summary()

    def summary(self) -> dict[str, Any]:
        """Get summary of tracked files."""
        return {
            "session_id": self.session_id,
            "script_path": self.script_path,
            "script_hash": self._script_hash,
            "parent_session": self.parent_session,
            "inputs": self._inputs,
            "outputs": self._outputs,
            "combined_hash": self.combined_hash,
            "finalized": self._finalized,
        }


def _recover_dead_sessions() -> None:
    """Replay journals of processes that died with a session open (warned)."""
    from ._journal._recover import recover_journals

    try:
        recover_journals()
    except Exception as exc:  # noqa: BLE001 - must never block a new session
        from ._core import getLogger

        getLogger(__name__).warning(
            "clew: could not recover the journals of killed sessions (%s: %s)",
            type(exc).__name__,
            exc,
        )


# Global tracker for current session
_CURRENT_TRACKER: SessionTracker | None = None


def get_tracker() -> SessionTracker | None:
    """Get the current session tracker."""
    return _CURRENT_TRACKER


def set_tracker(tracker: SessionTracker | None) -> None:
    """Set the current session tracker."""
    global _CURRENT_TRACKER
    _CURRENT_TRACKER = tracker


def start_tracking(
    session_id: str,
    script_path: str | None = None,
    parent_session: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> SessionTracker:
    """
    Start tracking a new session.

    Parameters
    ----------
    session_id : str
        Unique session identifier
    script_path : str, optional
        Path to the script being run
    parent_session : str, optional
        Parent session ID for chain tracking
    metadata : dict, optional
        Additional metadata (e.g. notebook_path, cell_index)

    Returns
    -------
    SessionTracker
        The new tracker instance
    """
    tracker = SessionTracker(
        session_id=session_id,
        script_path=script_path,
        parent_session=parent_session,
        metadata=metadata,
    )
    set_tracker(tracker)
    return tracker


def stop_tracking(
    status: str = "success",
    exit_code: int = 0,
) -> dict[str, Any] | None:
    """
    Stop tracking the current session.

    Parameters
    ----------
    status : str, optional
        Final status
    exit_code : int, optional
        Exit code

    Returns
    -------
    dict or None
        Summary of the tracked session, or None if no tracker
    """
    tracker = get_tracker()
    if tracker is None:
        return None

    result = tracker.finalize(status=status, exit_code=exit_code)
    set_tracker(None)
    return result


# Module-level conveniences live with the other tracker helpers; re-exported
# here because ``clew.record_input`` / ``record_output`` resolve to this module.
from ._tracker_batch import record_input, record_output  # noqa: E402, F401
from ._tracker_batch import session  # noqa: E402, F401


# EOF
