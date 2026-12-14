#!/usr/bin/env python3
"""Recorded lineage moves with the project directory (``_db/_rebase_store``).

A project is recorded in directory A, then copied / moved / reached through a
symlink, and verified from its new place. Real files, real directory moves,
real symlinks, the real tracker and a real PostgreSQL store. No mocks.
"""

from __future__ import annotations

import json
import logging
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
from scitex_clew._db._rebase_store import (
    ProjectRebaseError,
    marker_path,
    read_marker,
    rebase_store,
    recorded_roots,
    relocated_citation_row,
)
from scitex_clew._tracker import set_tracker, start_tracking, stop_tracking

SID = "2026Y-12M-07D-00h00m00s_Move-main"


@pytest.fixture(autouse=True)
def _no_auto_export():
    """Claims stay in the store; no claims.json is written into the projects."""
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    set_tracker(None)
    yield
    set_tracker(None)
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _record_project(
    root: Path,
    shared: Path | None = None,
    *,
    sid: str = SID,
    claim_id: str | None = None,
    cite_key: str | None = None,
) -> None:
    """One tracked run (input -> output) and one claim on that output, at ``root``.

    ``cite_key`` also registers a citation in ``paper.tex``.
    """
    (root / "data").mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "data" / "in.csv").write_text("a,b\n1,2\n3,4\n")
    script = root / "scripts" / "make.py"
    script.write_text("print('make')\n")
    (root / "paper.tex").write_text("We used 2 rows.\n")
    with project_root(root):
        tracker = start_tracking(sid, script_path=str(script))
        tracker.record_input(root / "data" / "in.csv")
        if shared is not None:
            tracker.record_input(shared)
        out = root / "data" / "result.json"
        out.write_text(json.dumps({"n": 2}))
        tracker.record_output(out)
        stop_tracking()
        clew.add_claim(
            file_path=str(root / "paper.tex"),
            claim_type="value",
            line_number=1,
            claim_value="2",
            source_file=str(out),
            claim_id=claim_id,
        )
        if cite_key is not None:
            clew.add_citation(cite_key, manuscript_file=str(root / "paper.tex"))
    # A fresh process opens the project later: no cached store instances.
    reset_db()


def _verify_from(root: Path):
    with project_root(root):
        summary = clew.verify_all_claims()
        producers = get_db().find_session_by_file(
            str(root / "data" / "result.json"), role="output"
        )
        claims = clew.list_claims()
    return summary, producers, claims


@pytest.fixture
def base(tmp_path):
    return tmp_path.resolve()


class TestProjectMoves:
    def test_copy_then_delete_original_verifies_from_copy(self, base):
        # Arrange — record in A, copy to B, delete A (a container's run dir).
        a, b = base / "A", base / "B"
        _record_project(a)
        shutil.copytree(a, b, symlinks=True)
        shutil.rmtree(a)
        # Act
        summary, producers, claims = _verify_from(b)
        # Assert — the claim verifies at B and its lineage is found at B.
        assert (summary.exit_code, producers, claims[0].source_file) == (
            codes.OK,
            [SID],
            str(b / "data" / "result.json"),
        )

    def test_moved_project_verifies_and_marker_follows(self, base):
        # Arrange — ``mv A B``.
        a, b = base / "A", base / "B"
        _record_project(a)
        os.rename(a, b)
        # Act
        summary, producers, _ = _verify_from(b)
        # Assert
        assert (summary.exit_code, producers, read_marker(b)["project_root"]) == (
            codes.OK,
            [SID],
            str(b),
        )

    def test_old_path_symlinked_to_new_location(self, base):
        # Arrange — move A to C and leave A as a symlink to it. Lookups resolve
        # A/... to C/..., which matched no record before (NO_LINEAGE).
        a, c = base / "A", base / "C"
        _record_project(a)
        os.rename(a, c)
        a.symlink_to(c, target_is_directory=True)
        # Act — work from the symlinked spelling.
        summary, producers, _ = _verify_from(a)
        # Assert
        assert (summary.exit_code, producers) == (codes.OK, [SID])

    def test_copy_reached_through_a_symlinked_root(self, base):
        # Arrange — copy to B, delete A, work from S -> B.
        a, b, s = base / "A", base / "B", base / "S"
        _record_project(a)
        shutil.copytree(a, b, symlinks=True)
        shutil.rmtree(a)
        s.symlink_to(b, target_is_directory=True)
        # Act
        summary, producers, _ = _verify_from(s)
        # Assert
        assert (summary.exit_code, producers) == (codes.OK, [SID])

    def test_external_input_stays_absolute(self, base):
        # Arrange — the run also reads a shared dataset outside the project.
        shared = base / "shared" / "atlas.csv"
        shared.parent.mkdir()
        shared.write_text("x\n1\n")
        a, b = base / "A", base / "B"
        _record_project(a, shared=shared)
        shutil.copytree(a, b, symlinks=True)
        shutil.rmtree(a)
        # Act
        with project_root(b):
            inputs = set(get_db().get_file_hashes(SID, role="input"))
        # Assert — the in-project input moved, the shared one did not.
        assert inputs == {str(b / "data" / "in.csv"), str(shared)}

    def test_copy_beside_its_original_is_left_alone(self, base, caplog):
        # Arrange — both checkouts exist and share one scope.
        a, b = base / "A", base / "B"
        _record_project(a)
        shutil.copytree(a, b, symlinks=True)
        # Act
        with caplog.at_level(logging.WARNING), project_root(b):
            claims = clew.list_claims()
        # Assert — nothing was guessed; the warning names the explicit command.
        assert (
            claims[0].source_file,
            f"clew store rebase --from {a} --to {b}" in caplog.text,
        ) == (str(a / "data" / "result.json"), True)


class TestExplicitRebase:
    def test_store_written_before_the_marker_rebases_explicitly(self, base):
        # Arrange — an older clew wrote no marker; the project then moved.
        a, b = base / "A", base / "B"
        _record_project(a)
        marker_path(a).unlink()
        shutil.copytree(a, b, symlinks=True)
        shutil.rmtree(a)
        with project_root(b):
            before = clew.verify_all_claims().exit_code
            roots = [(r["root"], r["exists"]) for r in recorded_roots()]
            # Act
            report = rebase_store(a)
            reset_db()
            after = clew.verify_all_claims().exit_code
        # Assert — not guessed at first, listed by ``roots``, fixed by rebase.
        assert (before, roots, report["claims"], after) == (
            codes.SOURCE_MISSING,
            [(str(a), False)] + ([(str(b), True)] if len(roots) > 1 else []),
            1,
            codes.OK,
        )

    def test_old_absolute_store_verifies_in_place(self, base):
        # Arrange — no marker (older clew), nothing moved.
        a = base / "A"
        _record_project(a)
        marker_path(a).unlink()
        # Act
        summary, producers, _ = _verify_from(a)
        # Assert
        assert (summary.exit_code, producers) == (codes.OK, [SID])

    def test_cli_rebase_reports_counts_as_json(self, base):
        # Arrange — a copy beside its original (the case clew will not guess).
        a, b = base / "A", base / "B"
        _record_project(a)
        shutil.copytree(a, b, symlinks=True)
        # Act
        with project_root(b):
            result = CliRunner().invoke(
                clew_cli, ["store", "rebase", "--from", str(a), "--json"]
            )
            reset_db()
            summary = clew.verify_all_claims()
        report = json.loads(result.output)
        # Assert — the run, its input + output rows and the claim moved.
        assert (
            result.exit_code,
            report["runs"],
            report["file_hashes"],
            report["claims"],
            report["to"],
            summary.exit_code,
        ) == (0, 1, 2, 1, str(b), codes.OK)

    def test_dry_run_writes_nothing(self, base):
        # Arrange
        a, b = base / "A", base / "B"
        _record_project(a)
        shutil.copytree(a, b, symlinks=True)
        # Act
        with project_root(b):
            report = rebase_store(a, dry_run=True)
            claims = clew.list_claims()
        # Assert — counted, not written.
        assert (report["claims"], claims[0].source_file) == (
            1,
            str(a / "data" / "result.json"),
        )

    def test_mcp_rebase_store_mirrors_the_api(self, base):
        # Arrange — the MCP tool, registered on a real FastMCP server.
        import asyncio

        fastmcp = pytest.importorskip("fastmcp")
        from scitex_clew._mcp import get_tools_sync
        from scitex_clew._mcp.tools.store import register_tools

        server = fastmcp.FastMCP(name="test-clew-store")
        register_tools(server)
        tools = get_tools_sync(server)
        tools = tools if isinstance(tools, dict) else {t.name: t for t in tools}
        a, b = base / "A", base / "B"
        _record_project(a)
        shutil.copytree(a, b, symlinks=True)
        # Act
        with project_root(b):
            out = asyncio.run(
                tools["clew_rebase_store"].fn(old_root=str(a), dry_run=True)
            )
        # Assert
        assert json.loads(out)["claims"] == 1

    def test_new_root_inside_the_old_root_is_refused(self, base):
        # Arrange
        a = base / "A"
        _record_project(a)
        # Act
        with project_root(a):
            # Assert
            with pytest.raises(ProjectRebaseError):
                rebase_store(base, a)


class TestCitationRowRelocation:
    """A citation's checked bib file moves with the project (``check_json``)."""

    OLD, NEW = "/w/wt", "/w/repo"

    def _row(self, check):
        return {
            "cite_key": "Doe2020",
            "manuscript_file": "/w/wt/paper/contents/intro.tex",
            "check_json": check,
        }

    def test_the_checked_bib_file_moves_with_the_manuscript_file(self):
        # Arrange
        row = self._row({"bib_file": "/w/wt/paper/refs.bib", "bib_entry_sha256": "ab"})
        # Act
        payload = relocated_citation_row(row, self.OLD, self.NEW)
        # Assert
        assert payload == {
            "cite_key": "Doe2020",
            "manuscript_file": "/w/repo/paper/contents/intro.tex",
            "check_json": {
                "bib_file": "/w/repo/paper/refs.bib",
                "bib_entry_sha256": "ab",
            },
        }

    def test_a_check_stored_as_json_text_moves_too(self):
        # Arrange
        row = self._row(json.dumps({"bib_file": "/w/wt/refs.bib"}))
        # Act
        payload = relocated_citation_row(row, self.OLD, self.NEW)
        # Assert
        assert json.loads(payload["check_json"]) == {"bib_file": "/w/repo/refs.bib"}

    def test_a_bib_file_outside_the_project_is_kept(self):
        # Arrange
        row = self._row({"bib_file": "/shared/refs.bib"})
        # Act
        payload = relocated_citation_row(row, self.OLD, self.NEW)
        # Assert
        assert "check_json" not in payload

    def test_a_row_outside_the_project_is_unchanged(self):
        # Arrange
        row = {"cite_key": "Doe2020", "manuscript_file": "/x/p.tex", "check_json": None}
        # Act
        payload = relocated_citation_row(row, self.OLD, self.NEW)
        # Assert
        assert payload is None


# EOF
