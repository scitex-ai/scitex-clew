#!/usr/bin/env python3
"""The software environment is reported beside a claim's verdict, not as it.

clew's ENV_NOT_REPRODUCIBLE means "nothing recorded is false": the values,
hashes and lineage hold, only re-installing the imported distributions from
an index might run other code. The reader-facing evidence report verifies
strictly with that pattern at WARNING, keeps a verified claim ``supported``
and states its environment. ``clew verify --strict`` (the DONE gate) still
fails on it. Real types and real severity resolution; no mocks.
"""

from __future__ import annotations

from pathlib import Path

from scitex_clew._claim._model import ClaimVerification
from scitex_clew._cli._exit_codes import (
    ENV_NOT_REPRODUCIBLE,
    Severity,
    resolve_severity,
)
from scitex_clew._evidence_provider._report import ENVIRONMENT_AS_NOTE, _entry

FINDING = {
    "distribution": "figrecipe",
    "version": "0.47.7",
    "kind": "local_build",
    "message": "installed from a local directory (editable), not a package index",
    "runs": ["2026Y-12M-06D-00h00m00s_abcd"],
}


def _row(outcome="OK", environment=(FINDING,)):
    return ClaimVerification(
        claim_id="sample_response_max",
        location="paper/abstract.tex:L6",
        claim_value="7.9",
        status="verified",
        source_file=None,
        source_session=None,
        source_verified=True,
        chain_verified=True,
        outcome=outcome,
        severity="ok",
        details=[],
        environment=list(environment),
    )


def _report_entry(tmp_path, **row):
    return _entry(_row(**row), None, Path(tmp_path), with_graph=False)


def test_verified_claim_with_editable_imports_stays_supported(tmp_path):
    # Arrange
    entry = _report_entry(tmp_path)
    # Act
    state = entry["state"]
    # Assert
    assert state == "supported"


def test_entry_says_the_environment_is_not_reproducible_from_an_index(tmp_path):
    # Arrange
    entry = _report_entry(tmp_path)
    # Act
    reproducible = entry["environment"]["reproducible_from_index"]
    # Assert
    assert reproducible is False


def test_entry_names_each_non_reproducible_distribution(tmp_path):
    # Arrange
    entry = _report_entry(tmp_path)
    # Act
    names = [f["distribution"] for f in entry["environment"]["findings"]]
    # Assert
    assert names == ["figrecipe"]


def test_supported_reason_carries_the_environment_note(tmp_path):
    # Arrange
    entry = _report_entry(tmp_path)
    # Act
    reason = entry["reason"]
    # Assert
    assert "package index" in reason


def test_details_list_the_environment_finding(tmp_path):
    # Arrange
    entry = _report_entry(tmp_path)
    # Act
    details = entry["details"]
    # Assert
    assert any(d.startswith("environment: figrecipe==0.47.7") for d in details)


def test_reproducible_environment_adds_no_environment_block(tmp_path):
    # Arrange
    entry = _report_entry(tmp_path, environment=())
    # Act
    present = "environment" in entry
    # Assert
    assert present is False


def test_failed_claim_keeps_its_own_verdict(tmp_path):
    # Arrange
    entry = _report_entry(tmp_path, outcome="HASH_MISMATCH")
    # Act
    state = entry["state"]
    # Assert
    assert state == "not_supported"


def test_report_severity_keeps_the_environment_a_warning_under_strict(tmp_path):
    # Arrange
    overrides = ENVIRONMENT_AS_NOTE
    # Act
    severities = resolve_severity(start=tmp_path, strict=True, overrides=overrides)
    # Assert
    assert severities[ENV_NOT_REPRODUCIBLE] == Severity.WARNING


def test_real_report_keeps_a_verified_claim_supported_whatever_the_env(clew_project):
    # Arrange: the strictest project policy -- the environment as an error --
    # on a real project whose runs used this interpreter (editable or wheel).
    from scitex_clew._evidence_provider import build_evidence_report

    config = clew_project / ".scitex" / "clew" / "config.yaml"
    config.write_text("verify:\n  severity:\n    env_not_reproducible: error\n")
    # Act
    report = build_evidence_report(clew_project, ["auc"], {"with_graphs": False})
    # Assert
    assert report["claims"][0]["state"] == "supported"


def test_strict_gate_still_fails_on_the_environment(tmp_path):
    # Arrange
    strict = True
    # Act
    severities = resolve_severity(start=tmp_path, strict=strict)
    # Assert
    assert severities[ENV_NOT_REPRODUCIBLE] == Severity.ERROR


# EOF
