#!/usr/bin/env python3
"""Tests for scitex_clew._observers._session lifecycle hooks (on_session_start/close)."""

from __future__ import annotations

import subprocess

import pytest

import scitex_clew
import scitex_clew._db as _db_module
from scitex_clew._observers._session import (
    _warn_if_unrecorded_outputs,
    on_session_close,
    on_session_start,
)
from scitex_clew._tracker import get_tracker, set_tracker


@pytest.fixture(autouse=True)
def isolated_db():
    """Reset the tracker singleton after each test."""
    yield
    set_tracker(None)


# ---------------------------------------------------------------------------
# Public API exposure
# ---------------------------------------------------------------------------


class TestPublicAPI:
    def test_on_session_start_exposed_at_top_level(self):
        # Arrange
        expected = on_session_start
        # Act
        actual = scitex_clew.on_session_start
        # Assert
        assert actual is expected

    def test_on_session_close_exposed_at_top_level(self):
        # Arrange
        expected = on_session_close
        # Act
        actual = scitex_clew.on_session_close
        # Assert
        assert actual is expected

    def test_on_session_start_in_all(self):
        # Arrange
        names = scitex_clew.__all__
        # Act
        present = "on_session_start" in names
        # Assert
        assert present

    def test_on_session_close_in_all(self):
        # Arrange
        names = scitex_clew.__all__
        # Act
        present = "on_session_close" in names
        # Assert
        assert present


# ---------------------------------------------------------------------------
# on_session_start
# ---------------------------------------------------------------------------


class TestOnSessionStart:
    @pytest.mark.parametrize(
        ("local_rules", "suffix"),
        [
            (b"# Foreign rules\r\n*.log\r\n", b"*\r\n"),
            (b"*\n!*.json", b"\n*\n"),
        ],
    )
    def test_generated_environment_stays_out_of_git_add(
        self, tmp_path, local_rules, suffix
    ):
        # Arrange
        subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
        session = tmp_path / ".scitex" / "session"
        envs = session / "environments"
        envs.mkdir(parents=True)
        (envs / ".gitignore").write_bytes(local_rules)
        (envs / "snapshot.json").write_text("{}")
        (session / "config.yaml").write_text("{}")
        ignore = session / ".gitignore"
        original = b"# User rules\r\n/environments/\r\n!/environments/\r\n!*.json"
        ignore.write_bytes(original)
        ignore.chmod(0o444)
        # Act
        on_session_start("ignore-environment", metadata={"project_root": str(tmp_path)})
        on_session_close(register=False)
        subprocess.run(
            ["git", "-C", str(tmp_path), "add", ".scitex/session"], check=True
        )
        staged = subprocess.check_output(
            ["git", "-C", str(tmp_path), "diff", "--cached", "--name-only"], text=True
        )
        # Assert
        assert (
            staged.splitlines(),
            ignore.read_bytes(),
            (envs / ".gitignore").read_bytes(),
        ) == (
            [".scitex/session/.gitignore", ".scitex/session/config.yaml"],
            original,
            local_rules + suffix,
        )

    def test_read_only_generated_folder_ignore_stops_hook(self, tmp_path):
        # Arrange
        envs = tmp_path / ".scitex" / "session" / "environments"
        envs.mkdir(parents=True)
        ignore = envs / ".gitignore"
        original = b"*\n!*.json"
        ignore.write_bytes(original)
        ignore.chmod(0o444)
        metadata = {"project_root": str(tmp_path)}
        # Act
        with pytest.raises(PermissionError, match=r"\.gitignore is read-only"):
            # Assert
            on_session_start("read-only-ignore", metadata=metadata)

    def test_tracked_snapshot_fails_git_check_using_its_real_name(self, tmp_path):
        # Arrange
        subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
        envs = tmp_path / ".scitex" / "session" / "environments"
        envs.mkdir(parents=True)
        snapshot = envs / ("a" * 64 + ".json")
        snapshot.write_text("{}")
        subprocess.run(["git", "-C", str(tmp_path), "add", str(snapshot)], check=True)
        metadata = {"project_root": str(tmp_path)}
        # Act
        with pytest.raises(PermissionError, match=snapshot.name):
            # Assert
            on_session_start("tracked-snapshot", metadata=metadata)

    def test_start_opens_tracker(self):
        # Arrange
        set_tracker(None)
        # Act
        on_session_start("sess_hook_001")
        # Assert
        assert get_tracker() is not None

    def test_start_sets_session_id(self):
        # Arrange
        set_tracker(None)
        # Act
        on_session_start("sess_hook_002")
        # Assert
        assert get_tracker().session_id == "sess_hook_002"

    def test_start_opens_run_record_in_db(self):
        # Arrange
        db = _db_module.get_db()
        # Act
        on_session_start("sess_hook_003")
        # Assert
        assert db.get_run("sess_hook_003") is not None

    def test_start_with_script_path_hashes_script(self, tmp_path):
        # Arrange
        script = tmp_path / "run.py"
        script.write_text("print('hello')")
        # Act
        on_session_start("sess_hook_004", script_path=str(script))
        # Assert
        assert get_tracker()._script_hash is not None

    def test_start_does_not_raise_on_normal_args(self):
        # Arrange
        set_tracker(None)
        # Act
        on_session_start("sess_hook_005")
        # Assert
        assert get_tracker().session_id == "sess_hook_005"


# ---------------------------------------------------------------------------
# on_session_close
# ---------------------------------------------------------------------------


class TestOnSessionClose:
    def test_close_clears_tracker(self):
        # Arrange
        on_session_start("sess_hook_010")
        # Act
        on_session_close()
        # Assert
        assert get_tracker() is None

    def test_close_finalizes_run_status(self):
        # Arrange
        on_session_start("sess_hook_011")
        # Act
        on_session_close(status="success")
        # Assert
        assert _db_module.get_db().get_run("sess_hook_011")["status"] == "success"

    def test_close_computes_combined_hash(self):
        # Arrange
        on_session_start("sess_hook_012")
        # Act
        on_session_close()
        # Assert
        assert _db_module.get_db().get_run("sess_hook_012")["combined_hash"]

    def test_close_propagates_status(self):
        # Arrange
        on_session_start("sess_hook_013")
        # Act
        on_session_close(status="failed", exit_code=1)
        # Assert
        assert _db_module.get_db().get_run("sess_hook_013")["status"] == "failed"

    def test_close_with_no_active_session_is_noop(self):
        # Arrange
        set_tracker(None)
        # Act
        on_session_close()
        # Assert
        assert get_tracker() is None


# ---------------------------------------------------------------------------
# start → record → close round trip
# ---------------------------------------------------------------------------


class TestStartCloseRoundTrip:
    def test_full_lifecycle_finalizes_with_success_status(self, tmp_path):
        # Arrange
        data = tmp_path / "data.csv"
        data.write_text("a,b\n1,2")
        out = tmp_path / "result.csv"
        out.write_text("done")
        # Act
        on_session_start("sess_hook_020")
        tracker = get_tracker()
        tracker.record_input(data)
        tracker.record_output(out)
        on_session_close(status="success")
        # Assert
        assert _db_module.get_db().get_run("sess_hook_020")["status"] == "success"

    def test_full_lifecycle_finalizes_with_combined_hash(self, tmp_path):
        # Arrange
        data = tmp_path / "data.csv"
        data.write_text("a,b\n1,2")
        out = tmp_path / "result.csv"
        out.write_text("done")
        # Act
        on_session_start("sess_hook_021")
        tracker = get_tracker()
        tracker.record_input(data)
        tracker.record_output(out)
        on_session_close(status="success")
        # Assert
        assert _db_module.get_db().get_run("sess_hook_021")["combined_hash"]

    def test_combined_hash_reflects_recorded_files(self, tmp_path):
        # Arrange
        data = tmp_path / "data.csv"
        data.write_text("payload")
        on_session_start("sess_hook_022")
        get_tracker().record_input(data)
        on_session_close()
        on_session_start("sess_hook_023")
        on_session_close()
        db = _db_module.get_db()
        # Act
        h_with = db.get_run("sess_hook_022")["combined_hash"]
        h_without = db.get_run("sess_hook_023")["combined_hash"]
        # Assert
        assert h_with != h_without
