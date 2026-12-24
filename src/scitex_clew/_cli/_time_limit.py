#!/usr/bin/env python3
"""A time limit for a command that only reads."""

from __future__ import annotations

import signal
from contextlib import contextmanager

import click


@contextmanager
def time_limit(seconds: float, command: str):
    """Stop the block after ``seconds`` with a message that says what to do.

    ``0`` means no limit. Uses the interval timer of the process, so it works
    in the main thread of a POSIX system; elsewhere a limit is refused rather
    than ignored.
    """
    if not seconds:
        yield
        return
    if not hasattr(signal, "setitimer"):
        raise click.UsageError("--timeout needs a POSIX system; give --timeout 0")

    def stop(signum, frame):
        raise click.ClickException(
            f"{command} stopped after {seconds:g} s; raise the limit with "
            "--timeout, or use --timeout 0 for no limit"
        )

    previous = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


# EOF
