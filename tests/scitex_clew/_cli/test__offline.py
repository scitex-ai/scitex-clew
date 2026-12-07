#!/usr/bin/env python3
"""`clew offline-run {write,validate,ingest}` and `clew verify` over an offline run.

Real store, real files, synthetic data, no mocks. Scenario builders live in
``tests/scitex_clew/_offline/conftest.py``.
"""

from __future__ import annotations

import json

from click.testing import CliRunner
from scitex_clew._cli._main import main as cli

from .._offline.conftest import (  # noqa: F401 - fixtures
    ingested,
    make_manifest,
    project,
    scenario,
    write_file,
)



class TestCli:
    def test_validate_accepts_a_valid_manifest(self, scenario):
        # Arrange
        args = ["offline-run", "validate", str(scenario.manifest), "--json"]
        # Act
        res = CliRunner().invoke(cli, args)
        # Assert
        assert json.loads(res.output)["ok"] is True

    def test_validate_exits_1_on_an_invalid_manifest(self, project):
        # Arrange
        s = make_manifest(project, n_outputs=3)
        # Act
        res = CliRunner().invoke(cli, ["offline-run", "validate", str(s.manifest)])
        # Assert
        assert res.exit_code == 1

    def test_ingest_reports_the_exception_node(self, scenario):
        # Arrange
        args = [
            "offline-run",
            "ingest",
            str(scenario.manifest),
            "--project-root",
            str(scenario.root),
        ]
        # Act
        res = CliRunner().invoke(cli, args)
        # Assert
        assert "(exception)" in res.output

    def test_verify_prints_the_reason(self, ingested):
        # Arrange
        runner = CliRunner()
        # Act
        res = runner.invoke(cli, ["verify"])
        # Assert
        assert "exception: offline-calc_pac" in res.output

    def test_verify_fail_on_exception_exits_25(self, ingested):
        # Arrange
        runner = CliRunner()
        # Act
        res = runner.invoke(cli, ["verify", "--fail-on-exception"])
        # Assert
        assert res.exit_code == 25

    def test_write_command_lists_the_outputs(self, project):
        # Arrange
        write_file(project / "data/raw/a.bin", "a")
        write_file(project / "data/out/b.json", "{}")
        args = [
            "offline-run", "write", "--out", str(project / "m"), "--step", "s",
            "--reason", "remote", "--input", "raw=data/raw", "--output", "out=data/out",
            "--project-root", str(project), "--json",
        ]  # fmt: skip
        # Act
        res = CliRunner().invoke(cli, args)
        # Assert
        assert json.loads(res.output)["counts"]["output"] == 1


# EOF
