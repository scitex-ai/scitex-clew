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
    payload = json.loads(run.stdout)
    verdicts = {c["claim_id"]: c["verdict"] for c in payload["claims"]}
    # Assert: the failing gate's own exit code is kept (never weaker than
    # plain `clew verify --strict`)
    assert (run.returncode, verdicts["n_rows"], verdicts["budget"]) == (
        payload["gate"]["exit_code"],
        "contradicted",
        "unverifiable",
    )


def test_verify_level_exit_matches_plain_strict_gate(tmp_path, isolated_journal):
    # Arrange
    root = build_project(tmp_path / "work", isolated_journal)
    env = child_env(isolated_journal)
    if "PYTHONPATH" in os.environ:
        env["PYTHONPATH"] = os.environ["PYTHONPATH"]

    def clew_verify(*extra):
        return subprocess.run(
            [sys.executable, "-m", "scitex_clew", "verify", "--strict", *extra],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        ).returncode

    # Act
    codes = (clew_verify(), clew_verify("--level", "1"))
    # Assert
    assert codes[0] != 0 and codes[0] == codes[1]
