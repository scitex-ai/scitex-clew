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
import time
import uuid

import pytest
from scitex_clew import _capture
from scitex_clew._capture._native import ENV_VAR, MAX_BYTES, OpenWatch
from scitex_clew._chain import verify_chain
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


def _derived(root):
    """A database read by compiled code and the output made from it."""
    path, out = root / "data" / "table.db", root / "data" / "out.txt"

    def body():
        _query(path)
        out.write_text("result")

    _run(root, body)
    return path, out


class TestReads:
    def test_a_file_read_by_compiled_code_is_an_input(self, watched):
        # Arrange
        path = watched / "data" / "table.db"
        # Act
        sid, _ = _run(watched, lambda: _query(path))
        # Assert
        assert get_db().get_file_hashes(sid, role="input")[str(path)] == hash_file(path)

    def test_the_lineage_through_an_untouched_file_verifies(self, watched):
        # Arrange
        _, out = _derived(watched)
        # Act
        chain = verify_chain(str(out))
        # Assert
        assert chain.is_verified

    def test_a_later_change_to_such_a_file_breaks_the_lineage(self, watched):
        # Arrange
        path, out = _derived(watched)
        connection = sqlite3.connect(path)
        connection.execute("insert into t values (1)")
        connection.commit()
        connection.close()
        # Act
        chain = verify_chain(str(out))
        # Assert
        assert not chain.is_verified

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

    @pytest.mark.parametrize("take_away", ["replace", "remove", "truncate"])
    def test_a_file_that_goes_after_the_read_keeps_the_hash_read(self, watched, take_away):
        # Arrange
        path = watched / "data" / "table.db"
        other = watched / "data" / "other.bin"
        other.write_bytes(b"other")
        before = hash_file(path)
        go = {
            "replace": lambda: os.replace(other, path),
            "remove": lambda: os.remove(path),
            "truncate": lambda: os.truncate(path, 10),
        }[take_away]

        def body():
            _query(path)
            go()

        # Act
        sid, _ = _run(watched, body)
        # Assert
        assert get_db().get_file_hashes(sid, role="input")[str(path)] == before

    def test_a_read_noted_while_another_thread_works_is_waited_for(self, watched):
        # Arrange
        path = watched / "data" / "table.db"

        def body():
            lock = _capture.active_capture()._drain_lock
            lock.acquire()  # the state while another thread hashes a large file
            _query(path)
            threading.Timer(0.5, lock.release).start()

        # Act
        sid, _ = _run(watched, body)
        # Assert
        assert str(path) in get_db().get_file_hashes(sid, role="input")

    def test_a_close_inside_our_own_hashing_does_not_wait(self, watched):
        # Arrange
        def body():
            capture = _capture.active_capture()
            capture._drain_lock.acquire()  # a signal handler closes while we hash
            capture._drain_thread = threading.get_ident()

        started = time.monotonic()
        # Act
        _run(watched, body)
        # Assert
        assert time.monotonic() - started < 60

    @pytest.mark.filterwarnings("ignore::DeprecationWarning")
    def test_a_forked_child_does_not_wait_for_the_lock_of_its_parent(self, watched):
        # Arrange
        took = []

        def body():
            capture = _capture.active_capture()
            capture._drain_lock.acquire()  # another thread hashes while we fork
            pid = os.fork()
            if pid == 0:
                capture.finish_native()
                os._exit(0)
            deadline = time.monotonic() + 20
            while os.waitpid(pid, os.WNOHANG) == (0, 0):
                if time.monotonic() > deadline:
                    os.kill(pid, 9)
                    os.waitpid(pid, 0)
                    took.append("too long")
                    break
                time.sleep(0.05)
            capture._drain_lock.release()

        # Act
        _run(watched, body)
        # Assert
        assert took == []

    def test_a_file_too_large_to_hash_is_named(self, watched):
        # Arrange
        path = watched / "data" / "table.db"
        os.truncate(path, MAX_BYTES + 4096)  # sparse: takes no space
        # Act
        _, summary = _run(watched, lambda: _query(path))
        # Assert
        assert summary["compiled_code"]["too_large"] == [str(path)]

    def test_a_large_file_that_the_run_recorded_itself_is_not_named(self, watched):
        # Arrange
        path = watched / "data" / "table.db"
        os.truncate(path, MAX_BYTES + 4096)

        def body():
            _query(path)
            _capture.active_capture().drain_native(wait=5)
            tracker = _capture.active_capture().tracker
            # what clew.record_input does, without hashing 10 GiB here
            tracker.record_hashed_inputs({str(path): "0" * 64})

        # Act
        _, summary = _run(watched, body)
        # Assert
        assert summary["compiled_code"]["too_large"] == []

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

        def body():
            _capture._tls.busy = True  # not recorded by the hook, so not hidden by it
            path.read_bytes()
            _capture._tls.busy = False

        # Act
        _, summary = _run(watched, body)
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
            (watched / "data" / "note.txt").write_text("the write is noted here")
            _query(path)

        # Act
        sid, _ = _run(watched, body)
        # Assert
        assert str(path) not in get_db().get_file_hashes(sid, role="input")

    def test_a_log_opened_before_the_run_is_no_output(self, watched):
        # Arrange
        path = watched / "run.log"
        log = os.open(path, os.O_WRONLY | os.O_CREAT)  # python run.py > run.log
        # Act
        sid, _ = _run(watched, lambda: os.write(log, b"progress\n"))
        os.close(log)
        # Assert
        assert str(path) not in get_db().get_file_hashes(sid, role="output")

    def test_a_file_opened_before_the_run_and_changed_in_it_is_named(self, watched):
        # Arrange
        path = watched / "early.bin"
        early = os.open(path, os.O_WRONLY | os.O_CREAT)
        # Act
        _, summary = _run(watched, lambda: os.write(early, b"late"))
        os.close(early)
        # Assert
        assert summary["compiled_code"]["changed_only"] == [str(path)]

    def test_a_file_renamed_into_place_is_an_output(self, watched):
        # Arrange
        path, part = watched / "data" / "new.db", watched / "data" / "new.part"

        def body():
            _create(part)
            os.replace(part, path)

        # Act
        sid, _ = _run(watched, body)
        # Assert
        assert str(path) in get_db().get_file_hashes(sid, role="output")

    def test_a_file_python_read_before_compiled_code_changes_it_is_an_output(self, watched):
        # Arrange
        path = watched / "data" / "table.db"

        def body():
            path.read_bytes()
            connection = sqlite3.connect(path)
            connection.execute("insert into t values (1)")
            connection.commit()
            connection.close()

        # Act
        sid, _ = _run(watched, body)
        # Assert
        assert str(path) in get_db().get_file_hashes(sid, role="output")

    def test_a_file_python_did_not_find_before_it_was_made_is_an_output(self, watched):
        # Arrange
        path = watched / "data" / "cache.db"

        def body():
            try:
                open(path).close()
            except FileNotFoundError:
                _create(path)

        # Act
        sid, _ = _run(watched, body)
        # Assert
        assert str(path) in get_db().get_file_hashes(sid, role="output")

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

    @pytest.mark.skipif(sys.platform != "linux", reason="reads /proc")
    def test_the_watch_of_a_session_never_closed_is_closed(self, watched):
        # Arrange
        script = str(watched / "scripts" / "run.py")
        start = lambda: on_session_start(  # noqa: E731
            f"nat_{uuid.uuid4().hex[:12]}",
            script_path=script,
            metadata={"project_root": str(watched)},
        )
        watches = lambda: sum(  # noqa: E731
            "fanotify" in os.readlink(entry.path)
            for entry in os.scandir("/proc/self/fd")
            if os.path.islink(entry.path)
        )
        # Act
        for _ in range(3):
            start()
        open_now = watches()
        on_session_close(status="success", exit_code=0)
        # Assert
        assert open_now == 1

    @pytest.mark.skipif(os.getuid() == 0, reason="root may read everything")
    def test_a_directory_that_cannot_be_watched_is_stated_not_an_error(self, watched):
        # Arrange
        closed = watched / "closed"
        closed.mkdir(mode=0)
        # Act
        _, summary = _run(watched, tuple)
        closed.chmod(0o700)
        # Assert
        assert (summary["compiled_code"]["state"], summary.get("errors") or []) == (
            "partial (1 directories cannot be watched)",
            [],
        )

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
