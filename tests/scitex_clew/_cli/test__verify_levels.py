#!/usr/bin/env python3
"""`clew verify --level N` in a real child process on a real project (no mocks)."""

from __future__ import annotations

import json
import os
import subprocess
import sys

from .._evidence_provider._clew_project import build_project, child_env


def test_verify_level_json_reports_honest_verdicts(tmp_path, isolated_journal):
    # Arrange
    root = build_project(tmp_path / "work", isolated_journal)
    env = child_env(isolated_journal)
    if "PYTHONPATH" in os.environ:
        env["PYTHONPATH"] = os.environ["PYTHONPATH"]
    # Act
    run = subprocess.run(
        [sys.executable, "-m", "scitex_clew", "verify", "--level", "2", "--strict", "--json"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    verdicts = {c["claim_id"]: c["verdict"] for c in json.loads(run.stdout)["claims"]}
    # Assert
    assert (run.returncode, verdicts["n_rows"], verdicts["budget"]) == (
        1,
        "contradicted",
        "unverifiable",
    )
