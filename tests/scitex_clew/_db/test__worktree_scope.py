#!/usr/bin/env python3
"""Every checkout has its own scope — a linked git worktree included.

WHY THIS FILE EXISTS. clew 0.41-0.56 resolved a linked worktree (``git
worktree add``) to its main checkout's project id. Two worktrees then ran the
same pipeline concurrently and one worktree's session records were picked up
when the other registered its claims: provenance silently mixed across
working trees. A worktree now mints its own id; sharing is explicit
(``$SCITEX_CLEW_PROJECT`` or a copied id file) and always reported. These
tests build real repositories with ``git init`` / ``git worktree add`` /
``git clone`` in a temp dir, and use the real (per-test, throwaway) store
from the autouse ``isolated_store`` fixture. No mocks.
"""

import logging
import os
import shutil
import subprocess

import pytest
from scitex_clew._claim._store import _open_store
from scitex_clew._db import get_db, reset_db
from scitex_clew._db._paths import project_root
from scitex_clew._db._scope import (
    PROJECT_SCOPE_ENV,
    project_id_path,
    resolve_project_scope,
)
from scitex_clew._tracker import set_tracker, start_tracking, stop_tracking
from scitex_dev.store import ANY_REVISION

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def _git(cwd, *args):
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


@pytest.fixture
def repos(tmp_path):
    """A main checkout with one commit, and no scope override in force."""
    previous = os.environ.pop(PROJECT_SCOPE_ENV, None)
    main = tmp_path / "paper"
    main.mkdir()
    (main / "pyproject.toml").write_text("[project]\nname = 'paper'\n")
    _git(main, "init", "-q")
    _git(main, "add", "pyproject.toml")
    _git(main, "commit", "-q", "-m", "init")
    reset_db()
    set_tracker(None)
    try:
        yield main
    finally:
        os.environ.pop(PROJECT_SCOPE_ENV, None)
        if previous is not None:
            os.environ[PROJECT_SCOPE_ENV] = previous
        set_tracker(None)
        reset_db()


def _worktree(main, name="wt"):
    """A linked worktree INSIDE the main checkout (the ``.worktrees/`` layout)."""
    path = main / ".worktrees" / name
    _git(main, "worktree", "add", "-q", "-b", name, str(path))
    return path


def _clone(main, name="clone"):
    path = main.parent / name
    _git(main.parent, "clone", "-q", str(main), str(path))
    return path


def _scope(root):
    with project_root(root):
        return resolve_project_scope()


def _put_verified_claim(root, claim_id, file_path):
    with project_root(root):
        store = _open_store()
        try:
            store.put(
                {
                    "claim_id": claim_id,
                    "file_path": str(file_path),
                    "claim_type": "value",
                    "status": "verified",
                },
                expected_revision=ANY_REVISION,
            )
        finally:
            store.close()


def _record_run(root, sid):
    """One tracked session run (input -> output) at ``root``."""
    (root / "in.csv").write_text("a\n1\n")
    with project_root(root):
        tracker = start_tracking(sid, script_path=str(root / "make.py"))
        tracker.record_input(root / "in.csv")
        (root / "out.json").write_text("{}")
        tracker.record_output(root / "out.json")
        stop_tracking()
    reset_db()


def _run_seen_from(root, sid):
    reset_db()
    with project_root(root):
        return get_db().get_run(sid) is not None


def _claims_seen_from(root):
    import scitex_clew

    return sorted(c.claim_id for c in scitex_clew.list_claims(project_root=root))


@pytest.fixture
def three(repos):
    """``(main, wt1, wt2)`` — the main checkout already holds its id."""
    _scope(repos)
    return repos, _worktree(repos, "wt1"), _worktree(repos, "wt2")


class TestEachLinkedWorktreeHasItsOwnScope:
    def test_main_and_two_worktrees_resolve_to_three_scopes(self, three):
        # Arrange — main checkout plus two linked worktrees (fixture)
        roots = three
        # Act
        scopes = {_scope(root) for root in roots}
        # Assert
        assert len(scopes) == 3

    def test_main_checkouts_id_is_unchanged(self, three):
        # Arrange
        main, wt1, wt2 = three
        before = project_id_path(main).read_text()
        # Act
        _scope(wt1), _scope(wt2)
        # Assert
        assert (project_id_path(main).read_text(), _scope(main)) == (
            before,
            before.strip(),
        )

    def test_worktree_persists_its_own_id(self, three):
        # Arrange
        _, wt1, _ = three
        # Act
        scope = _scope(wt1)
        # Assert
        assert project_id_path(wt1).read_text().strip() == scope

    def test_worktree_first_does_not_mint_in_the_main_checkout(self, repos):
        # Arrange
        worktree = _worktree(repos)
        # Act
        _scope(worktree)
        # Assert
        assert not project_id_path(repos).exists()

    def test_claim_registered_in_one_worktree_is_invisible_elsewhere(self, three):
        # Arrange
        main, wt1, wt2 = three
        _put_verified_claim(wt1, "n_subjects", wt1 / "paper.tex")
        # Act
        seen = [_claims_seen_from(root) for root in (main, wt1, wt2)]
        # Assert
        assert seen == [[], ["n_subjects"], []]

    def test_session_run_recorded_in_one_worktree_is_invisible_elsewhere(self, three):
        # Arrange
        main, wt1, wt2 = three
        sid = "2026Y-12M-15D-00h00m00s_wt1-run"
        _record_run(wt1, sid)
        # Act
        seen = [_run_seen_from(root, sid) for root in (main, wt1, wt2)]
        # Assert
        assert seen == [False, True, False]

    def test_minting_beside_a_main_id_is_reported(self, three, caplog):
        # Arrange
        main, wt1, _ = three
        main_id = project_id_path(main).read_text().strip()
        # Act
        with caplog.at_level(logging.WARNING):
            _scope(wt1)
        # Assert
        assert f"{PROJECT_SCOPE_ENV}={main_id}" in caplog.text


class TestSharingIsExplicitAndReported:
    def test_env_override_shares_and_warns(self, three, caplog):
        # Arrange
        main, wt1, _ = three
        main_id = _scope(main)
        os.environ[PROJECT_SCOPE_ENV] = main_id
        # Act
        with caplog.at_level(logging.WARNING):
            scope = _scope(wt1)
        # Assert
        assert (scope, "SHARES the provenance scope" in caplog.text) == (main_id, True)

    def test_copied_id_file_shares_and_warns(self, three, caplog):
        # Arrange
        main, wt1, _ = three
        own = project_id_path(wt1)
        own.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(project_id_path(main), own)
        # Act
        with caplog.at_level(logging.WARNING):
            scope = _scope(wt1)
        # Assert
        assert (scope, "SHARES the provenance scope" in caplog.text) == (
            _scope(main),
            True,
        )

    def test_main_checkout_itself_is_never_reported_as_sharing(self, three, caplog):
        # Arrange
        main, _, _ = three
        # Act
        with caplog.at_level(logging.WARNING):
            _scope(main)
        # Assert
        assert "SHARES" not in caplog.text


class TestSeparateRepositoriesDoNotInherit:
    def test_a_separate_clone_gets_its_own_scope(self, repos):
        # Arrange
        main_scope = _scope(repos)
        clone = _clone(repos)
        # Act
        scope = _scope(clone)
        # Assert
        assert scope != main_scope

    def test_a_template_copy_without_git_gets_its_own_scope(self, repos):
        # Arrange
        main_scope = _scope(repos)
        copy = repos.parent / "copy"
        shutil.copytree(repos, copy, ignore=shutil.ignore_patterns(".git", ".scitex"))
        # Act
        scope = _scope(copy)
        # Assert
        assert scope != main_scope

    def test_a_worktree_with_its_own_id_keeps_it(self, repos):
        # Arrange
        _scope(repos)
        worktree = _worktree(repos)
        own = project_id_path(worktree)
        own.parent.mkdir(parents=True)
        own.write_text("clew-minted-earlier\n")
        # Act
        scope = _scope(worktree)
        # Assert
        assert scope == "clew-minted-earlier"


class TestRelocateClaimsKeepsStatus:
    def test_moved_checkout_paths_are_rewritten(self, repos):
        # Arrange
        import scitex_clew

        _put_verified_claim(repos, "n_subjects", repos / "ms" / "results.tex")
        moved = repos.parent / "paper-moved"
        shutil.move(str(repos), str(moved))
        # Act
        scitex_clew.relocate_claims(repos, moved, project_root=moved)
        [claim] = scitex_clew.list_claims(project_root=moved)
        # Assert
        assert claim.file_path == str(moved.resolve() / "ms" / "results.tex")

    def test_moved_checkout_keeps_verified_status(self, repos):
        # Arrange
        import scitex_clew

        _put_verified_claim(repos, "n_subjects", repos / "ms" / "results.tex")
        moved = repos.parent / "paper-moved"
        shutil.move(str(repos), str(moved))
        # Act
        scitex_clew.relocate_claims(repos, moved, project_root=moved)
        [claim] = scitex_clew.list_claims(project_root=moved)
        # Assert
        assert claim.status == "verified"

    def test_relocating_twice_changes_nothing_the_second_time(self, repos):
        # Arrange
        import scitex_clew

        _put_verified_claim(repos, "n_subjects", repos / "ms" / "results.tex")
        moved = repos.parent / "paper-moved"
        shutil.move(str(repos), str(moved))
        scitex_clew.relocate_claims(repos, moved, project_root=moved)
        # Act
        again = scitex_clew.relocate_claims(repos, moved, project_root=moved)
        # Assert
        assert again == []


# EOF
