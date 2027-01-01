#!/usr/bin/env python3
"""``RunCapture.hash_at_open``: a file stx.io loads is hashed ONCE.

The real audit hook (``open()``), the real session hooks and a real
PostgreSQL store. No mocks.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

import pytest
from scitex_clew import _capture
from scitex_clew._db import get_db
from scitex_clew._db._paths import project_root
from scitex_clew._hash import hash_file
from scitex_clew._observers._session import on_session_close, on_session_start
from scitex_clew._tracker import get_tracker, set_tracker


@pytest.fixture(autouse=True)
def _state(tmp_path):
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
def session(tmp_path):
    root = tmp_path / "proj"
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "run.py").write_text("print('entry')\n")
    data = root / "data.txt"
    data.write_text("first bytes\n")
    sid = f"hao_{uuid.uuid4().hex[:12]}"
    on_session_start(
        sid,
        script_path=str(root / "scripts" / "run.py"),
        metadata={"project_root": str(root)},
    )
    yield sid, str(data.resolve())
    if get_tracker() is not None:
        on_session_close(status="success", exit_code=0)


def _open_read(path: str) -> None:
    with open(path) as handle:
        handle.read()


class TestHashAtOpen:
    def test_open_hash_is_reused_for_unchanged_bytes(self, session):
        # Arrange
        _sid, path = session
        _open_read(path)
        # Act
        reused = _capture.active_capture().hash_at_open(path)
        # Assert
        assert reused == hash_file(path)

    def test_changed_bytes_are_never_reused(self, session):
        # Arrange
        _sid, path = session
        _open_read(path)
        with open(path, "a") as handle:
            handle.write("appended later\n")
        # Act
        reused = _capture.active_capture().hash_at_open(path)
        # Assert
        assert reused is None

    def test_a_file_never_opened_has_no_open_hash(self, session):
        # Arrange
        _sid, path = session
        # Act
        reused = _capture.active_capture().hash_at_open(path + ".other")
        # Assert
        assert reused is None

    def test_recorded_input_is_the_current_bytes_after_a_change(self, session):
        # Arrange
        sid, path = session
        _open_read(path)
        with open(path, "a") as handle:
            handle.write("appended later\n")
        # Act
        get_tracker().record_input(path)
        on_session_close(status="success", exit_code=0)
        # Assert
        assert get_db().get_file_hashes(sid, role="input")[path] == hash_file(path)


def _overwrite(path: str, mode: str, content: bytes) -> None:
    with open(path, mode) as handle:
        handle.write(content)


class TestOpensThatEmptyTheFile:
    @pytest.mark.parametrize(
        "mode, is_input",
        [("w+b", False), ("wb", False), ("r+b", True), ("a+b", True), ("rb", True)],
    )
    def test_only_an_open_that_can_see_the_old_bytes_is_an_input(
        self, session, mode, is_input
    ):
        # Arrange
        sid, path = session
        with open(path, mode):
            pass
        # Act
        on_session_close(status="success", exit_code=0)
        # Assert
        assert (path in get_db().get_file_hashes(sid, role="input")) is is_input

    def test_the_overwritten_file_is_recorded_as_an_output(self, session):
        # Arrange
        sid, path = session
        _overwrite(path, "w+b", b"new picture")
        # Act
        on_session_close(status="success", exit_code=0)
        # Assert
        assert get_db().get_file_hashes(sid, role="output")[path] == hash_file(path)

    def test_a_rerun_does_not_get_its_previous_run_as_parent(self, session, tmp_path):
        # Arrange
        _first, path = session
        _overwrite(path, "w+b", b"picture 1")
        on_session_close(status="success", exit_code=0)
        second = f"hao_{uuid.uuid4().hex[:12]}"
        root = tmp_path / "proj"
        on_session_start(
            second,
            script_path=str(root / "scripts" / "run.py"),
            metadata={"project_root": str(root)},
        )
        # Act
        _overwrite(path, "w+b", b"picture 2")
        on_session_close(status="success", exit_code=0)
        # Assert
        assert get_db().get_run(second)["parent_session"] is None


@pytest.fixture
def shared_memory_session():
    if not os.path.isdir("/dev/shm") or not os.access("/dev/shm", os.W_OK):
        pytest.skip("requires a writable /dev/shm")
    with tempfile.TemporaryDirectory(prefix="clew-capture-", dir="/dev/shm") as folder:
        base = Path(folder)
        root = base / "project"
        root.mkdir()
        local = root / "input.txt"
        outside = base / "outside.txt"
        local.write_text("project input")
        outside.write_text("external input")
        sid = f"shm_{uuid.uuid4().hex[:12]}"
        with project_root(root):
            on_session_start(sid, metadata={"project_root": str(root)})
            try:
                yield sid, str(local), str(outside)
            finally:
                if get_tracker() is not None:
                    on_session_close(status="success", exit_code=0)


def test_open_in_a_shared_memory_project_is_recorded(shared_memory_session):
    # Arrange
    sid, local, _outside = shared_memory_session
    # Act
    _open_read(local)
    on_session_close(status="success", exit_code=0)
    # Assert
    assert get_db().get_file_hashes(sid, role="input").get(local) == hash_file(local)


def test_open_outside_a_shared_memory_project_is_not_recorded(shared_memory_session):
    # Arrange
    sid, _local, outside = shared_memory_session
    # Act
    _open_read(outside)
    on_session_close(status="success", exit_code=0)
    # Assert
    assert outside not in get_db().get_file_hashes(sid, role="input")


@pytest.mark.parametrize(
    "path",
    (
        "/dev/null",
        "/dev/zero",
        "/dev/shm-other/file",
        "/proc/self/status",
        "/sys/kernel/uevent_seqnum",
    ),
)
def test_system_paths_stay_out_of_capture(session, path):
    # Arrange
    capture = _capture.active_capture()
    # Act
    scoped = capture.scope(path)
    # Assert
    assert scoped is None


# EOF
