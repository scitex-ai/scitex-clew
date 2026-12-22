#!/usr/bin/env python3
"""Which config files the program opened ITSELF, not through ``CONFIG``.

A session loads every ``./config/*.yaml`` at start and reports the ones the
program never read (``config_access.unread_files``); pruning leaves those out.
The session sees accesses through ``CONFIG`` and ``scitex_io.load`` only: a
program that calls ``open("config/c.yaml")`` or ``yaml.safe_load`` on it rests
on a file reported as unread. The audit hook sees that open, so the run's
metadata lists it in ``capture["config_read_directly"]``, and
:func:`scitex_clew._chain._prune_walk.unread_config_inputs` keeps the file.
"""

from __future__ import annotations

import sys

from ._frames import not_a_run_read

__all__ = ["CONFIG_SUFFIXES", "ConfigReadCapture", "opened_by_program"]

#: What the session's config loader reads.
CONFIG_SUFFIXES = (".yaml", ".yml")

#: Code that opens a file on somebody's behalf: the caller decides. So does
#: every ``scitex*`` package but the session (the session reaches scitex-io's
#: loader through a scitex-dev decorator).
_ON_BEHALF = frozenset(sys.stdlib_module_names) | {"ruamel", "yaml"}


def opened_by_program(frame) -> bool:
    """True unless the session itself is the one opening the file.

    The ``@session`` wrapper lies under ALL of the run's code, so only the
    nearest caller that is not a mere reader (:data:`_ON_BEHALF`) counts. A
    stack without such a caller is taken as the program's (the safe side).
    """
    while frame is not None:
        name = frame.f_globals.get("__name__", "") or ""
        top = name.split(".", 1)[0]
        if top == "scitex_session":
            return False
        if top not in _ON_BEHALF and not top.startswith("scitex"):
            return True
        frame = frame.f_back
    return True


class ConfigReadCapture:
    """Mixin for :class:`~scitex_clew._capture.RunCapture` (see module doc)."""

    def _init_config_reads(self) -> None:
        #: resolved paths of the config files the program opened itself.
        self.config_read_directly: set[str] = set()

    def _note_config_read(self, real: str) -> None:
        """A read ``open`` of ``real``; cheap unless it is a new config file."""
        if not real.endswith(CONFIG_SUFFIXES) or real in self.config_read_directly:
            return
        if not_a_run_read(3) is None and opened_by_program(sys._getframe(2)):
            self.config_read_directly.add(real)


# EOF
