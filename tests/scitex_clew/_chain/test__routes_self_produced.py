#!/usr/bin/env python3
"""A run that reads back what it wrote has no upstream producer for it.

A figure script that saves its panels and composes them reads its own
outputs. Re-running it wrote the same panel bytes again, and lineage binding
used to make the PREVIOUS run the parent of those bytes; once the previous
run's other outputs were overwritten, the chain failed (STALE_LINEAGE).

The binding rule is exercised directly (records as the store returns them)
and through real sessions, real scitex-io hooks and a real store. No mocks.
"""

from __future__ import annotations

import os
import uuid

import pytest
from scitex_clew import _capture
from scitex_clew._chain._routes import bind_input, parents_of, self_produced
from scitex_clew._db import get_db
from scitex_clew._db._paths import project_root
from scitex_clew._observers._session import on_session_close, on_session_start
from scitex_clew._tracker import set_tracker

EARLY, WRITE, READ, LATE = (
    "2026-12-12T03:30:00",
    "2026-12-12T07:50:01",
    "2026-12-12T07:50:02",
    "2026-12-12T07:50:03",
)


def _out(sid: str, digest: str, at: str) -> dict:
    return {"session_id": sid, "hash": digest, "recorded_at": at}


class TestBindingRule:
    def test_bytes_the_run_wrote_before_reading_get_no_parent(self):
        # Arrange: newest first, as find_producer_records returns them.
        producers = [_out("now", "h1", WRITE), _out("before", "h1", EARLY)]
        # Act
        parent = bind_input(
            producers, consumer_session="now", input_hash="h1", input_recorded_at=READ
        )
        # Assert
        assert parent is None

    def test_a_parent_file_rewritten_identically_after_the_read_keeps_its_parent(
        self,
    ):
        # Arrange: the run read the parent's bytes, then wrote the same bytes.
        producers = [_out("now", "h1", LATE), _out("before", "h1", EARLY)]
        # Act
        parent = bind_input(
            producers, consumer_session="now", input_hash="h1", input_recorded_at=READ
        )
        # Assert
        assert parent == "before"

    def test_unknown_read_time_never_counts_as_self_produced(self):
        # Arrange
        producers = [_out("now", "h1", WRITE), _out("before", "h1", EARLY)]
        # Act
        result = self_produced(
            producers, consumer_session="now", input_hash="h1", input_recorded_at=None
        )
        # Assert
        assert result is False

    def test_different_bytes_from_the_run_do_not_hide_the_true_parent(self):
        # Arrange: the run wrote other bytes to the path; it read the parent's.
        producers = [_out("now", "h2", WRITE), _out("before", "h1", EARLY)]
        # Act
        parent = bind_input(
            producers, consumer_session="now", input_hash="h1", input_recorded_at=READ
        )
        # Assert
        assert parent == "before"


@pytest.fixture(autouse=True)
def _clean_state(tmp_path):
    previous = os.environ.pop(_capture.ENV_VAR, None)
    set_tracker(None)
    _capture._ACTIVE = None
    with project_root(tmp_path.resolve()):
        yield
    set_tracker(None)
    _capture._ACTIVE = None
    if previous is not None:
        os.environ[_capture.ENV_VAR] = previous


@pytest.fixture
def sio():
    sio = pytest.importorskip("scitex_io")
    from scitex_clew._observers import register_with_scitex_io

    if not register_with_scitex_io():
        pytest.fail("clew could not register its hooks with scitex-io")
    return sio


def _compose_run(project, sio) -> str:
    """One run: save a panel, read it back, save the composed output."""
    sid = f"compose_{uuid.uuid4().hex[:12]}"
    on_session_start(
        sid,
        script_path=str(project / "scripts" / "compose.py"),
        metadata={"project_root": str(project)},
    )
    panel = project / "results" / "panel.csv"
    sio.save(sio.load(str(project / "data" / "a.csv")), str(panel), verbose=False)
    frame = sio.load(str(panel))
    sio.save(frame, str(project / "results" / "figure.csv"), verbose=False)
    on_session_close(status="success", exit_code=0)
    return sid


def test_rerunning_a_script_that_reads_its_own_output_does_not_chain_runs(
    tmp_path, sio
):
    # Arrange
    project = tmp_path / "proj"
    (project / "scripts").mkdir(parents=True)
    (project / "data").mkdir()
    (project / "scripts" / "compose.py").write_text("print('compose')\n")
    (project / "data" / "a.csv").write_text("x\n1\n")
    first = _compose_run(project, sio)
    # Act
    second = _compose_run(project, sio)
    # Assert
    assert first not in parents_of(get_db(), second)
