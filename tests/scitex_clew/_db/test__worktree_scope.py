#!/usr/bin/env python3
"""A linked git worktree shares its main checkout's scope; a clone does not.

WHY THIS FILE EXISTS. The project id is gitignored, so ``git worktree add``
produced a checkout without one, and clew minted a fresh id there. Building a
paper from that worktree then saw an EMPTY claim store for the same
repository and re-registered every claim. These tests build real
repositories with ``git init`` / ``git worktree add`` / ``git clone`` in a
temp dir, and use the real (per-test, throwaway) store from the autouse
``isolated_store`` fixture. No mocks.
"""

import os
import shutil
import subprocess

import pytest
from scitex_clew._claim._store import _open_store
from scitex_clew._db import reset_db
from scitex_clew._db._paths import project_root
from scitex_clew._db._scope import (
    PROJECT_SCOPE_ENV,
    project_id_path,
    resolve_project_scope,
)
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
    try:
        yield main
    finally:
        if previous is not None:
            os.environ[PROJECT_SCOPE_ENV] = previous
        reset_db()


def _worktree(main, name="wt"):
    path = main.parent / name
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


class TestLinkedWorktreeSharesTheMainScope:
    def test_worktree_resolves_to_the_main_checkouts_id(self, repos):
        # Arrange
        main_scope = _scope(repos)
        worktree = _worktree(repos)
        # Act
        scope = _scope(worktree)
        # Assert
        assert scope == main_scope

    def test_worktree_writes_no_id_of_its_own(self, repos):
        # Arrange
        _scope(repos)
        worktree = _worktree(repos)
        # Act
        _scope(worktree)
        # Assert
        assert not project_id_path(worktree).exists()

    def test_worktree_first_mints_the_id_in_the_main_checkout(self, repos):
        # Arrange
        worktree = _worktree(repos)
        # Act
        scope = _scope(worktree)
        # Assert
        assert project_id_path(repos).read_text().strip() == scope

    def test_main_later_resolves_to_the_id_the_worktree_minted(self, repos):
        # Arrange
        worktree = _worktree(repos)
        from_worktree = _scope(worktree)
        # Act
        from_main = _scope(repos)
        # Assert
        assert from_main == from_worktree

    def test_a_subdirectory_project_maps_to_the_same_subdirectory(self, repos):
        # Arrange
        (repos / "paper").mkdir()
        main_scope = _scope(repos / "paper")
        worktree = _worktree(repos)
        (worktree / "paper").mkdir(exist_ok=True)
        # Act
        scope = _scope(worktree / "paper")
        # Assert
        assert scope == main_scope

    def test_a_claim_verified_in_main_is_visible_from_the_worktree(self, repos):
        # Arrange
        import scitex_clew

        _put_verified_claim(repos, "n_subjects", repos / "paper.tex")
        worktree = _worktree(repos)
        # Act
        claims = scitex_clew.list_claims(project_root=worktree)
        # Assert
        assert [(c.claim_id, c.status) for c in claims] == [("n_subjects", "verified")]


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
        """An id minted by older clew is not silently replaced (records under
        it would vanish); a warning names both ids instead."""
        # Arrange
        _scope(repos)
        worktree = _worktree(repos)
        own = project_id_path(worktree)
        own.parent.mkdir(parents=True)
        own.write_text("clew-minted-by-older-clew\n")
        # Act
        scope = _scope(worktree)
        # Assert
        assert scope == "clew-minted-by-older-clew"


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
