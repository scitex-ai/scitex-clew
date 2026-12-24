#!/usr/bin/env python3
"""Child processes a run starts: what they read is NOT recorded, so say so.

The audit hook (:mod:`scitex_clew._capture`) sees the opens of its own
process only. A file read by ``subprocess.run(["tail", ...])`` or by a
multiprocessing worker leaves no input row, so a later change to it could not
be noticed. This module notes that such a process was started; ``clew
verify`` then reports ``CHILD_PROCESS_UNRECORDED`` for the claims resting on
the run (:mod:`scitex_clew._chain._child_processes`).

How each start is seen (CPython's audit events)
-----------------------------------------------
* ``subprocess.*`` / ``os.popen``: ``subprocess.Popen``;
* ``os.system``; ``os.posix_spawn``;
* ``os.fork`` / ``os.forkpty`` / ``pty.fork`` and multiprocessing's ``fork``
  method: ``os.fork`` / ``os.forkpty``. A forked child inherits the hook, but
  its reads are not recorded either (it must not write through the parent's
  tracker), so it is noted like any other child;
* ``os.spawn*``: ``os.fork`` (CPython forks, then execs in the child); the
  program is read from the calling frame;
* multiprocessing's ``spawn`` / ``forkserver`` and joblib's loky raise NO
  process event. Their parent side then writes the task to a pipe it opens by
  descriptor, from a ``popen_*`` module, which the ``open`` event shows.

What is stored
--------------
One entry per program in ``metadata["capture"]["child_processes"]``:
``program`` (base name; ``multiprocessing`` or ``fork`` for Python workers),
``argv`` (of the first start: truncated, values that look like credentials
masked), ``count``. Never the environment passed to the child. Optional keys:

* ``ignored``: why the entry is not reported (it is still listed):
  ``"reads no project data"`` (:data:`DEFAULT_IGNORED`), ``"config"``
  (``capture.child_processes.ignore`` in ``.scitex/clew/config.yaml``, a list
  of program names) or ``"stx-io-save"`` (a saver's helper such as ``ln``;
  the same rule as for opens);
* ``declared_inputs``: files the author recorded as read by that program,
  ``clew.record_input(path, read_by=program)``.

Starts made by clew's or scitex-session's own bookkeeping (git probes) are
not the run's and are not listed.
"""

from __future__ import annotations

import os
import re
import sys
from typing import Any

from .._core import getLogger
from ._frames import _STX_IO_SAVE_MODULES, _is_clew_module

logger = getLogger("scitex_clew._capture")

__all__ = ["CHILD_EVENTS", "DEFAULT_IGNORED", "ChildProcessCapture", "safe_argv"]

#: Audit events that announce a child process.
CHILD_EVENTS = frozenset(
    {"subprocess.Popen", "os.system", "os.posix_spawn", "os.fork", "os.forkpty"}
)

#: Programs that only describe the machine and read no project data. Libraries
#: call them on import (``platform``, ``ctypes.util``, matplotlib's fonts).
DEFAULT_IGNORED = frozenset(
    {"uname", "ldconfig", "fc-list", "lscpu", "nproc", "nvidia-smi"}
)

MULTIPROCESSING = "multiprocessing"
FORK = "fork"

_SPAWN_MODULES = (
    ".popen_spawn_posix",
    ".popen_spawn_win32",
    ".popen_forkserver",
    ".popen_loky_posix",
    ".popen_loky_win32",
)
_MAX_ARGS = 6
_MAX_ARG = 80
_MAX_PROGRAMS = 100
_STDLIB = frozenset(sys.stdlib_module_names)

_URL_USERINFO = re.compile(r"(://)[^/\s@]+@")
_SECRET_VALUE = re.compile(
    r"(?i)([\w-]*(?:password|passwd|secret|token|api[_-]?key|credential)[\w-]*"
    r"(?:\s*[=:]\s*|\s+)|(?:bearer|basic)\s+)[^\s\"']+"
)
_SECRET_FLAG = re.compile(
    r"(?i)^-{1,2}[\w-]*(?:password|passwd|secret|token|api[_-]?key|credential)[\w-]*$"
)


def _text(value: Any) -> str:
    if isinstance(value, bytes):
        return os.fsdecode(value)
    try:
        return os.fsdecode(os.fspath(value))
    except TypeError:
        return str(value)


def safe_argv(argv) -> list[str]:
    """``argv`` for the record: masked first, then truncated."""
    items = [argv] if isinstance(argv, (str, bytes)) else list(argv or [])
    out: list[str] = []
    mask_next = False
    for item in items[:_MAX_ARGS]:
        text = _text(item)
        if mask_next:
            text, mask_next = "***", False
        elif _SECRET_FLAG.match(text):
            mask_next = True
        else:
            text = _SECRET_VALUE.sub(r"\1***", _URL_USERINFO.sub(r"\1***@", text))
        out.append(text if len(text) <= _MAX_ARG else text[: _MAX_ARG - 3] + "...")
    if len(items) > _MAX_ARGS:
        out.append(f"... ({len(items) - _MAX_ARGS} more)")
    return out


def _started_by(frame) -> str | None:
    """Who starts this process when it is not the run's own code, else None.

    ``"clew"``: any clew frame on the stack (clew never calls the run's code).
    ``"scitex-session"``: only when it is the nearest caller outside the
    standard library, because the ``@session`` wrapper is under ALL of the
    run's code. ``"stx-io-save"``: inside ``scitex_io.save``.
    """
    nearest = None
    while frame is not None:
        name = frame.f_globals.get("__name__", "") or ""
        if name.startswith(_STX_IO_SAVE_MODULES):
            return "stx-io-save"
        if _is_clew_module(name):
            return "clew"
        if nearest is None and not name.startswith(__name__.rsplit(".", 1)[0]):
            top = name.split(".", 1)[0]
            if top not in _STDLIB:
                nearest = top
                if top == "scitex_session":
                    return "scitex-session"
        frame = frame.f_back
    return None


def _fork_program(frame) -> tuple[str, list]:
    """``(program, argv)`` behind an ``os.fork`` event, from its callers."""
    for _ in range(6):
        if frame is None:
            break
        name = frame.f_globals.get("__name__", "")
        if name == "os" and frame.f_code.co_name == "_spawnvef":
            local = frame.f_locals
            return _text(local.get("file", FORK)), local.get("args") or []
        if name.startswith("multiprocessing."):
            return MULTIPROCESSING, []
        frame = frame.f_back
    return FORK, []


def config_ignored() -> frozenset[str]:
    """``capture.child_processes.ignore`` of the layered clew config."""
    from .._core import load_config

    section = (load_config().get("capture") or {}).get("child_processes") or {}
    names = section.get("ignore") if isinstance(section, dict) else None
    if not isinstance(section, dict) or not isinstance(names, (list, type(None))):
        raise ValueError(
            "clew config: capture.child_processes.ignore must be a list of "
            "program names"
        )
    return frozenset(str(n) for n in names or [])


class ChildProcessCapture:
    """Mixin for :class:`~scitex_clew._capture.RunCapture` (see module doc).

    Requires ``root``, ``tracker``, ``_lock`` and ``_fail``.
    """

    def _init_children(self) -> None:
        self._config_ignored = config_ignored()
        #: (program, ignored reason) -> entry.
        self._children: dict[tuple[str, str | None], dict] = {}
        self._children_dropped = 0

    # ------------------------------------------------------------- audit side

    def _on_child_event(self, event: str, args: tuple) -> None:
        """A process-starting audit event raised in the run's own process."""
        try:
            frame = sys._getframe(2)
            if event == "subprocess.Popen":
                program, argv = args[0], args[1]
            elif event == "os.system":
                program, argv = "sh", ["sh", "-c", args[0]]
            elif event == "os.posix_spawn":
                program, argv = args[0], args[1]
            else:
                program, argv = _fork_program(frame)
            self._note_child(_text(program), argv, frame)
        except Exception as exc:  # noqa: BLE001 - must never break the user's call
            self._fail(f"child process capture: {type(exc).__name__}: {exc}")

    def _on_descriptor_open(self) -> None:
        """``open(<descriptor>)``: a spawned Python worker being handed its task?"""
        frame = caller = sys._getframe(3)
        for _ in range(3):
            if frame is None:
                return
            if (frame.f_globals.get("__name__") or "").endswith(_SPAWN_MODULES):
                try:
                    self._note_child(MULTIPROCESSING, [], caller)
                except Exception as exc:  # noqa: BLE001
                    self._fail(f"child process capture: {type(exc).__name__}: {exc}")
                return
            frame = frame.f_back

    def _note_child(self, path: str, argv, frame) -> None:
        by = _started_by(frame)
        if by in ("clew", "scitex-session"):
            return
        program = os.path.basename(path) or path
        ignored = by
        if ignored is None and program in self._config_ignored:
            ignored = "config"
        if ignored is None and program in DEFAULT_IGNORED:
            # A project's own script may carry the same name: it is reported.
            real = os.path.realpath(path) if os.sep in path else ""
            if not real.startswith(self.root + os.sep):
                ignored = "reads no project data"
        with self._lock:
            entry = self._children.get((program, ignored))
            if entry is not None:
                entry["count"] += 1
            elif len(self._children) >= _MAX_PROGRAMS:
                self._children_dropped += 1
            else:
                entry = {"program": program, "argv": safe_argv(argv), "count": 1}
                if ignored is not None:
                    entry["ignored"] = ignored
                self._children[(program, ignored)] = entry

    # ------------------------------------------------------------------ close

    def children_summary(self) -> list[dict]:
        """The entries for the run's metadata, with the author's declarations."""
        declared = getattr(self.tracker, "_child_inputs", None) or {}
        out = []
        for entry in self._children.values():
            entry = dict(entry)
            if "ignored" not in entry and declared.get(entry["program"]):
                entry["declared_inputs"] = sorted(declared[entry["program"]])
            out.append(entry)
        if self._children_dropped:
            out.append(
                {
                    "program": f"(more than {_MAX_PROGRAMS} programs)",
                    "argv": [],
                    "count": self._children_dropped,
                }
            )
        unknown = sorted(set(declared) - {e["program"] for e in out})
        if unknown:
            logger.warning(
                "clew: session %s — record_input(read_by=...) names %s, but the "
                "run started no such program (it started: %s)",
                getattr(self.tracker, "session_id", "?"),
                unknown,
                sorted(e["program"] for e in out) or "none",
            )
        return out


# EOF
