#!/usr/bin/env python3
"""A rebase keeps history and refuses only identity clashes (``_rebase_conflicts``).

Two runs record the same output at two roots: the original checkout B (an
older run) and a copy A re-run later with different bytes. Rebasing A onto B
puts both runs' rows on B's path: that is history, kept side by side, and the
producer of the bytes on disk is found by content. Only the same session
recording other bytes at the same path refuses. Nothing is ever hidden.
Real files, the real tracker and a real PostgreSQL store. No mocks.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
import scitex_clew as clew
from click.testing import CliRunner
from scitex_clew._chain._routes import resolve_producer
from scitex_clew._cli import _exit_codes as codes
from scitex_clew._cli._main import main as clew_cli
from scitex_clew._db import get_db, reset_db
from scitex_clew._db._paths import project_root
from scitex_clew._db._rebase_conflicts import format_rebind, plan_rebind
from scitex_clew._db._rebase_store import RebaseConflictError, rebase_store
from scitex_clew._hash import hash_file
from scitex_clew._tracker import set_tracker, start_tracking, stop_tracking

OLD_SID = "2026Y-01M-01D-00h00m00s_Old-main"
NEW_SID = "2026Y-02M-01D-00h00m00s_New-main"
OUT = Path("data") / "result.json"


@pytest.fixture(autouse=True)
def _no_auto_export():
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    set_tracker(None)
    yield
    set_tracker(None)
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _run(root: Path, sid: str, tag: str) -> None:
    """One tracked run writing ``OUT`` (bytes vary with ``tag``) + its claim."""
    with project_root(root):
        tracker = start_tracking(sid, script_path=str(root / "scripts" / "make.py"))
        tracker.record_input(root / "data" / "in.csv")
        (root / OUT).write_text(json.dumps({"n": 2, "run": tag}))
        tracker.record_output(root / OUT)
        stop_tracking()
        clew.add_claim(file_path=str(root / "paper.tex"), claim_type="value",
                       line_number=1, claim_value="2", source_file=str(root / OUT),
                       claim_id="n_rows")  # fmt: skip
    reset_db()


def _two_roots(base: Path, *, rerun_sid: str | None = NEW_SID) -> tuple[Path, Path]:
    """B recorded by the older run; A a copy of B, re-run by ``rerun_sid``."""
    a, b = base / "A", base / "B"
    (b / "data").mkdir(parents=True)
    (b / "scripts").mkdir()
    (b / "data" / "in.csv").write_text("a,b\n1,2\n")
    (b / "scripts" / "make.py").write_text("print('make')\n")
    (b / "paper.tex").write_text("We used 2 rows.\n")
    _run(b, OLD_SID, "old")
    shutil.copytree(b, a, symlinks=True)
    if rerun_sid is not None:
        _run(a, rerun_sid, "new")
    return a, b


def _rebase(a: Path, b: Path, **kwargs) -> dict:
    with project_root(b):
        report = rebase_store(a, b, **kwargs)
    reset_db()
    return report


def _refusal(a: Path, b: Path, **kwargs) -> list[dict]:
    try:
        _rebase(a, b, **kwargs)
    except RebaseConflictError as exc:
        return exc.conflicts
    return []


def _producers(b: Path) -> list[str]:
    with project_root(b):
        found = get_db().find_session_by_file(str(b / OUT), role="output")
    reset_db()
    return sorted(found)


def _claim(b: Path):
    with project_root(b):
        claim = clew.list_claims()[0]
    reset_db()
    return claim


@pytest.fixture
def base(tmp_path):
    return tmp_path.resolve()


class TestHistoryIsKept:
    def test_two_byte_versions_of_one_path_are_not_a_conflict(self, base):
        # Arrange
        a, b = _two_roots(base)
        # Act
        report = _rebase(a, b)
        # Assert
        assert report["conflicts"] == []

    def test_both_runs_stay_recorded_as_producers(self, base):
        # Arrange
        a, b = _two_roots(base)
        _rebase(a, b)
        # Act
        producers = _producers(b)
        # Assert
        assert producers == sorted([NEW_SID, OLD_SID])

    def test_lookup_by_disk_bytes_picks_the_run_that_wrote_them(self, base):
        # Arrange — B now holds the newer run's bytes.
        a, b = _two_roots(base)
        shutil.copy(a / OUT, b / OUT)
        _rebase(a, b)
        # Act
        with project_root(b):
            producer = resolve_producer(get_db(), str(b / OUT), hash_file(b / OUT))
        # Assert
        assert producer == NEW_SID

    def test_verify_is_ok_after_the_rebase(self, base):
        # Arrange
        a, b = _two_roots(base)
        shutil.copy(a / OUT, b / OUT)
        _rebase(a, b)
        # Act
        with project_root(b):
            summary = clew.verify_all_claims()
        # Assert
        assert summary.exit_code == codes.OK

    def test_nothing_is_dropped(self, base):
        # Arrange
        a, b = _two_roots(base)
        # Act
        report = _rebase(a, b, rebind_by_disk=True)
        # Assert
        assert report["dropped"] == []

    def test_untouched_copy_rebases_as_before(self, base):
        # Arrange
        a, b = _two_roots(base, rerun_sid=None)
        # Act
        report = _rebase(a, b)
        # Assert
        assert (report["conflicts"], report["total"]) == ([], 0)


class TestRebindByDisk:
    def test_claim_is_bound_to_the_run_of_the_bytes_on_disk(self, base):
        # Arrange — B keeps the OLDER bytes; the claim is bound to the newer run.
        a, b = _two_roots(base)
        report = _rebase(a, b, rebind_by_disk=True)
        # Act
        claim = _claim(b)
        # Assert
        assert (
            [(c["from_session"], c["to_session"]) for c in report["rebound"]],
            claim.source_session,
            claim.source_hash == hash_file(b / OUT),
        ) == ([(NEW_SID, OLD_SID)], OLD_SID, True)

    def test_without_rebind_the_registrars_binding_stays(self, base):
        # Arrange
        a, b = _two_roots(base)
        _rebase(a, b)
        # Act
        claim = _claim(b)
        # Assert
        assert claim.source_session == NEW_SID

    def test_bytes_no_run_recorded_are_listed_not_rebound(self, base):
        # Arrange
        a, b = _two_roots(base)
        (b / OUT).write_text('{"edited": "by hand"}')
        # Act
        report = _rebase(a, b, rebind_by_disk=True)
        # Assert
        assert [c["reason"] for c in report["not_rebound"]] == [
            "no run recorded the bytes on disk"
        ]


class TestIdentityClash:
    def test_same_session_other_bytes_refuses(self, base):
        # Arrange — A re-ran under the SAME session id with other bytes.
        a, b = _two_roots(base, rerun_sid=OLD_SID)
        # Act
        conflicts = _refusal(a, b)
        # Assert
        assert sorted({(c["key"], c["role"]) for c in conflicts}) == [
            (str(b / OUT), "output")
        ]

    def test_refused_rebase_changes_nothing(self, base):
        # Arrange
        a, b = _two_roots(base, rerun_sid=OLD_SID)
        _refusal(a, b)
        # Act
        claim = _claim(b)
        # Assert
        assert claim.source_file == str(a / OUT)

    def test_dry_run_lists_the_clash_without_raising(self, base):
        # Arrange
        a, b = _two_roots(base, rerun_sid=OLD_SID)
        # Act
        report = _rebase(a, b, dry_run=True)
        # Assert
        assert [c["kind"] for c in report["conflicts"]] == ["file_hash"]


class TestRebaseCli:
    def test_cli_clash_exits_1_with_the_list(self, base):
        # Arrange
        a, b = _two_roots(base, rerun_sid=OLD_SID)
        # Act
        with project_root(b):
            result = CliRunner().invoke(
                clew_cli, ["store", "rebase", "--from", str(a), "--to", str(b)]
            )
        # Assert
        assert (result.exit_code, f"CONFLICT file_hash {b / OUT}" in result.output) == (
            1, True)  # fmt: skip

    def test_cli_json_refusal_carries_conflicts(self, base):
        # Arrange
        a, b = _two_roots(base, rerun_sid=OLD_SID)
        # Act
        with project_root(b):
            result = CliRunner().invoke(
                clew_cli,
                ["store", "rebase", "--from", str(a), "--to", str(b), "--json"],
            )
        # Assert
        assert (result.exit_code, len(json.loads(result.output)["conflicts"])) == (1, 1)

    def test_cli_old_option_name_still_rebinds(self, base):
        # Arrange
        a, b = _two_roots(base)
        # Act
        with project_root(b):
            result = CliRunner().invoke(
                clew_cli,
                ["store", "rebase", "--from", str(a), "--to", str(b),
                 "--resolve-by-disk"],
            )  # fmt: skip
        # Assert
        assert (result.exit_code, f"REBOUND claim n_rows: {NEW_SID} -> {OLD_SID}"
                in result.output) == (0, True)  # fmt: skip


def test_a_rebound_value_nobody_registered_is_flagged(tmp_path):
    # Arrange: the bytes on disk are a run's output, the value belongs to others
    out = tmp_path / "result.json"
    out.write_text("3")
    claim = {"claim_id": "n", "source_file": str(out), "claim_value": "2",
             "source_session": OLD_SID, "source_hash": "0" * 64}  # fmt: skip
    producers = {str(out): [{"session_id": NEW_SID, "hash": hash_file(out)}]}
    # Act
    lines = format_rebind(*plan_rebind([claim], producers))
    # Assert
    assert "VALUE NOT UPDATED: '2'" in lines[0]


def test_a_value_registered_for_the_same_bytes_is_not_replaced(tmp_path):
    # Arrange: the claim already rests on these bytes, under an older run
    out = tmp_path / "result.json"
    out.write_text("3.0")
    claim = {"claim_id": "n", "source_file": str(out), "claim_value": "3.0",
             "source_session": OLD_SID, "source_hash": hash_file(out)}  # fmt: skip
    producers = {str(out): [{"session_id": NEW_SID, "hash": hash_file(out)}]}
    # Act
    changes, _ = plan_rebind([claim], producers, {"n": {**claim, "claim_value": "3"}})
    # Assert
    assert changes[0]["to_value"] == "3.0"


# EOF
