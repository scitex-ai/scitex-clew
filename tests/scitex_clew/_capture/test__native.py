#!/usr/bin/env python3
"""Files opened by compiled code are recorded (``_capture._native``).

``sqlite3`` stands for every such library: it opens its file in C and Python
announces no ``open`` event. Real kernel events, real session hooks and a real
PostgreSQL store. No mocks.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import threading
import uuid

import pytest
from scitex_clew import _capture
from scitex_clew._capture._native import ENV_VAR, OpenWatch
from scitex_clew._db import get_db
from scitex_clew._db._paths import project_root
from scitex_clew._hash import hash_file
from scitex_clew._observers._session import on_session_close, on_session_start
from scitex_clew._tracker import get_tracker, set_tracker


def _refusal(directory) -> str | None:
    """Why this machine cannot watch ``directory``, else None."""
    try:
        watch = OpenWatch()
    except OSError as exc:
        return str(exc)
    try:
        watch.add(str(directory))
    except OSError as exc:
        return str(exc)
    finally:
        watch.close()
    return None


@pytest.fixture(autouse=True)
def _state(tmp_path):
    previous = {k: os.environ.pop(k, None) for k in (_capture.ENV_VAR, ENV_VAR)}
    set_tracker(None)
    _capture._ACTIVE = None
    with project_root(tmp_path.resolve()):
        yield
    set_tracker(None)
    _capture._ACTIVE = None
    for key, value in previous.items():
        os.environ.pop(key, None)
        if value is not None:
            os.environ[key] = value


@pytest.fixture
def project(tmp_path):
    root = (tmp_path / "proj").resolve()
    (root / "scripts").mkdir(parents=True)
    (root / "data").mkdir()
    (root / "scripts" / "run.py").write_text("print('entry')\n")
    _create(root / "data" / "table.db")
    return root


@pytest.fixture
def watched(project):
    if (reason := _refusal(project)) is not None:
        pytest.skip(f"no file notifications here: {reason}")
    return project


def _create(path) -> None:
    connection = sqlite3.connect(path)
    connection.execute("create table t (a integer)")
    connection.commit()
    connection.close()


def _query(path) -> None:
    connection = sqlite3.connect(path)
    connection.execute("select * from t").fetchall()
    connection.close()


def _run(root, body) -> tuple[str, dict]:
    """Run ``body`` in a session; its id and the capture summary."""
    sid = f"nat_{uuid.uuid4().hex[:12]}"
    on_session_start(
        sid,
        script_path=str(root / "scripts" / "run.py"),
        metadata={"project_root": str(root)},
    )
    capture = _capture.active_capture()
    try:
        body()
    finally:
        if get_tracker() is not None:
            on_session_close(status="success", exit_code=0)
    return sid, capture.summary()


class TestReads:
    def test_a_file_read_by_compiled_code_is_an_input(self, watched):
        # Arrange
        path = watched / "data" / "table.db"
        # Act
        sid, _ = _run(watched, lambda: _query(path))
        # Assert
        assert get_db().get_file_hashes(sid, role="input")[str(path)] == hash_file(path)

    def test_a_read_in_another_thread_is_an_input(self, watched):
        # Arrange
        path = watched / "data" / "table.db"

        def body():
            thread = threading.Thread(target=_query, args=(path,))
            thread.start()
            thread.join()

        # Act
        sid, _ = _run(watched, body)
        # Assert
        assert str(path) in get_db().get_file_hashes(sid, role="input")

    def test_a_file_hashed_for_bookkeeping_before_is_still_an_input(self, watched):
        # Arrange
        path = watched / "data" / "table.db"

        def body():
            _capture._tls.busy = True  # the state while clew hashes for itself
            hash_file(path)
            _capture._tls.busy = False
            (watched / "data" / "note.txt").write_text("another open")
            _query(path)

        # Act
        sid, _ = _run(watched, body)
        # Assert
        assert str(path) in get_db().get_file_hashes(sid, role="input")

    def test_the_hash_is_of_the_bytes_read_not_of_later_ones(self, watched):
        # Arrange
        path = watched / "data" / "table.db"
        before = hash_file(path)

        def body():
            _query(path)
            path.write_bytes(b"replaced")

        # Act
        sid, _ = _run(watched, body)
        # Assert
        assert get_db().get_file_hashes(sid, role="input")[str(path)] == before

    def test_another_process_reading_a_file_adds_no_input(self, watched):
        # Arrange
        path = watched / "data" / "table.db"

        def body():
            subprocess.run(["cat", str(path)], capture_output=True, check=True)

        # Act
        sid, _ = _run(watched, body)
        # Assert
        assert str(path) not in get_db().get_file_hashes(sid, role="input")

    def test_a_file_python_opens_is_not_counted_as_compiled(self, watched):
        # Arrange
        path = watched / "data" / "table.db"
        # Act
        _, summary = _run(watched, path.read_bytes)
        # Assert
        assert summary["compiled_code"]["reads"] == []


class TestWrites:
    def test_a_file_written_by_compiled_code_is_an_output(self, watched):
        # Arrange
        path = watched / "data" / "new.db"
        # Act
        sid, _ = _run(watched, lambda: _create(path))
        # Assert
        assert str(path) in get_db().get_file_hashes(sid, role="output")

    def test_a_file_written_and_read_back_is_no_input(self, watched):
        # Arrange
        path = watched / "data" / "new.db"

        def body():
            _create(path)
            _query(path)

        # Act
        sid, _ = _run(watched, body)
        # Assert
        assert str(path) not in get_db().get_file_hashes(sid, role="input")

    def test_a_side_file_of_sqlite_is_no_output(self, watched):
        # Arrange
        path = watched / "data" / "table.db"
        kept = []

        def body():
            connection = sqlite3.connect(path)
            connection.execute("pragma journal_mode=wal")
            connection.execute("insert into t values (1)")
            connection.commit()
            kept.append(connection)  # still open: the side files stay

        # Act
        sid, _ = _run(watched, body)
        kept[0].close()
        # Assert
        assert f"{path}-wal" not in get_db().get_file_hashes(sid, role="output")


class TestState:
    def test_an_active_watch_says_so(self, watched):
        # Arrange
        body = tuple
        # Act
        _, summary = _run(watched, body)
        # Assert
        assert summary["compiled_code"]["state"] == "active"

    def test_the_switch_turns_it_off_and_says_so(self, project):
        # Arrange
        os.environ[ENV_VAR] = "0"
        # Act
        _, summary = _run(project, tuple)
        # Assert
        assert summary["compiled_code"]["state"] == f"disabled ({ENV_VAR}=0)"

    @pytest.mark.skipif(sys.platform != "linux", reason="reads /proc")
    def test_the_watch_is_closed_with_the_session(self, watched):
        # Arrange
        _run(watched, tuple)
        before = len(os.listdir("/proc/self/fd"))
        # Act
        for _ in range(3):
            _run(watched, tuple)
        # Assert
        assert len(os.listdir("/proc/self/fd")) == before

    def test_a_directory_that_does_not_exist_is_refused(self, watched):
        # Arrange
        watch = OpenWatch()
        absent = str(watched / "absent")
        # Act
        # Assert
        with pytest.raises(FileNotFoundError):
            watch.add(absent)
        watch.close()


# EOF
