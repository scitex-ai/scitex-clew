#!/usr/bin/env python3
"""A store that cannot be reached is said once, in one line, per session."""

from __future__ import annotations

import logging

import pytest
from scitex_dev.store import StoreTargetError

from scitex_clew._observers import on_io_save, on_session_start
from scitex_clew._observers._session import HOOK_FAILURES
from scitex_clew._observers._store_down import (
    forget_store_down,
    is_store_down,
    say_store_down,
)

from scitex_clew._tracker import set_tracker


@pytest.fixture(autouse=True)
def isolated_state():
    """No active tracker, the io hooks try the store again, nothing said yet."""
    import scitex_clew._observers as obs

    def reset():
        set_tracker(None)
        forget_store_down()
        obs._warned_io_failures.clear()
        obs._store_unavailable_until = 0.0

    reset()
    yield
    reset()


def _start(session_id):
    """Open a session as the session package does; the failure is raised to it."""
    try:
        on_session_start(session_id, script_path=None)
    except StoreTargetError:
        pass


def _said(caplog):
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]


@pytest.mark.parametrize(
    ("error", "expected"),
    [(StoreTargetError("no server"), True), (PermissionError("mode 000"), False)],
)
def test_only_a_store_that_cannot_be_reached_counts_as_down(error, expected):
    # Arrange
    exc = error
    # Act
    down = is_store_down(exc)
    # Assert
    assert down is expected


def test_a_session_and_its_saves_say_it_in_one_line(tmp_path, caplog, unreachable_store):
    # Arrange
    path = tmp_path / "out.csv"
    path.write_text("x\n1\n")
    # Act
    with caplog.at_level(logging.WARNING, logger="scitex_clew"):
        _start("sess-down-1")
        on_io_save(path, obj=None, kwargs={"track": True})
    # Assert
    assert [m.count("\n") for m in _said(caplog)] == [0], _said(caplog)


def test_the_line_names_the_session_and_what_to_set(caplog, unreachable_store):
    # Arrange
    words = ("sess-down-2", "SCITEX_STORE_DSN", "SCITEX_CLEW_CAPTURE=0")
    # Act
    with caplog.at_level(logging.WARNING, logger="scitex_clew"):
        _start("sess-down-2")
    # Assert
    assert [w in _said(caplog)[0] for w in words] == [True] * 3, _said(caplog)


def test_the_next_session_says_it_again(caplog, unreachable_store):
    # Arrange
    _start("sess-down-3")
    caplog.clear()
    # Act
    with caplog.at_level(logging.WARNING, logger="scitex_clew"):
        _start("sess-down-4")
    # Assert
    assert len(_said(caplog)) == 1, _said(caplog)


def test_the_failure_is_kept_though_it_is_said_once(unreachable_store):
    # Arrange
    before = len(HOOK_FAILURES)
    _start("sess-down-5")
    # Act
    _start("sess-down-5")
    # Assert
    assert [f["session_id"] for f in HOOK_FAILURES[before:]] == ["sess-down-5"] * 2


def test_a_reason_already_said_is_not_repeated(caplog):
    # Arrange
    forget_store_down()
    exc = StoreTargetError("no server\nmore about it")
    # Act
    with caplog.at_level(logging.WARNING, logger="scitex_clew"):
        say_store_down(exc, "a.csv")
        say_store_down(exc, "b.csv")
    # Assert
    assert ["a.csv" in m and "more about it" not in m for m in _said(caplog)] == [True]


# EOF
