#!/usr/bin/env python3
"""The time limit of read-only commands."""

from __future__ import annotations

import signal
import time

import click
import pytest
from scitex_clew._cli._time_limit import time_limit


def test_a_block_that_takes_too_long_is_stopped():
    # Arrange
    limit = 0.05
    # Act
    # Assert
    with pytest.raises(click.ClickException, match="stopped after 0.05 s"):
        with time_limit(limit, "clew prune"):
            time.sleep(5)


def test_the_timer_is_off_after_the_block():
    # Arrange
    limit = 30
    # Act
    with time_limit(limit, "clew prune"):
        pass
    # Assert
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)


def test_zero_means_no_limit():
    # Arrange
    limit = 0
    # Act
    with time_limit(limit, "clew prune"):
        running = signal.getitimer(signal.ITIMER_REAL)
    # Assert
    assert running == (0.0, 0.0)


# EOF
