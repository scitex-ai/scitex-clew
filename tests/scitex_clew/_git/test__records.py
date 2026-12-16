#!/usr/bin/env python3
"""Runs, claims and stamps record git facts; verify_git tells recommitted from changed.

Real store, real temporary git repositories; no mocks.
"""

from __future__ import annotations

import json
import shutil
import warnings

import pytest
from click.testing import CliRunner

import scitex_clew as clew
from scitex_clew._cli._main import main as cli_main
from scitex_clew._db import get_db
from scitex_clew._tracker import SessionTracker, set_tracker

from ._repo import commit, git, make_repo


@pytest.fixture(autouse=True)
def _reset_tracker():
    yield
    set_tracker(None)


def _run(root, sid="s1"):
    """A recorded run: reads data/input.csv, writes out/result.csv."""
    (root / "out").mkdir(exist_ok=True)
    with clew.project_root(root):
        tracker = SessionTracker(sid, script_path=None)
        tracker.record_input(root / "data" / "input.csv")
        out = root / "out" / "result.csv"
        out.write_text("result,3\n")
        tracker.record_output(out)
        tracker.finalize()
    return out


def _git_meta(root, sid):
    with clew.project_root(root):
        return json.loads(get_db().get_run(sid)["metadata"])["clew_git"]


def _verify(root, sid="s1"):
    with clew.project_root(root):
        return clew.verify_git(sid)


def test_run_records_repo_state_and_per_file_commits(tmp_path):
    root = make_repo(tmp_path)
    head = git(root, "rev-parse", "HEAD")
    _run(root)
    record = _git_meta(root, "s1")
    assert record["root"] == str(root)
    assert record["head"] == head
    assert record["branch"] == "main"
    assert record["dirty"] is False
    assert record["files"]["data/input.csv"] == {"commit": head, "state": "clean"}
    assert record["files"]["out/result.csv"] == {"commit": None, "state": "untracked"}


def test_run_outside_git_records_no_git_fields(tmp_path):
    plain = tmp_path / "plain"
    (plain / "data").mkdir(parents=True)
    (plain / "pyproject.toml").write_text("[project]\nname='p'\n")
    (plain / "data" / "input.csv").write_text("x\n")
    _run(plain, "s_plain")
    with clew.project_root(plain):
        meta = json.loads(get_db().get_run("s_plain")["metadata"])
    assert "clew_git" not in meta
    result = _verify(plain, "s_plain")
    assert result["sessions"][0]["status"] == "not_recorded"
    assert result["ok"] is True


def test_verify_unchanged(tmp_path):
    root = make_repo(tmp_path)
    _run(root)
    result = _verify(root)
    assert result["ok"] is True
    statuses = {f["relative_path"]: f["status"] for f in result["sessions"][0]["files"]}
    assert statuses == {"data/input.csv": "unchanged", "out/result.csv": "unchanged"}


def test_verify_recommitted_when_same_bytes_get_a_new_commit(tmp_path):
    """Committing the output after the run, and amending the input's commit
    (a history rewrite), keep the bytes: recommitted, not changed."""
    root = make_repo(tmp_path)
    old_head = git(root, "rev-parse", "HEAD")
    _run(root)
    git(root, "commit", "-q", "--amend", "-m", "rewritten history")
    commit(root, "add result", "out/result.csv")
    git(root, "reflog", "expire", "--expire=now", "--all")
    git(root, "gc", "-q", "--prune=now")
    result = _verify(root)
    assert result["ok"] is True
    session = result["sessions"][0]
    assert session["status"] == "recommitted"
    assert session["head_moved"] is True
    files = {f["relative_path"]: f for f in session["files"]}
    assert files["out/result.csv"]["status"] == "recommitted"
    assert files["out/result.csv"]["recorded_state"] == "untracked"
    assert files["out/result.csv"]["current_state"] == "clean"
    assert files["data/input.csv"]["status"] == "recommitted"
    assert files["data/input.csv"]["recorded_commit"] == old_head
    assert files["data/input.csv"]["recorded_commit_exists"] is False
    assert result["counts"]["recommitted"] == 2


def test_verify_content_changed_and_missing(tmp_path):
    root = make_repo(tmp_path)
    out = _run(root)
    (root / "data" / "input.csv").write_text("x,y\n1,999\n")
    out.unlink()
    result = _verify(root)
    assert result["ok"] is False
    files = {f["relative_path"]: f["status"] for f in result["sessions"][0]["files"]}
    assert files == {"data/input.csv": "content_changed", "out/result.csv": "missing"}
    assert result["sessions"][0]["status"] == "missing"


def test_verify_follows_a_moved_project(tmp_path):
    """Paths are recorded relative to the repository: after the project is
    moved and clew re-keys its records, the commits still line up."""
    root = make_repo(tmp_path)
    _run(root)
    moved = tmp_path / "moved"
    shutil.move(str(root), str(moved))
    with clew.project_root(moved):
        clew.rebase_store(str(root), str(moved))
    result = _verify(moved)
    files = {f["relative_path"]: f["status"] for f in result["sessions"][0]["files"]}
    assert files == {"data/input.csv": "unchanged", "out/result.csv": "unchanged"}


def test_claim_records_git_and_keeps_caller_metadata_clean(tmp_path):
    root = make_repo(tmp_path)
    (root / "paper.tex").write_text("AUC 0.9\n")
    head = commit(root, "paper", "paper.tex")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        claim = clew.add_claim(
            "paper.tex",
            "value",
            1,
            "0.9",
            claim_id="auc",
            source_file="data/input.csv",
            metadata={"note": "kept"},
            project_root=root,
        )
    assert claim.metadata == {"note": "kept"}
    assert claim.git["head"] == head
    assert claim.git["files"]["paper.tex"] == {"commit": head, "state": "clean"}
    with clew.project_root(root):
        stored = [c for c in clew.list_claims() if c.claim_id == "auc"][0]
    assert stored.metadata == {"note": "kept"}
    assert stored.git["files"]["data/input.csv"]["state"] == "clean"
    assert stored.to_dict()["git"]["head"] == head


def test_claim_metadata_git_key_is_reserved(tmp_path):
    root = make_repo(tmp_path)
    with pytest.raises(ValueError, match="reserved"):
        clew.add_claim("paper.tex", "text", metadata={"clew:git": {}}, project_root=root)


def test_stamp_names_the_commit(tmp_path):
    root = make_repo(tmp_path)
    head = git(root, "rev-parse", "HEAD")
    _run(root)
    with clew.project_root(root):
        stamp = clew.stamp(output_dir=str(tmp_path / "stamps"))
        listed = clew.list_stamps(limit=1)[0]
    assert stamp.metadata["git"]["head"] == head
    assert listed.metadata["git"]["head"] == head


def test_cli_git_state_and_verify(tmp_path, monkeypatch):
    root = make_repo(tmp_path)
    _run(root)
    runner = CliRunner()
    monkeypatch.chdir(root)
    state = runner.invoke(cli_main, ["git", "state", str(root), "--json"])
    assert state.exit_code == 0, state.output
    assert json.loads(state.output)["branch"] == "main"
    ok = runner.invoke(cli_main, ["git", "verify", "s1", "--json"])
    assert ok.exit_code == 0, ok.output
    assert json.loads(ok.output)["counts"]["unchanged"] == 2
    (root / "data" / "input.csv").write_text("changed\n")
    bad = runner.invoke(cli_main, ["git", "verify", "s1"])
    assert bad.exit_code == 1
    assert "content_changed" in bad.output
