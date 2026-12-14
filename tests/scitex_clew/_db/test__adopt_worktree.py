#!/usr/bin/env python3
"""A linked worktree's records adopted into the main checkout (``_adopt_worktree``).

A real git repository with a real linked worktree (``git worktree add``):
each checkout has its own provenance scope. Evidence is re-recorded in the
worktree, the branch's output is "merged" into the main checkout, and the
worktree's scope is adopted into the main checkout's. Real files, the real
tracker and a real PostgreSQL store. No mocks.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import scitex_clew as clew
from click.testing import CliRunner
from scitex_clew._cli import _exit_codes as codes
from scitex_clew._cli._main import main as clew_cli
from scitex_clew._db import reset_db
from scitex_clew._db._adopt_worktree import AdoptError, adopt_worktree
from scitex_clew._db._paths import project_root
from scitex_clew._tracker import set_tracker, start_tracking, stop_tracking

MAIN_SID = "2026Y-01M-01D-00h00m00s_Main-main"
WT_SID = "2026Y-02M-01D-00h00m00s_Worktree-main"
OUT = Path("data") / "result.json"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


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


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@example.org", "-c", "user.name=t", *args],
        cwd=cwd, check=True, capture_output=True, timeout=30,
    )  # fmt: skip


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


def _repo(base: Path, *, main_recorded: bool) -> tuple[Path, Path]:
    """A repository and a linked worktree; the worktree re-records ``OUT``."""
    main = base / "repo"
    (main / "data").mkdir(parents=True)
    (main / "scripts").mkdir()
    (main / "data" / "in.csv").write_text("a,b\n1,2\n")
    (main / "scripts" / "make.py").write_text("print('make')\n")
    (main / "paper.tex").write_text("We used 2 rows.\n")
    (main / ".gitignore").write_text(".scitex/\n.worktrees/\ndata/result.json\n")
    _git(main, "init", "-q", "-b", "main")
    _git(main, "add", "-A")
    _git(main, "commit", "-q", "-m", "init")
    _git(main, "worktree", "add", "-q", "-b", "rerun", ".worktrees/rerun")
    wt = main / ".worktrees" / "rerun"
    if main_recorded:
        _run(main, MAIN_SID, "main")
    else:
        with project_root(main):
            clew.list_claims()  # the main checkout's scope exists, empty
        reset_db()
    _run(wt, WT_SID, "worktree")
    return main, wt


def _merge_output(main: Path, wt: Path) -> None:
    """The branch is merged: the main checkout now has the worktree's bytes."""
    shutil.copy(wt / OUT, main / OUT)


def _refusal(wt: Path, **kwargs) -> list[dict]:
    """The conflicts of a refused adoption ([] if it was not refused)."""
    try:
        adopt_worktree(wt, **kwargs)
    except AdoptError as exc:
        return exc.conflicts
    return []


def _main_claim(main: Path):
    with project_root(main):
        claim = clew.list_claims()[0]
    reset_db()
    return claim


@pytest.fixture
def base(tmp_path):
    return tmp_path.resolve()


class TestAdoptWithoutConflict:
    def test_reports_the_moved_run_and_claim(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=False)
        _merge_output(main, wt)
        # Act
        report = adopt_worktree(wt)
        # Assert
        assert report["moved"] == {"runs": [WT_SID], "claims": ["n_rows"],
                                   "citations": []}  # fmt: skip

    def test_main_checkout_verifies_against_the_adopted_run(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=False)
        _merge_output(main, wt)
        adopt_worktree(wt)
        # Act
        with project_root(main):
            summary = clew.verify_all_claims()
            claim = clew.list_claims()[0]
        # Assert
        assert (summary.exit_code, claim.source_session, claim.source_file) == (
            codes.OK, WT_SID, str(main / OUT))  # fmt: skip

    def test_dry_run_writes_nothing(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=False)
        # Act
        report = adopt_worktree(wt, dry_run=True)
        with project_root(main):
            claims = clew.list_claims()
        # Assert
        assert (report["claims"], claims) == (1, [])


class TestAdoptConflict:
    def test_refuses_and_lists_claim_and_path(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True)
        # Act
        conflicts = _refusal(wt)
        # Assert
        assert sorted((c["kind"], c["key"]) for c in conflicts) == [
            ("claim", "n_rows"), ("path", str(main / OUT))]  # fmt: skip

    def test_conflict_names_both_sessions(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True)
        # Act
        report = adopt_worktree(wt, dry_run=True)
        claim = next(c for c in report["conflicts"] if c["kind"] == "claim")
        # Assert
        assert {(s["side"], s["session_id"], bool(s["hash"])) for s in claim["sides"]} == {
            ("worktree", WT_SID, True), ("main", MAIN_SID, True)}  # fmt: skip

    def test_refused_adoption_changes_nothing(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True)
        _refusal(wt)
        # Act
        claim = _main_claim(main)
        # Assert
        assert claim.source_session == MAIN_SID

    def test_resolve_by_disk_keeps_the_merged_bytes(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True)
        _merge_output(main, wt)
        report = adopt_worktree(wt, resolve_by_disk_bytes=True)
        # Act
        with project_root(main):
            summary = clew.verify_all_claims()
            claim = clew.list_claims()[0]
        # Assert
        assert (summary.exit_code, claim.source_session,
                {d["session_id"] for d in report["dropped"]}) == (
            codes.OK, WT_SID, {MAIN_SID})  # fmt: skip

    def test_resolve_by_disk_refuses_bytes_neither_recorded(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True)
        (main / OUT).write_text('{"edited": "by hand"}')
        # Act
        conflicts = _refusal(wt, resolve_by_disk_bytes=True)
        # Assert
        assert {c.get("undecided") for c in conflicts} == {"neither side"}


class TestAdoptCli:
    def test_cli_dry_run_json_lists_conflicts(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True)
        # Act
        result = CliRunner().invoke(clew_cli, ["store", "adopt", "--from-worktree",
                                               str(wt), "--dry-run", "--json"])  # fmt: skip
        # Assert
        assert (result.exit_code, len(json.loads(result.output)["conflicts"])) == (0, 2)

    def test_cli_refuses_with_exit_1(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True)
        # Act
        result = CliRunner().invoke(
            clew_cli, ["store", "adopt", "--from-worktree", str(wt)]
        )
        # Assert
        assert (result.exit_code, "CONFLICT claim n_rows" in result.output) == (1, True)


# EOF
