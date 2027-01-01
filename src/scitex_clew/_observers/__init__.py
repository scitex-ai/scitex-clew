#!/usr/bin/env python3
"""Lifecycle hook observers (SOC R6).

scitex-clew is the observer; it owns the hooks that other packages fire
into so the umbrella package never has to wire them:

* **io hooks** (``on_io_save`` / ``on_io_load``) — self-registered with
  scitex-io; exception-safe (they MUST NOT raise).
* **session hooks** (``on_session_start`` / ``on_session_close``) — invoked
  by ``@scitex.session`` to open/finalize a tracked run; see
  :mod:`scitex_clew._observers._session`.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path
from threading import Lock
from typing import Any, Dict

from scitex_clew._core import getLogger

from ._session import on_session_close, on_session_start
from ._store_down import is_store_down, say_store_down

logger = getLogger(__name__)

# Idempotency guards for peer-hook registration. The import-time bootstrap AND
# the entry-point activation path may both invoke register_with_*; keying on the
# peer module's ``id()`` registers exactly ONCE per distinct peer instance — so
# repeat calls against the same instance are no-ops (no double-firing), while a
# genuine two-instance module split still registers each instance that fires.
_registered_io_ids: set = set()
_io_registration_lock = Lock()
_registered_session_ids: set = set()


#: Monotonic time before which the io hooks skip the store entirely.
#: Set when opening the store fails: an unreachable, locked or unprovisioned
#: store fails the same way on every save, and each attempt can cost a full
#: connect/lock timeout. The hooks must never block the save they observe, so
#: after one failure they fail OPEN (no provenance, one WARNING) until the
#: retry window passes.
_store_unavailable_until = 0.0

#: Why the store last failed to open (labels provenance-gap records).
_store_last_error = ""

#: Env var: seconds the io hooks skip the store after it failed to open.
STORE_RETRY_ENV = "SCITEX_CLEW_STORE_RETRY_SECONDS"
_DEFAULT_STORE_RETRY_SECONDS = 300.0


def _store_retry_seconds() -> float:
    raw = os.environ.get(STORE_RETRY_ENV, "").strip()
    try:
        return max(0.0, float(raw)) if raw else _DEFAULT_STORE_RETRY_SECONDS
    except ValueError:
        return _DEFAULT_STORE_RETRY_SECONDS


def _store_circuit_open() -> bool:
    return time.monotonic() < _store_unavailable_until


def _store_ready(phase: str, path: Any) -> bool:
    """Open the store for an io hook, or fail open (never raises, never retries hot).

    Returns False -- and the hook records nothing -- while the circuit is
    open, or when opening the store fails now (which opens the circuit for
    :data:`STORE_RETRY_ENV` seconds and records ONE loud failure).
    """
    global _store_unavailable_until, _store_last_error
    if _store_circuit_open():
        return False
    try:
        from scitex_clew._db import get_db
        from scitex_clew._db._open_budget import store_open_timeout_s

        # Inside stx.io.save/load: a short setup deadline, then fail open.
        get_db(open_timeout=store_open_timeout_s())
        return True
    except Exception as e:
        _store_unavailable_until = time.monotonic() + _store_retry_seconds()
        _store_last_error = f"{type(e).__name__}: {e}"
        _record_io_failure(phase, path, e)
        return False


#: ``(session_id, phase, error)`` already warned. An unreachable or
#: unprovisioned store fails identically on every save/load, so one WARNING
#: per distinct reason (per session) names it without flooding the log.
_warned_io_failures: set = set()


def _active_session_id() -> str | None:
    """The live tracker's session id, or None (never raises)."""
    try:
        from scitex_clew._tracker import get_tracker

        tracker = get_tracker()
    except Exception:  # noqa: BLE001 - only used to label a failure record
        return None
    return getattr(tracker, "session_id", None) if tracker is not None else None


def _record_io_failure(phase: str, path: Any, exc: BaseException) -> None:
    """Make an io-hook failure LOUD: ``path``'s provenance was NOT recorded.

    These hooks must not raise (a provenance failure must never break the
    user's save), which is exactly why the failure cannot be a DEBUG line: a
    store that refuses every write (unreachable host, ``StoreProvisionError``
    under managed roles, …) would otherwise leave the run looking complete.
    Same policy as the session hooks (:mod:`._session`): WARNING with the
    reason, appended to :data:`HOOK_FAILURES`, and attached to the run's
    ``metadata["hook_failures"]`` when a session is active.
    """
    from ._session import HOOK_FAILURES

    session_id = _active_session_id()
    error = f"{type(exc).__name__}: {exc}"
    key = (session_id or "", phase, error)
    if key in _warned_io_failures:
        return
    _warned_io_failures.add(key)
    failure = {
        "phase": phase,
        "session_id": session_id or "",
        "path": str(path),
        "error": error,
    }
    HOOK_FAILURES.append(failure)
    if is_store_down(exc):
        say_store_down(exc, path)
        return
    logger.warning(
        "clew: %s hook failed for %s (%s) — its provenance was NOT recorded%s",
        phase,
        path,
        error,
        f"; session {session_id} is INCOMPLETE" if session_id else "",
    )
    if session_id and not _store_circuit_open():
        try:
            from scitex_clew._db import get_db

            get_db().merge_run_metadata(session_id, {"hook_failures": [failure]})
        except Exception as record_exc:  # noqa: BLE001 - the warning above fired
            logger.warning(
                "clew: could not attach the %s failure to run %s (%s)",
                phase,
                session_id,
                record_exc,
            )


def _recording_enabled() -> bool:
    """``SCITEX_CLEW_CAPTURE`` gate (see :func:`scitex_clew._capture.recording_enabled`)."""
    from scitex_clew._capture import recording_enabled, warn_recording_off

    if recording_enabled():
        return True
    warn_recording_off()
    return False


def on_io_save(path: Path, obj: Any, kwargs: dict[str, Any]) -> None:
    """Post-save hook fired by scitex-io after a successful save.

    Ensures the clew DB exists and, if a session tracker is active,
    records the saved file as an output of the current session.

    Parameters
    ----------
    path : Path
        Path that was just saved.
    obj : Any
        The saved object. Inspected for the citation-artifact schema marker so
        scitex-scholar can populate the citation ledger by saving a
        ``citation_status.json`` via ``stx.io`` — no scholar→clew import (the
        decoupled seam; see :mod:`scitex_clew._citation._ingest`).
    kwargs : dict
        Original kwargs passed to ``scitex_io.save``. We honour
        ``track`` (default True) for parity with the umbrella shim.
    """
    if not _recording_enabled():
        return
    if not _store_ready("io-save", path):
        # Fail open (the save already succeeded), but never silently: the
        # durable gap ledger makes verify report claims on this exact
        # content as UNVERIFIED until a recorded save resolves it.
        _record_gap_quietly(path)
        return

    # Citation-artifact ingestion (the scholar↔clew decoupled seam). Runs
    # BEFORE the track/session gate: citations are a manuscript-level ledger,
    # not session-scoped, so a saved citation_status.json is ingested whether or
    # not a tracker is active or ``track`` was requested.
    try:
        from scitex_clew._citation._ingest import ingest_citations_artifact

        ingest_citations_artifact(obj)
    except Exception as e:
        _record_io_failure("io-save-citations", path, e)

    track = bool(kwargs.get("track", True)) if isinstance(kwargs, dict) else True
    if not track:
        return

    try:
        from scitex_clew._tracker import get_tracker

        tracker = get_tracker()
    except Exception as e:
        _record_io_failure("io-save", path, e)
        return

    if tracker is None:
        # No active session at save time -> nothing to attach the file_hash to.
        # Log it (not a silent bail): a save firing here with no tracker is
        # either a legitimate out-of-session save OR the symptom of a tracker
        # not being live across session-start->save. DEBUG, because out-of-
        # session saves are normal and WARNING would cry wolf on every one.
        logger.debug(
            "clew: on_io_save fired for %s but no active session tracker — "
            "provenance NOT recorded (out-of-session save, or tracker not live)",
            path,
        )
        return

    # Level-2 minimal-pruned-graph hook: ``stx.io.save(obj, path, derived_from=[...])``
    # declares which files this output was computed from. (scitex-io must
    # strip the kwarg before dispatching to the format saver.)
    derived_from = kwargs.get("derived_from") if isinstance(kwargs, dict) else None
    try:
        tracker.record_output(path, track=track, derived_from=derived_from)
    except Exception as e:
        _record_io_failure("io-save", path, e)
        _record_gap_quietly(path)
        return
    try:
        from ._gaps import resolve_gap

        resolve_gap(path)
    except Exception as e:  # noqa: BLE001 - the ledger must never break a save
        logger.warning(
            "clew: could not resolve the provenance gap for %s (%s)", path, e
        )


def _record_gap_quietly(path: Any) -> None:
    """Append ``path`` to the provenance-gap ledger; never raises."""
    try:
        from ._gaps import record_gap

        record_gap(path, _store_last_error or "store unavailable", _active_session_id())
    except Exception as e:  # noqa: BLE001 - the ledger must never break a save
        logger.warning(
            "clew: could not record the provenance gap for %s (%s) -- "
            "claims on it may need a re-save before they verify",
            path,
            e,
        )


def on_io_load(path: Path, result: Any) -> None:
    """Post-load hook fired by scitex-io after a successful load.

    Ensures the clew DB exists and, if a session tracker is active,
    records the loaded file as an input of the current session.

    Parameters
    ----------
    path : Path
        Path that was just loaded.
    result : Any
        The loaded object (unused).
    """
    if not _recording_enabled():
        return
    if not _store_ready("io-load", path):
        return  # fail open: the load already succeeded; see _store_ready

    try:
        from scitex_clew._tracker import get_tracker

        tracker = get_tracker()
    except Exception as e:
        _record_io_failure("io-load", path, e)
        return

    if tracker is None:
        return

    try:
        tracker.record_input(path, track=True)
    except Exception as e:
        _record_io_failure("io-load", path, e)


_warned_peers: set = set()


def _peer_version(peer_name: str) -> str:
    """Best-effort installed version of a peer package (for the skew hint)."""
    try:
        from importlib.metadata import version

        return version(peer_name.replace("_", "-"))
    except Exception:  # pragma: no cover - version lookup is best-effort
        return "unknown"


def bootstrap_register(register: Callable[[], bool], peer_name: str) -> bool:
    """Invoke a peer-registration callable, surfacing failures (never raises).

    Wraps a zero-arg ``register_with_scitex_*`` call so a silent registration
    failure stops hiding: logs a WARNING — ONCE per peer per process — if
    ``register`` raised or returned ``False``, naming the peer's version as a
    skew hint. It means clew's auto-provenance hooks will not fire for
    ``peer_name`` (which does NOT affect keygen/sign/verify — those are pure
    crypto on the manifest). Returns the result. Used by the import-time
    bootstrap AND the entry-point activation path.
    """
    try:
        ok = register()
    except Exception as exc:  # a broken registrar must never break import
        if peer_name not in _warned_peers:
            _warned_peers.add(peer_name)
            logger.warning(
                "clew observer registration with %s failed (%s: %s) — "
                "auto-provenance hooks will not fire (does not affect "
                "keygen/sign/verify)",
                peer_name,
                type(exc).__name__,
                exc,
            )
        return False
    if not ok:
        if peer_name not in _warned_peers:
            _warned_peers.add(peer_name)
            logger.warning(
                "clew observer registration with %s (v%s) returned False "
                "(peer hook-API unavailable or version skew) — auto-provenance "
                "hooks will not fire (does not affect keygen/sign/verify)",
                peer_name,
                _peer_version(peer_name),
            )
    return bool(ok)


def register_with_scitex_io() -> bool:
    """Register clew's hooks with scitex-io if it is importable.

    Returns
    -------
    bool
        True if both hooks were registered. False if scitex-io is not
        installed or its hook API is unavailable. Never raises.
    """
    try:
        import scitex_io
    except Exception as e:
        logger.debug(
            "clew: scitex_io not importable, skipping hook registration: %s", e
        )
        return False

    io_id = id(scitex_io)
    try:
        with _io_registration_lock:
            if io_id in _registered_io_ids:
                return True
            scitex_io.register_post_save_hook(on_io_save)
            scitex_io.register_post_load_hook(on_io_load)
            _registered_io_ids.add(io_id)
        # Diagnostic (module-identity): logs WHICH scitex_io instance clew
        # registered against, so a "registered True but hooks never fire"
        # symptom (a distinct scitex_io module firing a different hook list)
        # is visible by comparing this id with the firing instance's.
        logger.debug(
            "clew registered io hooks against scitex_io id=%s file=%s",
            io_id,
            getattr(scitex_io, "__file__", "?"),
        )
        return True
    except Exception as e:
        logger.debug("clew: failed to register hooks with scitex_io: %s", e)
        return False


def register_with_scitex_session() -> bool:
    """Register clew's session hooks with scitex-session's registry if available.

    Mirrors :func:`register_with_scitex_io`: scitex-session OWNS the lifecycle
    hook registry (``register_session_start_hook`` / ``register_session_close_hook``)
    and clew SUBSCRIBES — scitex-session never imports clew, so the seam is
    acyclic. Guarded so an OLD scitex-session without the registry API is a
    silent no-op (same contract as the fallback-import path on the session
    side). Never raises.

    scitex-session fires hooks POSITIONALLY — ``start(session_id, script_path,
    metadata)`` / ``close(status, exit_code)`` — whereas clew's public
    :func:`~scitex_clew.on_session_start` positional order is
    ``(session_id, script_path, parent_session, verbose, metadata)``. So we
    register keyword-mapping ADAPTERS (not the raw callables); a positional
    ``metadata`` never lands in ``parent_session``, and the public hooks stay
    unchanged.

    Returns
    -------
    bool
        True if both hooks were registered. False if scitex-session is not
        installed or its registry API is unavailable.
    """
    try:
        import scitex_session
    except Exception as e:
        logger.debug(
            "clew: scitex_session not importable, skipping session hooks: %s", e
        )
        return False

    reg_start = getattr(scitex_session, "register_session_start_hook", None)
    reg_close = getattr(scitex_session, "register_session_close_hook", None)
    if reg_start is None or reg_close is None:
        logger.debug("clew: scitex_session has no lifecycle-hook registry; skipping")
        return False

    if id(scitex_session) in _registered_session_ids:
        return True  # idempotent: already registered against THIS instance

    def _start_adapter(session_id, script_path=None, metadata=None):
        on_session_start(session_id, script_path=script_path, metadata=metadata)

    def _close_adapter(status="success", exit_code=0, metadata=None):
        # ``metadata`` is optional and positional-compatible: today's
        # scitex-session fires ``close(status, exit_code)``; a payload of
        # capture failures (e.g. ``{"hook_failures": [...]}``) is merged into
        # the run record when a session manager sends one.
        on_session_close(status=status, exit_code=exit_code, metadata=metadata)

    try:
        reg_start(_start_adapter)
        reg_close(_close_adapter)
        # Without this the idempotency guard never engages: the import-time
        # bootstrap and the entry-point activation both register, and every
        # hook fires twice per session.
        _registered_session_ids.add(id(scitex_session))
        return True
    except Exception as e:
        logger.debug("clew: failed to register hooks with scitex_session: %s", e)
        return False


# EOF
