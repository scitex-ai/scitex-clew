#!/usr/bin/env python3
"""Verification levels + honest verdicts on the real evidence project (no mocks).

The project (see :mod:`._clew_project`) plants one claim per outcome; each
must map to the verdict that says honestly what the check showed: a changed
or unrecorded source is ``unverifiable`` (the link cannot be proven), never
``contradicted``; only a re-read value that differs is ``contradicted``.
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

import scitex_clew as clew
from scitex_clew._cli._main import main as cli_main
from scitex_clew._levels import LEVELS, VERDICTS

#: claim_id -> (verdict, achieved level) under verify_levels(strict=True).
EXPECTED = {
    "auc": ("verified", 2),  # value re-read through its locator
    "accuracy": ("verified", 1),  # link holds, value not re-read
    "n_rows": ("contradicted", 2),  # re-read value differs
    "calib": ("unverifiable", 0),  # no computation recorded
    "budget": ("unverifiable", 0),  # source changed since registration
    "cohort2": ("unverifiable", 0),  # upstream input changed
}


@pytest.fixture(scope="module")
def levels(clew_project):
    with clew.project_root(clew_project):
        return clew.verify_levels(2, strict=True)


def test_each_outcome_gets_its_honest_verdict(levels):
    got = {c["claim_id"]: (c["verdict"], c["achieved_level"]) for c in levels["claims"]}
    assert {k: got[k] for k in EXPECTED} == EXPECTED
    assert levels["ok"] is False
    assert set(levels["counts"]) == set(VERDICTS)


def test_unverifiable_labels_never_call_the_result_wrong(levels):
    budget = next(c for c in levels["claims"] if c["claim_id"] == "budget")
    assert budget["label"]["ja"] == (
        "つながりを確認できません（元資料が変わった）。結果が誤りとは限りません"
    )
    assert "may still be right" in budget["label"]["en"]
    for claim in levels["claims"]:
        assert "壊れ" not in claim["label"]["ja"]


def test_verified_and_contradicted_labels(levels):
    by_id = {c["claim_id"]: c for c in levels["claims"]}
    assert by_id["auc"]["label"]["ja"].startswith("レベル2で確認済み（元資料から値を再読み取り）")
    assert by_id["n_rows"]["label"]["ja"] == "結果が一致しません（元資料の値が記載と異なる）"
    accuracy_steps = {s["level"]: s["status"] for s in by_id["accuracy"]["steps"]}
    assert accuracy_steps == {1: "done", 2: "not_checkable"}


def test_levels_are_recorded_with_time(clew_project, levels):
    with clew.project_root(clew_project):
        history = clew.claim_level_history("auc")
    assert history[0]["level"] == "L2"
    assert history[0]["status"] == "verified"
    assert history[0]["verified_at"]


def test_level_four_is_premium_and_reported_unavailable(clew_project):
    assert LEVELS[3]["premium"] and LEVELS[4]["premium"]
    assert not LEVELS[1]["premium"]
    with clew.project_root(clew_project):
        result = clew.verify_levels(4, strict=True, record=False)
    calib = next(c for c in result["claims"] if c["claim_id"] == "calib")
    statuses = {s["level"]: s["status"] for s in calib["steps"]}
    assert statuses[3] == "skipped" and statuses[4] == "unavailable"


def test_invalid_level_is_refused():
    with pytest.raises(ValueError):
        clew.verify_levels(5)


def test_cli_verify_level_json(clew_project, monkeypatch):
    monkeypatch.chdir(clew_project)
    out = CliRunner().invoke(cli_main, ["verify", "--level", "2", "--strict", "--json"])
    assert out.exit_code == 1, out.output
    payload = json.loads(out.output)
    assert payload["requested_level"] == 2
    assert {c["claim_id"]: c["verdict"] for c in payload["claims"]}["n_rows"] == "contradicted"


def test_evidence_report_carries_the_honest_verdict(by_id):
    assert by_id["budget"]["state"] == "not_supported"  # contract field unchanged
    assert by_id["budget"]["verification"]["verdict"] == "unverifiable"
    assert by_id["auc"]["verification"] == {
        **by_id["auc"]["verification"],
        "verdict": "verified",
        "achieved_level": 2,
    }
    assert by_id["n_rows"]["verification"]["verdict"] == "contradicted"
