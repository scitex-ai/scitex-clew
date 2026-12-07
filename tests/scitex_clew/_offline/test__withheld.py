#!/usr/bin/env python3
"""Withheld inputs: the real config stays private, a redacted stand-in is published.

Real store, real files, synthetic data, no mocks.
"""

from __future__ import annotations

import json

import pytest
import scitex_clew as clew
from click.testing import CliRunner
from scitex_clew._cli._main import main as cli
from scitex_clew._tracker import SessionTracker

from .conftest import register_claim, sha256_of, write_file

REASON = "withheld for privacy (data agreement)"
SID = "2026Y-12M-07D-09h00m00s_PRIV"


@pytest.fixture
def private(project):
    """A run that read a sensitive config; a claim on its result."""
    cfg = write_file(
        project / "config/recordings.yaml", "p01_start: 2011-03-04T09:12\n"
    )
    script = write_file(project / "scripts/analyse.py", "# analysis\n")
    result = project / "results/final.json"
    result.parent.mkdir(parents=True, exist_ok=True)
    tracker = SessionTracker(SID, script_path=str(script))
    tracker.record_input(cfg)
    result.write_text(json.dumps({"effect": {"d": 0.81}}))
    tracker.record_output(result)
    tracker.finalize()
    register_claim(project, result)
    return cfg


def _redact(cfg):
    cfg.write_text("p01_start: REDACTED\n")


class TestDeclareWithheld:
    def test_declaration_marks_the_run_that_read_the_real_bytes(self, private):
        # Arrange
        cfg = private
        # Act
        result = clew.declare_withheld(cfg, REASON)
        # Assert
        assert result["runs"] == [SID]

    def test_real_file_present_keeps_the_claim_verified(self, private):
        # Arrange
        clew.declare_withheld(private, REASON)
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.claims[0].status == "verified"

    def test_redacted_stand_in_makes_the_claim_exception(self, private):
        # Arrange
        clew.declare_withheld(private, REASON)
        _redact(private)
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert (result.exit_name, result.claims[0].status) == ("OK", "exception")

    def test_redacted_stand_in_reports_the_reason(self, private):
        # Arrange
        clew.declare_withheld(private, REASON)
        _redact(private)
        # Act
        exceptions = clew.verify_all_claims().claims[0].exceptions
        # Assert
        assert exceptions[0]["reason"] == f"recordings.yaml withheld: {REASON}"

    def test_absent_real_file_makes_the_claim_exception(self, private):
        # Arrange
        clew.declare_withheld(private, REASON)
        private.unlink()
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.claims[0].status == "exception"

    def test_undeclared_stand_in_stales_the_claim(self, private):
        # Arrange
        _redact(private)
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.exit_name == "STALE_LINEAGE"

    def test_stand_in_input_is_listed_as_withheld(self, private):
        # Arrange
        clew.declare_withheld(private, REASON)
        _redact(private)
        # Act
        run = clew.run(SID)
        # Assert
        assert [f.withheld for f in run.inputs] == [True]

    def test_sha256_can_be_given_where_the_file_is_absent(self, private):
        # Arrange
        digest = sha256_of(private)
        private.unlink()
        # Act
        result = clew.declare_withheld(private, REASON, sha256=digest)
        # Assert
        assert result["runs"] == [SID]

    def test_other_content_is_not_marked(self, private):
        # Arrange
        other = "0" * 64
        # Act
        result = clew.declare_withheld(private, REASON, sha256=other)
        # Assert
        assert result["skipped"] == [SID]

    def test_absent_file_without_sha256_is_refused(self, private):
        # Arrange
        private.unlink()
        # Act
        # Assert
        with pytest.raises(ValueError, match="not here"):
            clew.declare_withheld(private, REASON)

    def test_empty_reason_is_refused(self, private):
        # Arrange
        cfg = private
        # Act
        # Assert
        with pytest.raises(ValueError, match="reason is required"):
            clew.declare_withheld(cfg, " ")

    def test_exported_claim_reads_exception_on_the_published_copy(
        self, private, project
    ):
        # Arrange
        clew.declare_withheld(private, REASON)
        _redact(private)
        clew.verify_all_claims()
        out = project / "claims.json"
        # Act
        clew.export_claims_json(path=out, read_only=False)
        # Assert
        assert json.loads(out.read_text())["claims"][0]["chain_has_exception"] is True

    def test_cli_declares_the_input(self, private):
        # Arrange
        args = ["declare-withheld", str(private), "--reason", REASON, "--json"]
        # Act
        res = CliRunner().invoke(cli, args)
        # Assert
        assert json.loads(res.output)["runs"] == [SID]


# EOF
