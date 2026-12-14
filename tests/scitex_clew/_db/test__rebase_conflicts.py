#!/usr/bin/env python3
"""A rebase that would make rows collide is refused (``_db/_rebase_conflicts``).

Two runs record the same output and the same claim at two roots: the original
checkout B (an older run) and a copy A re-run later with different bytes.
Rebasing A onto B gives B's output two producers. The rebase refuses and
lists the conflict; ``resolve_by_disk_bytes`` keeps the side that recorded
the bytes on disk and reports the side it hides. Real files, the real
tracker and a real PostgreSQL store. No mocks.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
import scitex_clew as clew
from click.testing import CliRunner
from scitex_clew._cli import _exit_codes as codes
from scitex_clew._cli._main import main as clew_cli
from scitex_clew._db import get_db, reset_db
from scitex_clew._db._paths import project_root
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


def _two_roots(base: Path, *, rerun: bool = True) -> tuple[Path, Path]:
    """B recorded by the older run; A a copy of B re-run later (same scope)."""
    a, b = base / "A", base / "B"
    (b / "data").mkdir(parents=True)
    (b / "scripts").mkdir()
    (b / "data" / "in.csv").write_text("a,b\n1,2\n")
    (b / "scripts" / "make.py").write_text("print('make')\n")
    (b / "paper.tex").write_text("We used 2 rows.\n")
    _run(b, OLD_SID, "old")
    shutil.copytree(b, a, symlinks=True)
    if rerun:
        _run(a, NEW_SID, "new")
    return a, b


@pytest.fixture
def base(tmp_path):
    return tmp_path.resolve()


def _refusal(a: Path, b: Path, **kwargs) -> RebaseConflictError:
    try:
        with project_root(b):
            rebase_store(a, b, **kwargs)
    except RebaseConflictError as exc:
        return exc
    raise AssertionError("the rebase was not refused")


class TestRefusedByDefault:
    def test_conflict_names_the_path_and_its_claim(self, base):
        # Arrange
        a, b = _two_roots(base)
        # Act
        conflict = _refusal(a, b).conflicts[0]
        # Assert
        assert (conflict["path"], [c["claim_id"] for c in conflict["claims"]]) == (
            str(b / OUT),
            ["n_rows"],
        )

    def test_conflict_lists_both_sessions_with_hashes(self, base):
        # Arrange
        a, b = _two_roots(base)
        # Act
        rows = _refusal(a, b).conflicts[0]["rows"]
        # Assert
        assert {(r["side"], r["session_id"], bool(r["hash"]), bool(r["recorded_at"]))
                for r in rows} == {("from", NEW_SID, True, True),
                                   ("to", OLD_SID, True, True)}  # fmt: skip

    def test_refused_rebase_changes_nothing(self, base):
        # Arrange
        a, b = _two_roots(base)
        _refusal(a, b)
        # Act
        with project_root(b):
            claim = clew.list_claims()[0]
        # Assert
        assert (claim.source_file, claim.source_session) == (str(a / OUT), NEW_SID)

    def test_cli_refuses_with_the_conflict_list(self, base):
        # Arrange
        a, b = _two_roots(base)
        # Act
        with project_root(b):
            result = CliRunner().invoke(
                clew_cli, ["store", "rebase", "--from", str(a), "--to", str(b)]
            )
        # Assert
        assert (result.exit_code, "n_rows" in result.output,
                OLD_SID in result.output, NEW_SID in result.output) == (
            1, True, True, True)  # fmt: skip

    def test_cli_json_refusal_carries_conflicts(self, base):
        # Arrange
        a, b = _two_roots(base)
        # Act
        with project_root(b):
            result = CliRunner().invoke(
                clew_cli,
                ["store", "rebase", "--from", str(a), "--to", str(b), "--json"],
            )
        # Assert
        assert (result.exit_code, len(json.loads(result.output)["conflicts"])) == (1, 1)

    def test_dry_run_lists_conflicts_without_raising(self, base):
        # Arrange
        a, b = _two_roots(base)
        # Act
        with project_root(b):
            report = rebase_store(a, b, dry_run=True)
        # Assert
        assert [c["path"] for c in report["conflicts"]] == [str(b / OUT)]


class TestResolveByDisk:
    def test_keeps_the_rows_that_recorded_the_bytes_on_disk(self, base):
        # Arrange — B now holds the newer run's bytes.
        a, b = _two_roots(base)
        shutil.copy(a / OUT, b / OUT)
        # Act
        with project_root(b):
            report = rebase_store(a, b, resolve_by_disk_bytes=True)
        # Assert — the older run's row is reported as dropped.
        assert [(r["session_id"], r["side"]) for r in report["dropped"]] == [
            (OLD_SID, "to")
        ]

    def test_verify_is_ok_afterwards(self, base):
        # Arrange
        a, b = _two_roots(base)
        shutil.copy(a / OUT, b / OUT)
        with project_root(b):
            rebase_store(a, b, resolve_by_disk_bytes=True)
            reset_db()
            # Act
            summary = clew.verify_all_claims()
            producers = get_db().find_session_by_file(str(b / OUT), role="output")
        # Assert
        assert (summary.exit_code, producers) == (codes.OK, [NEW_SID])

    def test_claim_on_a_dropped_session_is_rebound(self, base):
        # Arrange — B keeps the OLDER bytes; the claim is bound to the newer run.
        a, b = _two_roots(base)
        with project_root(b):
            report = rebase_store(a, b, resolve_by_disk_bytes=True)
            reset_db()
            # Act
            summary = clew.verify_all_claims()
            claim = clew.list_claims()[0]
        # Assert
        assert (
            [c["rebind_to"] for c in report["rebound"]],
            claim.source_session,
            claim.source_hash == hash_file(b / OUT),
            summary.exit_code,
        ) == ([OLD_SID], OLD_SID, True, codes.OK)

    def test_bytes_recorded_by_neither_side_are_refused(self, base):
        # Arrange
        a, b = _two_roots(base)
        (b / OUT).write_text('{"edited": "by hand"}')
        # Act
        error = _refusal(a, b, resolve_by_disk_bytes=True)
        # Assert
        assert error.conflicts[0]["undecided"] == (
            "neither side recorded the bytes on disk"
        )

    def test_cli_reports_the_dropped_row(self, base):
        # Arrange
        a, b = _two_roots(base)
        shutil.copy(a / OUT, b / OUT)
        # Act
        with project_root(b):
            result = CliRunner().invoke(
                clew_cli,
                ["store", "rebase", "--from", str(a), "--to", str(b),
                 "--resolve-by-disk"],
            )  # fmt: skip
        # Assert
        assert (result.exit_code, f"dropped (hidden): session {OLD_SID}"
                in result.output) == (0, True)  # fmt: skip


class TestNoConflict:
    def test_same_bytes_at_both_roots_rebase_as_before(self, base):
        # Arrange — A is an untouched copy: one recorded output, same bytes.
        a, b = _two_roots(base, rerun=False)
        # Act
        with project_root(b):
            report = rebase_store(a, b)
            reset_db()
            summary = clew.verify_all_claims()
        # Assert
        assert (report["conflicts"], report["dropped"], summary.exit_code) == (
            [],
            [],
            codes.OK,
        )


# EOF
