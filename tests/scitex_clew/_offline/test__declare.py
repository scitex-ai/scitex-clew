#!/usr/bin/env python3
"""A run recorded on another machine, merged into the project store, then declared an exception.

The first-class path for computation elsewhere: the cluster records into a
Clew store of its own (or the project's, over a reachable DSN), its records
are merged into the project store with ``records import --rebase
CLUSTER_ROOT=LOCAL_ROOT``, and a step that cannot be re-run here is declared
an exception with a reason. Real store, real files, synthetic data.
"""

from __future__ import annotations

import json
import os
import shutil
from contextlib import contextmanager

import pytest
import scitex_clew as clew
from click.testing import CliRunner
from scitex_clew._cli._main import main as cli
from scitex_clew._db import reset_db
from scitex_clew._exchange._records import build_records, import_records
from scitex_clew._tracker import SessionTracker

from .conftest import register_claim, run_downstream, write_file

REASON = "GPU computation is heavy; rerunning it under Clew is impractical"
GPU_SID = "2026Y-12M-01D-10h00m00s_GPU1"


@contextmanager
def _scope(name: str):
    prev = {
        k: os.environ.get(k)
        for k in ("SCITEX_CLEW_PROJECT", "SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    }
    os.environ["SCITEX_CLEW_PROJECT"] = name
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    reset_db()
    try:
        yield
    finally:
        reset_db()
        for key, value in prev.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


@pytest.fixture
def merged(tmp_path):
    """GPU run recorded on the 'cluster', merged into the local project; claim downstream."""
    cluster, local = tmp_path / "cluster", tmp_path / "local"
    raw = write_file(cluster / "data/raw/rec.h5", "raw-recording")
    script = write_file(cluster / "scripts/gpu_pac.py", "# heavy GPU job\n")
    out = write_file(cluster / "data/pac/summary.json", json.dumps({"pac": 0.42}))
    with _scope("cluster-proj"), clew.project_root(cluster):
        tracker = SessionTracker(GPU_SID, script_path=str(script))
        tracker.record_input(raw)
        tracker.record_output(out)
        tracker.finalize()
        document = build_records("cluster-proj")
    # Here: the code checkout and the step's output, not the raw recording.
    write_file(local / "scripts/gpu_pac.py", script.read_text())
    (local / "data/pac").mkdir(parents=True)
    shutil.copy2(out, local / "data/pac/summary.json")
    with _scope("local-proj"), clew.project_root(local):
        import_records(
            document, project="local-proj", rebase=[(str(cluster), str(local))]
        )
        register_claim(local, run_downstream(local, local / "data/pac/summary.json"))
        yield local


class TestDeclareException:
    def test_undeclared_run_with_raw_data_elsewhere_stales_the_claim(self, merged):
        # Arrange
        root = merged
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.exit_name == "STALE_LINEAGE"

    def test_declared_run_passes_the_claim(self, merged):
        # Arrange
        clew.declare_exception(GPU_SID, REASON)
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.exit_name == "OK"

    def test_declared_run_makes_the_claim_exception(self, merged):
        # Arrange
        clew.declare_exception(GPU_SID, REASON)
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.claims[0].status == "exception"

    def test_declared_reason_is_reported(self, merged):
        # Arrange
        clew.declare_exception(GPU_SID, REASON)
        # Act
        exceptions = clew.verify_all_claims().claims[0].exceptions
        # Assert
        assert [e["reason"] for e in exceptions] == [REASON]

    def test_changed_output_present_here_still_fails(self, merged):
        # Arrange
        clew.declare_exception(GPU_SID, REASON)
        (merged / "data/pac/summary.json").write_text("{}")
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.exit_name != "OK"

    def test_empty_reason_is_refused(self, merged):
        # Arrange
        sid = GPU_SID
        # Act
        # Assert
        with pytest.raises(ValueError, match="reason is required"):
            clew.declare_exception(sid, "  ")

    def test_unknown_run_is_refused(self, merged):
        # Arrange
        sid = "no-such-run"
        # Act
        # Assert
        with pytest.raises(LookupError):
            clew.declare_exception(sid, REASON)

    def test_dry_run_changes_nothing(self, merged):
        # Arrange
        clew.declare_exception(GPU_SID, REASON, dry_run=True)
        # Act
        run = clew.run(GPU_SID)
        # Assert
        assert run.provenance == "tracked"

    def test_rerun_never_executes_a_declared_run(self, merged):
        # Arrange: the script would exit 3 if it were executed
        clew.declare_exception(GPU_SID, REASON)
        (merged / "scripts/gpu_pac.py").write_text("raise SystemExit(3)\n")
        # Act
        result = clew.rerun(GPU_SID)
        # Assert
        assert result.level.value == "cache"

    def test_cli_declares_the_run(self, merged):
        # Arrange
        args = ["declare-exception", GPU_SID, "--reason", REASON, "--json"]
        # Act
        res = CliRunner().invoke(cli, args)
        # Assert
        assert json.loads(res.output)["previous_provenance"] == "tracked"


# EOF
