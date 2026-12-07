#!/usr/bin/env python3
"""Offline runs ingested as exception nodes: raw -> offline step -> local session -> claim.

Real store, real files, synthetic data, no mocks. Scenario builders live in
``tests/scitex_clew/_offline/conftest.py``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import scitex_clew as clew

from .conftest import make_manifest, register_claim, run_downstream, sha256_of



class TestClaimThroughOfflineRun:
    def test_claim_set_passes(self, ingested):
        # Arrange
        expected = "OK"
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.exit_name == expected

    def test_claim_reads_exception_not_verified(self, ingested):
        # Arrange
        expected = "exception"
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.claims[0].status == expected

    def test_exception_is_reported_as_a_warning(self, ingested):
        # Arrange
        expected = "EXCEPTION"
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert expected in result.warnings

    def test_claim_carries_the_declared_reason(self, ingested):
        # Arrange
        expected = "GPU PAC on the cluster"
        # Act
        exceptions = clew.verify_all_claims().claims[0].exceptions
        # Assert
        assert expected in exceptions[0]["reason"]

    def test_claim_names_the_offline_node(self, ingested):
        # Arrange
        expected = ingested["session_id"]
        # Act
        exceptions = clew.verify_all_claims().claims[0].exceptions
        # Assert
        assert exceptions[0]["session_id"] == expected

    def test_strict_still_allows_the_exception(self, ingested):
        # Arrange
        expected = "OK"
        # Act
        result = clew.verify_all_claims(strict=True)
        # Assert
        assert result.exit_name == expected

    def test_fail_on_exception_refuses_it_with_exit_25(self, ingested):
        # Arrange
        overrides = {"exception": "error"}
        # Act
        result = clew.verify_all_claims(severity_overrides=overrides)
        # Assert
        assert (result.exit_code, result.exit_name) == (25, "EXCEPTION")

    def test_without_ingest_the_claim_is_plain_verified(self, scenario):
        # Arrange
        register_claim(scenario.root, run_downstream(scenario.root, scenario.output))
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.claims[0].status == "verified"

    def test_ingest_after_the_downstream_run_still_links(self, scenario):
        # Arrange
        register_claim(scenario.root, run_downstream(scenario.root, scenario.output))
        clew.ingest_offline_run(scenario.manifest, project_root=scenario.root)
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.claims[0].status == "exception"

    def test_raw_data_absent_here_keeps_the_claim_exception(self, scenario, ingested):
        # Arrange
        scenario.raw.unlink()  # the raw recordings live only on the cluster
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.claims[0].status == "exception"

    def test_raw_data_absent_here_is_listed_as_declared(self, scenario, ingested):
        # Arrange
        scenario.raw.unlink()
        # Act
        run = clew.run(ingested["session_id"])
        # Assert
        assert [Path(f.path).name for f in run.declared_files] == ["p01.h5"]

    def test_changed_raw_input_present_here_stales_the_claim(self, scenario, ingested):
        # Arrange
        scenario.raw.write_text("tampered")
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.exit_name == "STALE_LINEAGE"

    def test_changed_script_stales_the_claim(self, scenario, ingested):
        # Arrange
        scenario.script.write_text("# edited after the run\n")
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.exit_name == "STALE_LINEAGE"

    def test_reingest_keeps_one_node(self, scenario, ingested):
        # Arrange
        sid = ingested["session_id"]
        # Act
        clew.ingest_offline_run(scenario.manifest, project_root=scenario.root)
        # Assert
        assert [r["session_id"] for r in clew.list_runs()].count(sid) == 1


class TestSizeOnlyInput:
    @pytest.fixture
    def weak(self, project):
        s = make_manifest(project, raw_hash=False)
        summary = clew.ingest_offline_run(s.manifest, project_root=project)
        register_claim(project, run_downstream(project, s.output))
        return s, summary

    def test_size_only_input_is_listed_as_weak(self, weak):
        # Arrange
        _, summary = weak
        # Act
        run = clew.run(summary["session_id"])
        # Assert
        assert [Path(f.path).name for f in run.weak_files] == ["p01.h5"]

    def test_unchanged_size_verifies(self, weak):
        # Arrange
        _, summary = weak
        # Act
        run = clew.run(summary["session_id"])
        # Assert
        assert run.is_verified

    def test_changed_size_stales_the_claim(self, weak):
        # Arrange
        s, _ = weak
        s.raw.write_text("raw-signal-0123456789-and-more")
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.exit_name == "STALE_LINEAGE"


class TestOutsideProjectOutput:
    @pytest.fixture
    def outside(self, project, tmp_path_factory):
        elsewhere = tmp_path_factory.mktemp("scratch") / "control.db"
        row = f"pac_db_random_control,output,{elsewhere},5,,{'0' * 64}"
        s = make_manifest(project, rows_extra=(row,))
        return clew.ingest_offline_run(s.manifest, project_root=project)

    def test_outside_output_is_counted_external(self, outside):
        # Arrange
        summary = outside
        # Act
        n = summary["external_files"]
        # Assert
        assert n == 1

    def test_unreachable_outside_output_does_not_fail_the_run(self, outside):
        # Arrange
        sid = outside["session_id"]
        # Act
        run = clew.run(sid)
        # Assert
        assert run.is_verified

    def test_unreachable_outside_output_is_declared(self, outside):
        # Arrange
        sid = outside["session_id"]
        # Act
        files = [f for f in clew.run(sid).files if f.external]
        # Assert
        assert [f.declared for f in files] == [True]


class TestRunRecord:
    def test_rerun_never_executes_an_offline_run(self, scenario, ingested):
        # Arrange: the script would exit 3 if it were executed
        scenario.script.write_text("raise SystemExit(3)\n")
        # Act
        result = clew.rerun(ingested["session_id"])
        # Assert
        assert (result.provenance, result.level.value) == ("exception", "cache")

    def test_output_row_keeps_its_remote_write_time(self, scenario, ingested):
        # Arrange
        db = clew.get_db()
        target = str(scenario.output.resolve())
        # Act
        rows = db.session_file_records(ingested["session_id"])
        # Assert
        assert [r["recorded_at"][:10] for r in rows if r["file_path"] == target] == [
            "2025-12-01"
        ]

    def test_file_rows_record_the_remote_host(self, scenario, ingested):
        # Arrange
        digest = sha256_of(scenario.output)
        # Act
        hosts = clew.get_db().hosts_for_hash(digest)
        # Assert
        assert "login-1" in hosts

    def test_run_records_the_exception_reason(self, ingested):
        # Arrange
        sid = ingested["session_id"]
        # Act
        run = clew.run(sid)
        # Assert
        assert run.exception_reason.startswith("GPU PAC on the cluster")


# EOF
