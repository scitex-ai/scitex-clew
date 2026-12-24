#!/usr/bin/env python3
"""Child processes a run starts (:mod:`scitex_clew._capture._children`).

Origin: a script summed one file with pandas and read a second one with
``subprocess.run(["tail", ...])``. After the second file changed, the claim
still verified with exit 0, also under ``--strict``.

Real session hooks, the real audit hook, real child processes (``tail``,
``sh``, multiprocessing workers) and a real PostgreSQL store. No mocks.
"""

from __future__ import annotations

import json
import multiprocessing
import os
import platform
import subprocess
import sys
import tempfile
import uuid
from multiprocessing import forkserver
import warnings

import pytest
import scitex_clew as clew
from scitex_clew import _capture
from scitex_clew._capture._children import safe_argv
from scitex_clew._cli._exit_codes import CHILD_PROCESS_UNRECORDED, STALE_LINEAGE
from scitex_clew._db import get_db
from scitex_clew._db._paths import project_root
from scitex_clew._git._probe import run_git
from scitex_clew._observers._session import on_session_close, on_session_start
from scitex_clew._tracker import set_tracker

pd = pytest.importorskip("pandas")

NAME = "CHILD_PROCESS_UNRECORDED"


@pytest.fixture(autouse=True)
def _clean_state(tmp_path):
    saved = os.environ.pop(_capture.ENV_VAR, None)
    set_tracker(None)
    _capture._ACTIVE = None
    with project_root(tmp_path.resolve() / "proj"):
        yield
    set_tracker(None)
    _capture._ACTIVE = None
    if saved is not None:
        os.environ[_capture.ENV_VAR] = saved


@pytest.fixture
def project(tmp_path):
    root = tmp_path.resolve() / "proj"
    (root / "scripts").mkdir(parents=True)
    (root / "data").mkdir()
    (root / ".scitex" / "clew").mkdir(parents=True)
    (root / "scripts" / "total.py").write_text("# entry\n")
    (root / "data" / "a.csv").write_text("x\n1\n2\n3\n")
    (root / "data" / "b.csv").write_text("x\n10\n20\n")
    _config(root)
    return root


def _config(root, severity="", ignore=""):
    text = "verify:\n  severity:\n    env_not_reproducible: warning\n" + severity
    if ignore:
        text += f"capture:\n  child_processes:\n    ignore: [{ignore}]\n"
    (root / ".scitex" / "clew" / "config.yaml").write_text(text)


def _run(root, act):
    """One recorded run: ``act()`` returns the number it saves as the result."""
    sid = f"child_{uuid.uuid4().hex[:12]}"
    out = root / "total.json"
    prev = os.getcwd()
    os.chdir(root)
    try:
        on_session_start(
            sid,
            script_path=str(root / "scripts" / "total.py"),
            metadata={"project_root": str(root)},
        )
        out.write_text(json.dumps({"total": act()}))
        on_session_close()
    finally:
        os.chdir(prev)
    return sid


def _claim(root):
    total = json.loads((root / "total.json").read_text())["total"]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            str(root / "paper.tex"),
            "value",
            1,
            str(total),
            source_file=str(root / "total.json"),
            source_keys={".": "/total"},
        )


def _verify(root, strict=False):
    config = str(root / ".scitex" / "clew" / "config.yaml")
    return clew.verify_all_claims(strict=strict, config=config)


def _tail(path):
    done = subprocess.run(
        ["tail", "-n", "+2", str(path)], capture_output=True, text=True, check=True
    )
    return sum(int(v) for v in done.stdout.split())


def _pandas_and_tail(root):
    """The reproduction: a.csv read by pandas, b.csv by ``tail``."""
    return lambda: int(
        pd.read_csv(root / "data" / "a.csv")["x"].sum() + _tail(root / "data" / "b.csv")
    )


def _children(sid):
    meta = get_db().get_run(sid)["metadata"]
    meta = json.loads(meta) if isinstance(meta, str) else meta
    return meta["capture"].get("child_processes")


def _programs(sid):
    return [c["program"] for c in _children(sid) if "ignored" not in c]


def _worker_sum(path):
    with open(path) as f:
        return sum(int(v) for v in f.read().split()[1:])


@pytest.fixture
def short_socket_dir():
    """multiprocessing's temp dir under /tmp: a forkserver binds a socket there,
    and a long TMPDIR (CI) exceeds the 108 bytes a socket path may have."""
    config = multiprocessing.current_process()._config
    saved = config.get("tempdir")
    with tempfile.TemporaryDirectory(prefix="mp-", dir="/tmp") as short:
        config["tempdir"] = short
        yield
        # one forkserver serves the whole process: stop it before its socket goes
        forkserver._forkserver._stop()
        config["tempdir"] = saved


def _pool(method, path):
    def act():
        with multiprocessing.get_context(method).Pool(1) as pool:
            return pool.map(_worker_sum, [path])[0]

    return act


class TestReproduction:
    def test_changed_file_read_by_pandas_is_stale(self, project):
        # Arrange
        _run(project, _pandas_and_tail(project))
        _claim(project)
        (project / "data" / "a.csv").write_text("x\n1\n2\n4\n")
        # Act
        result = _verify(project)
        # Assert
        assert result.exit_code == STALE_LINEAGE

    def test_changed_file_read_by_tail_fails_strict(self, project):
        # Arrange
        _run(project, _pandas_and_tail(project))
        _claim(project)
        (project / "data" / "b.csv").write_text("x\n10\n21\n")
        # Act
        result = _verify(project, strict=True)
        # Assert
        assert (result.exit_code, result.exit_name) == (31, NAME)

    def test_changed_file_read_by_tail_warns_by_default(self, project):
        # Arrange
        _run(project, _pandas_and_tail(project))
        _claim(project)
        (project / "data" / "b.csv").write_text("x\n10\n21\n")
        # Act
        result = _verify(project)
        # Assert
        assert (result.exit_code, NAME in result.warnings) == (0, True)

    def test_run_without_child_processes_passes_strict(self, project):
        # Arrange
        _run(project, lambda: int(pd.read_csv("data/a.csv")["x"].sum()))
        _claim(project)
        # Act
        result = _verify(project, strict=True)
        # Assert
        assert (result.exit_code, NAME in result.warnings) == (0, False)


class TestFinding:
    def test_claim_names_the_run_and_the_program(self, project):
        # Arrange
        sid = _run(project, _pandas_and_tail(project))
        _claim(project)
        # Act
        found = _verify(project).claims[0].child_processes
        # Assert
        assert [(c["session_id"], c["program"]) for c in found] == [(sid, "tail")]

    def test_details_say_how_to_settle_it(self, project):
        # Arrange
        _run(project, _pandas_and_tail(project))
        _claim(project)
        # Act
        details = " ".join(_verify(project).claims[0].details)
        # Assert
        assert "clew.record_input(path, read_by='tail')" in details

    def test_stored_mark_is_not_verified(self, project):
        # Arrange: the mark a manuscript prints comes from this status
        _run(project, _pandas_and_tail(project))
        _claim(project)
        # Act
        result = _verify(project)
        # Assert
        assert result.claims[0].status == "suspect"

    def test_config_severity_survives_strict(self, project):
        # Arrange
        _run(project, _pandas_and_tail(project))
        _claim(project)
        _config(project, severity="    child_process_unrecorded: warning\n")
        # Act
        result = _verify(project, strict=True)
        # Assert
        assert result.exit_code == 0

    def test_run_recorded_without_the_field_is_unchanged(self, project):
        # Arrange: the shape of a run recorded by an earlier clew
        sid = _run(project, _pandas_and_tail(project))
        _claim(project)
        meta = get_db().get_run(sid)["metadata"]
        capture = (json.loads(meta) if isinstance(meta, str) else meta)["capture"]
        del capture["child_processes"]
        get_db().merge_run_metadata(sid, {"capture": capture})
        # Act
        result = _verify(project, strict=True)
        # Assert
        assert result.exit_code == 0

    def test_disabled_audit_hook_leaves_the_field_out(self, project):
        # Arrange
        os.environ[_capture.ENV_VAR] = "0"
        # Act
        try:
            sid = _run(project, lambda: _tail("data/b.csv"))
        finally:
            del os.environ[_capture.ENV_VAR]
        # Assert
        assert _children(sid) is None


class TestSettled:
    def _declared(self, project, read_by):
        def act():
            clew.record_input(project / "data" / "b.csv", read_by=read_by)
            return _tail(project / "data" / "b.csv")

        return act

    def test_declared_input_passes_strict(self, project):
        # Arrange
        _run(project, self._declared(project, "tail"))
        _claim(project)
        # Act
        result = _verify(project, strict=True)
        # Assert
        assert result.exit_code == 0

    def test_declared_input_keeps_the_verified_mark(self, project):
        # Arrange
        _run(project, self._declared(project, "tail"))
        _claim(project)
        # Act
        result = _verify(project)
        # Assert
        assert result.claims[0].status == "verified"

    def test_change_to_the_declared_input_is_stale(self, project):
        # Arrange
        _run(project, self._declared(project, "tail"))
        _claim(project)
        (project / "data" / "b.csv").write_text("x\n10\n21\n")
        # Act
        result = _verify(project)
        # Assert
        assert result.exit_code == STALE_LINEAGE

    def test_declaration_is_kept_on_the_run(self, project):
        # Arrange
        path = str(project / "data" / "b.csv")
        # Act
        sid = _run(project, self._declared(project, "tail"))
        # Assert
        assert _children(sid)[0]["declared_inputs"] == [path]

    def test_declaration_for_another_program_settles_nothing(self, project):
        # Arrange
        _run(project, self._declared(project, "head"))
        _claim(project)
        # Act
        result = _verify(project, strict=True)
        # Assert
        assert result.exit_code == CHILD_PROCESS_UNRECORDED

    def test_plain_record_input_settles_nothing(self, project):
        # Arrange: an unrelated explicit input must not silence the finding
        _run(project, self._declared(project, None))
        _claim(project)
        # Act
        result = _verify(project, strict=True)
        # Assert
        assert result.exit_code == CHILD_PROCESS_UNRECORDED

    def test_declared_exception_reads_exception_instead(self, project):
        # Arrange
        sid = _run(project, _pandas_and_tail(project))
        _claim(project)
        clew.declare_exception(sid, "tail reads b.csv, archived elsewhere")
        # Act
        result = _verify(project, strict=True)
        # Assert
        assert (result.exit_code, "EXCEPTION" in result.warnings) == (0, True)

    def test_config_ignored_program_stays_listed(self, project):
        # Arrange
        _config(project, ignore="tail")
        # Act
        sid = _run(project, lambda: _tail("data/b.csv"))
        # Assert
        assert [(c["program"], c["ignored"]) for c in _children(sid)] == [
            ("tail", "config")
        ]


def _popen_shell():
    return len(os.popen("cat data/b.csv").read())


def _posix_spawn():
    pid = os.posix_spawn("/bin/cat", ["cat", "/dev/null"], {"KEY": "env-value"})
    return os.waitpid(pid, 0)[1]


def _fork():
    pid = os.fork()
    if pid == 0:
        os._exit(0)
    return os.waitpid(pid, 0)[1]


class TestWaysToStartAProcess:
    @pytest.mark.parametrize(
        ("act", "program"),
        [
            (_popen_shell, "sh"),
            (lambda: os.system("cat data/b.csv > /dev/null"), "sh"),
            (_posix_spawn, "cat"),
            (lambda: os.spawnv(os.P_WAIT, "/bin/cat", ["cat", "/dev/null"]), "cat"),
            (_fork, "fork"),
        ],
        ids=["os.popen", "os.system", "os.posix_spawn", "os.spawnv", "os.fork"],
    )
    def test_program_is_recorded(self, project, act, program):
        # Arrange
        expected = [program]
        # Act
        sid = _run(project, act)
        # Assert
        assert _programs(sid) == expected

    @pytest.mark.usefixtures("short_socket_dir")
    @pytest.mark.parametrize("method", multiprocessing.get_all_start_methods())
    def test_multiprocessing_worker_is_recorded(self, project, method):
        # Arrange
        path = str(project / "data" / "b.csv")
        # Act
        sid = _run(project, _pool(method, path))
        # Assert
        assert _programs(sid) == ["multiprocessing"]

    @pytest.mark.usefixtures("short_socket_dir")
    @pytest.mark.parametrize("method", multiprocessing.get_all_start_methods())
    def test_worker_read_is_not_an_input(self, project, method):
        # Arrange: why a FORKED worker is reported too
        path = str(project / "data" / "b.csv")
        # Act
        sid = _run(project, _pool(method, path))
        # Assert
        assert path not in {
            r["file_path"]
            for r in get_db().get_file_records(sid)
            if r["role"] == "input"
        }

    def test_repeated_starts_are_counted(self, project):
        # Arrange
        starts = 3
        # Act
        sid = _run(project, lambda: [_tail("data/b.csv") for _ in range(starts)])
        # Assert
        assert [c["count"] for c in _children(sid)] == [starts]


class TestExclusions:
    def test_clews_own_git_probe_is_not_listed(self, project):
        # Arrange
        root = str(project)
        # Act
        sid = _run(project, lambda: len(str(run_git(root, "status"))))
        # Assert
        assert _children(sid) == []

    def test_uname_is_listed_as_ignored(self, project):
        # Arrange
        command = ["uname", "-p"]
        # Act
        sid = _run(project, lambda: subprocess.run(command).returncode)
        # Assert
        assert [c["ignored"] for c in _children(sid)] == ["reads no project data"]

    def test_project_script_named_like_an_ignored_program_is_reported(self, project):
        # Arrange
        script = project / "uname"
        script.write_text("#!/bin/sh\ncat data/b.csv\n")
        script.chmod(0o755)
        # Act
        sid = _run(project, lambda: subprocess.run([str(script)]).returncode)
        # Assert
        assert _programs(sid) == ["uname"]

    def test_child_of_another_process_is_not_the_runs(self, project):
        # Arrange: nothing is started while the run is open
        subprocess.run([sys.executable, "-c", "pass"], check=True)
        # Act
        sid = _run(project, lambda: len(platform.python_version()))
        # Assert
        assert _children(sid) == []


class TestStoredArguments:
    def test_environment_values_are_not_stored(self, project):
        # Arrange
        value = "env-value"
        # Act
        sid = _run(project, _posix_spawn)
        # Assert
        assert value not in json.dumps(_children(sid))

    @pytest.mark.parametrize(
        "argv",
        [
            ["psql", "postgresql://user:hunter2@host/db"],
            ["tool", "--password", "hunter2"],
            ["tool", "--api-key=hunter2"],
            ["sh", "-c", "DB_PASSWORD=hunter2 tool data.csv"],
            ["curl", "-H", "Authorization: Bearer hunter2"],
        ],
        ids=["url", "flag", "flag-equals", "shell-assignment", "header"],
    )
    def test_credentials_are_masked(self, argv):
        # Arrange
        secret = "hunter2"
        # Act
        stored = " ".join(safe_argv(argv))
        # Assert
        assert secret not in stored

    def test_long_argument_is_truncated(self):
        # Arrange
        argv = ["python", "-c", "x" * 1_000]
        # Act
        stored = safe_argv(argv)
        # Assert
        assert len(stored[2]) == 80


# EOF
