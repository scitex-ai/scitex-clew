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
from scitex_dev.store import ANY_REVISION
from scitex_clew._chain._routes import resolve_producer
from scitex_clew._cli import _exit_codes as codes
from scitex_clew._cli._main import main as clew_cli
from scitex_clew._db import get_db, reset_db
from scitex_clew._db._adopt_worktree import (
    AdoptError,
    adopt_worktree,
    format_adopt_report,
)
from scitex_clew._db._paths import project_root
from scitex_clew._hash import hash_file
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


def _run(root: Path, sid: str, tag: str, value: str = "2") -> None:
    """One tracked run writing ``OUT`` (bytes vary with ``tag``) + its claim."""
    with project_root(root):
        tracker = start_tracking(sid, script_path=str(root / "scripts" / "make.py"))
        tracker.record_input(root / "data" / "in.csv")
        (root / OUT).write_text(json.dumps({"n": int(value), "run": tag}))
        tracker.record_output(root / OUT)
        stop_tracking()
        clew.add_claim(file_path=str(root / "paper.tex"), claim_type="value",
                       line_number=1, claim_value=value, source_file=str(root / OUT),
                       claim_id="n_rows")  # fmt: skip
    reset_db()


def _repo(
    base: Path, *, main_recorded: bool, wt_sid: str = WT_SID, wt_value: str = "2"
) -> tuple[Path, Path]:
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
    _run(wt, wt_sid, "worktree", wt_value)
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
    def test_reports_the_copied_run_and_claim(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=False)
        _merge_output(main, wt)
        # Act
        report = adopt_worktree(wt)
        # Assert
        assert report["copied"] == {"runs": [WT_SID], "claims": ["n_rows"],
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


class TestTheOrderOfAdoptedRuns:
    """The copy has new write moments; those of the original are still there."""

    def _adopted(self, base):
        """Two runs of an older version of Clew, minutes apart, both adopted."""
        main, wt = _repo(base, main_recorded=False, wt_sid="first")
        _run(wt, "second", "worktree")
        with project_root(wt):
            db = get_db()
            for sid in ("first", "second"):
                meta = json.loads(db._runs.get((sid,)).values["metadata"] or "{}")
                meta.pop("clew_clock", None)
                meta["project_root"] = str(wt)  # as a session records it
                db._runs.put({"session_id": sid, "metadata": json.dumps(meta)},
                             expected_revision=ANY_REVISION)  # fmt: skip
        reset_db()
        _merge_output(main, wt)
        adopt_worktree(wt)
        return main

    def test_is_known_from_the_original(self, base):
        # Arrange
        main = self._adopted(base)
        # Act
        with project_root(main):
            chain = clew.verify_chain(main / OUT)
        # Assert
        assert ([r.session_id for r in chain.runs], chain.order_notes) == (
            ["second"], [])  # fmt: skip

    def test_is_known_in_the_list_of_runs_too(self, base):
        # Arrange
        main = self._adopted(base)
        # Act
        with project_root(main):
            runs = get_db().list_runs()
        # Assert
        assert [r["started_at"].when.exact for r in runs] == [True, True]

    @pytest.mark.parametrize(
        "other",
        [{"combined_hash": "0" * 64}, {"script_hash": "0" * 64},
         {"script_path": "/elsewhere/make.py"}, {"finished_at": None}],
        ids=["other files", "other script", "other place", "not ended"],
    )  # fmt: skip
    def test_a_run_that_differs_is_not_the_original(self, base, other):
        # Arrange: same session id and start, but not the same run
        main = self._adopted(base)
        with project_root(main.parent / "repo" / ".worktrees" / "rerun"):
            db = get_db()
            for sid in ("first", "second"):
                db._runs.put({"session_id": sid, **other},
                             expected_revision=ANY_REVISION)  # fmt: skip
        reset_db()
        # Act
        with project_root(main):
            chain = clew.verify_chain(main / OUT)
        # Assert
        assert "not certain" in "".join(chain.order_notes)

    def test_without_the_original_the_note_stays(self, base):
        # Arrange: the same two copies, from a store that is not this one
        main = self._adopted(base)
        with project_root(main):
            db = get_db()
            for store in (db._runs, db._file_hashes):
                for row in store.rows():
                    sid = row.values["session_id"]
                    store.put({**row.values, "session_id": f"{sid} from elsewhere"},
                              expected_revision=ANY_REVISION)  # fmt: skip
                    key = (sid,) if store is db._runs else (
                        sid, row.values["file_path"], row.values["role"])  # fmt: skip
                    store.hide(key, expected_revision=ANY_REVISION)
            # Act
            chain = clew.verify_chain(main / OUT)
        # Assert
        assert "not certain" in "".join(chain.order_notes)


class TestHistoryIsKept:
    def test_older_main_run_of_the_same_path_is_not_a_conflict(self, base):
        # Arrange — both checkouts recorded OUT, with different bytes.
        main, wt = _repo(base, main_recorded=True)
        # Act
        report = adopt_worktree(wt)
        # Assert
        assert (report["conflicts"], report["copied"]["runs"]) == ([], [WT_SID])

    def test_adopt_keeps_both_byte_versions(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True)
        adopt_worktree(wt)
        # Act
        with project_root(main):
            producers = get_db().find_session_by_file(str(main / OUT), role="output")
        # Assert
        assert sorted(producers) == [MAIN_SID, WT_SID]

    def test_lookup_by_disk_bytes_picks_the_merged_run(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True)
        _merge_output(main, wt)
        adopt_worktree(wt)
        # Act
        with project_root(main):
            producer = resolve_producer(get_db(), str(main / OUT), hash_file(main / OUT))
        # Assert
        assert producer == WT_SID

    def test_existing_main_claim_is_kept_and_reported(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True)
        report = adopt_worktree(wt)
        # Act
        claim = _main_claim(main)
        # Assert
        assert ([c["claim_id"] for c in report["claims_kept"]], claim.source_session) == (
            ["n_rows"], MAIN_SID)  # fmt: skip

    def test_rebind_by_disk_binds_the_claim_to_the_merged_run(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True)
        _merge_output(main, wt)
        report = adopt_worktree(wt, rebind_by_disk=True)
        # Act
        with project_root(main):
            summary = clew.verify_all_claims()
            claim = clew.list_claims()[0]
        # Assert
        assert (summary.exit_code, claim.source_session,
                [(c["from_session"], c["to_session"]) for c in report["rebound"]]) == (
            codes.OK, WT_SID, [(MAIN_SID, WT_SID)])  # fmt: skip

    def test_rebind_by_disk_takes_the_value_registered_for_those_bytes(self, base):
        # Arrange: the re-run counts 3 rows; the main claim still says 2
        main, wt = _repo(base, main_recorded=True, wt_value="3")
        _merge_output(main, wt)
        # Act
        adopt_worktree(wt, rebind_by_disk=True)
        # Assert
        assert _main_claim(main).claim_value == "3"

    def test_dry_run_previews_the_new_value(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True, wt_value="3")
        _merge_output(main, wt)
        # Act
        lines = format_adopt_report(
            adopt_worktree(wt, rebind_by_disk=True, dry_run=True)
        )
        # Assert
        assert any("REBOUND" in x and "value '2' -> '3'" in x for x in lines), lines

    def test_nothing_is_dropped(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True)
        _merge_output(main, wt)
        # Act
        report = adopt_worktree(wt, rebind_by_disk=True)
        # Assert
        assert report["dropped"] == []


class TestIdentityClash:
    def test_same_session_other_bytes_refuses(self, base):
        # Arrange — the worktree re-ran under the main run's session id.
        main, wt = _repo(base, main_recorded=True, wt_sid=MAIN_SID)
        # Act
        conflicts = _refusal(wt)
        # Assert
        assert [(c["kind"], c["key"], c["role"]) for c in conflicts] == [
            ("file_hash", str(main / OUT), "output")]  # fmt: skip

    def test_refused_adoption_changes_nothing(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True, wt_sid=MAIN_SID)
        _refusal(wt)
        # Act
        with project_root(main):
            hashes = get_db().get_file_hashes(MAIN_SID, role="output")
        # Assert
        assert hashes == {str(main / OUT): hash_file(main / OUT)}

    def test_dry_run_reports_copies_and_refusals(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True, wt_sid=MAIN_SID)
        # Act
        report = adopt_worktree(wt, dry_run=True)
        # Assert
        assert (len(report["conflicts"]), report["copied"], len(report["claims_kept"])) == (
            1, {"runs": [], "claims": [], "citations": []}, 1)  # fmt: skip


class TestAdoptCli:
    def test_cli_dry_run_json_lists_clashes(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True, wt_sid=MAIN_SID)
        # Act
        result = CliRunner().invoke(clew_cli, ["store", "adopt", "--from-worktree",
                                               str(wt), "--dry-run", "--json"])  # fmt: skip
        # Assert
        assert (result.exit_code, len(json.loads(result.output)["conflicts"])) == (0, 1)

    def test_cli_refuses_with_exit_1(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True, wt_sid=MAIN_SID)
        # Act
        result = CliRunner().invoke(
            clew_cli, ["store", "adopt", "--from-worktree", str(wt)]
        )
        # Assert
        assert (result.exit_code, "CONFLICT file_hash" in result.output) == (1, True)

    def test_cli_reports_copies_and_kept_claims(self, base):
        # Arrange
        main, wt = _repo(base, main_recorded=True)
        # Act
        result = CliRunner().invoke(
            clew_cli, ["store", "adopt", "--from-worktree", str(wt)]
        )
        # Assert
        assert (result.exit_code, f"copied run: {WT_SID}" in result.output,
                "kept main claim n_rows" in result.output) == (0, True, True)  # fmt: skip


# EOF
