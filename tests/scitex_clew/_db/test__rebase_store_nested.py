#!/usr/bin/env python3
"""``clew store rebase`` adopts a nested checkout into its parent.

Records an older clew (0.41-0.56) wrote from linked worktrees kept inside the
main checkout (``<repo>/.worktrees/<name>``) landed in the main checkout's
scope, keyed under the worktree's paths. ``clew store rebase --from
<repo>/.worktrees/<name> --to <repo>`` repairs them. Real git repositories,
the real tracker and a real PostgreSQL store. No mocks.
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
from scitex_clew._db import get_db, reset_db
from scitex_clew._db._paths import project_root
from scitex_clew._db._rebase_store import ProjectRebaseError, rebase_store
from scitex_clew._db._scope import PROJECT_SCOPE_ENV, resolve_project_scope
from tests.scitex_clew._db.test__rebase_store import (  # noqa: F401 - autouse fixture
    SID,
    _no_auto_export,
    _record_project,
)


@pytest.fixture
def base(tmp_path):
    return tmp_path.resolve()


SID_WT = "2026Y-12M-07D-00h00m01s_Move-wt"
SID_WT2 = "2026Y-12M-07D-00h00m02s_Move-wt2"


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=clew-test",
            "-c",
            "user.email=clew-test@example.invalid",
            "-c",
            "init.defaultBranch=main",
            *args,
        ],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


def _state() -> dict:
    """Every path-bearing record of the scope, as plain comparable values."""
    db = get_db()
    return {
        "scripts": {s: db.get_run(s)["script_path"] for s in (SID, SID_WT, SID_WT2)},
        "hashes": {s: db.get_file_hashes(s) for s in (SID, SID_WT, SID_WT2)},
        "claims": {
            c.claim_id: (c.file_path, c.source_file, c.status, c.source_hash)
            for c in clew.list_claims()
        },
        "citations": {c.cite_key: c.manuscript_file for c in clew.list_citations()},
    }


@pytest.fixture
def nested(base):
    """A git repo recorded at its root, plus two linked worktrees INSIDE it
    (``<repo>/.worktrees/wt`` and the sibling ``<repo>/.worktrees/wt2``, the
    Claude Code layout), each with its own run, claim and citation, all in
    the main checkout's scope — the state clew 0.41-0.56 left (it shared
    that scope with linked worktrees). A worktree now has its own scope, so
    the sharing is pinned explicitly with ``$SCITEX_CLEW_PROJECT``."""
    if shutil.which("git") is None:
        pytest.skip("needs git")
    repo = base / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text("[project]\nname = 'paper'\n")
    _git(repo, "init", "-q")
    _git(repo, "add", "pyproject.toml")
    _git(repo, "commit", "-q", "-m", "init")
    _record_project(repo, claim_id="n_main", cite_key="main2026")
    with project_root(repo):
        main_scope = resolve_project_scope()
    wt, wt2 = repo / ".worktrees" / "wt", repo / ".worktrees" / "wt2"
    previous = os.environ.get(PROJECT_SCOPE_ENV)
    os.environ[PROJECT_SCOPE_ENV] = main_scope
    try:
        for path, sid, tag in ((wt, SID_WT, "wt"), (wt2, SID_WT2, "wt2")):
            _git(repo, "worktree", "add", "-q", "-b", tag, str(path))
            _record_project(path, sid=sid, claim_id=f"n_{tag}", cite_key=f"{tag}2026")
    finally:
        if previous is None:
            os.environ.pop(PROJECT_SCOPE_ENV, None)
        else:
            os.environ[PROJECT_SCOPE_ENV] = previous
        reset_db()
    return repo, wt, wt2


class TestNestedWorktreeAdoptedByItsParent:
    """``clew store rebase --from <repo>/.worktrees/wt --to <repo>``."""

    def test_worktree_records_move_to_the_parent(self, nested):
        # Arrange
        repo, wt, wt2 = nested
        with project_root(repo):
            before = _state()
            # Act
            report = rebase_store(wt, repo)
            reset_db()
            after = _state()
        # Assert — only the wt records move (OLD prefix -> NEW prefix);
        # hashes, statuses and the parent's and wt2's records are kept.
        moved = dict(before)
        moved["scripts"] = {**before["scripts"], SID_WT: str(repo / "scripts/make.py")}
        moved["hashes"] = {
            **before["hashes"],
            SID_WT: {
                str(repo / p[len(str(wt)) + 1 :]): h
                for p, h in before["hashes"][SID_WT].items()
            },
        }
        moved["claims"] = {
            **before["claims"],
            "n_wt": (
                str(repo / "paper.tex"),
                str(repo / "data" / "result.json"),
                *before["claims"]["n_wt"][2:],
            ),
        }
        moved["citations"] = {**before["citations"], "wt2026": str(repo / "paper.tex")}
        counts = tuple(
            report[k] for k in ("runs", "file_hashes", "claims", "citations")
        )
        assert (counts, after) == ((1, 2, 1, 1), moved)

    def test_parent_verifies_after_the_worktree_is_deleted(self, nested):
        # Arrange — the worktree's claims are SOURCE_MISSING once it is gone.
        repo, wt, _ = nested
        _git(repo, "worktree", "remove", "--force", str(wt))
        with project_root(repo):
            before = clew.verify_all_claims().exit_code
            # Act
            rebase_store(wt, repo)
            reset_db()
            after = clew.verify_all_claims().exit_code
        # Assert
        assert (before, after) == (codes.SOURCE_MISSING, codes.OK)

    def test_rebase_is_idempotent(self, nested):
        # Arrange
        repo, wt, _ = nested
        with project_root(repo):
            rebase_store(wt, repo)
            reset_db()
            once = _state()
            # Act
            again = rebase_store(wt, repo)
            reset_db()
            twice = _state()
        # Assert
        assert (again["total"], twice) == (0, once)

    def test_dry_run_changes_nothing(self, nested):
        # Arrange
        repo, wt, _ = nested
        with project_root(repo):
            before = _state()
            # Act
            report = rebase_store(wt, repo, dry_run=True)
            reset_db()
            after = _state()
        # Assert — counted, not written.
        assert (report["total"], after) == (5, before)

    def test_cli_accepts_the_nested_pair(self, nested):
        # Arrange
        repo, wt, _ = nested
        # Act
        with project_root(repo):
            result = CliRunner().invoke(
                clew_cli,
                ["store", "rebase", "--from", str(wt), "--to", str(repo), "--json"],
            )
        # Assert
        assert (result.exit_code, json.loads(result.output)["total"]) == (0, 5)

    def test_parent_onto_its_worktree_is_still_refused(self, nested):
        # Arrange — NEW inside OLD would move <repo>/.worktrees/wt/a to
        # <repo>/.worktrees/wt/.worktrees/wt/a.
        repo, wt, _ = nested
        # Act
        with project_root(repo):
            # Assert
            with pytest.raises(ProjectRebaseError, match="lies inside"):
                rebase_store(repo, wt)

    def test_same_root_is_a_no_op(self, nested):
        # Arrange
        repo, _, _ = nested
        with project_root(repo):
            before = _state()
            # Act
            report = rebase_store(repo, repo)
            reset_db()
            after = _state()
        # Assert
        assert (report["total"], after) == (0, before)


# EOF
