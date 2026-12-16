#!/usr/bin/env python3
"""Runs, claims and stamps record git facts (real store, real git, no mocks)."""

from __future__ import annotations

import warnings

import pytest

import scitex_clew as clew

from ._repo import commit, git, make_repo, plain_project, record_run, run_git_record


@pytest.fixture
def recorded(tmp_path):
    """(repo root, HEAD at run time, the run's clew_git record)."""
    root = make_repo(tmp_path)
    head = git(root, "rev-parse", "HEAD")
    record_run(root)
    return root, head, run_git_record(root)


def test_run_record_names_the_head_commit(recorded):
    # Arrange
    _, head, record = recorded
    # Act
    got = record["head"]
    # Assert
    assert got == head


def test_run_record_names_the_repo_root_and_branch(recorded):
    # Arrange
    root, _, record = recorded
    # Act
    got = (record["root"], record["branch"], record["dirty"])
    # Assert
    assert got == (str(root), "main", False)


def test_run_record_gives_the_input_its_last_commit(recorded):
    # Arrange
    _, head, record = recorded
    # Act
    entry = record["files"]["data/input.csv"]
    # Assert
    assert entry == {"commit": head, "state": "clean"}


def test_run_record_marks_a_new_output_untracked(recorded):
    # Arrange
    _, _, record = recorded
    # Act
    entry = record["files"]["out/result.csv"]
    # Assert
    assert entry == {"commit": None, "state": "untracked"}


def test_run_outside_git_records_no_git_fields(tmp_path):
    # Arrange
    plain = plain_project(tmp_path)
    # Act
    record_run(plain, "s_plain")
    # Assert
    assert run_git_record(plain, "s_plain") is None


@pytest.fixture
def claimed(tmp_path):
    """(repo root, HEAD, the registered claim)."""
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
    return root, head, claim


def test_claim_git_gives_the_document_its_commit(claimed):
    # Arrange
    _, head, claim = claimed
    # Act
    entry = claim.git["files"]["paper.tex"]
    # Assert
    assert entry == {"commit": head, "state": "clean"}


def test_claim_metadata_keeps_only_caller_keys(claimed):
    # Arrange
    _, _, claim = claimed
    # Act
    metadata = claim.metadata
    # Assert
    assert metadata == {"note": "kept"}


def test_stored_claim_reads_back_its_git_record(claimed):
    # Arrange
    root, head, _ = claimed
    # Act
    with clew.project_root(root):
        stored = next(c for c in clew.list_claims() if c.claim_id == "auc")
    # Assert
    assert (stored.metadata, stored.to_dict()["git"]["head"]) == ({"note": "kept"}, head)


def test_claim_metadata_git_key_is_reserved(tmp_path):
    # Arrange
    root = make_repo(tmp_path)
    # Act
    def register():
        clew.add_claim("paper.tex", "text", metadata={"clew:git": {}}, project_root=root)

    # Assert
    with pytest.raises(ValueError, match="reserved"):
        register()


def test_stamp_metadata_names_the_head_commit(tmp_path):
    # Arrange
    root = make_repo(tmp_path)
    head = git(root, "rev-parse", "HEAD")
    record_run(root)
    # Act
    with clew.project_root(root):
        clew.stamp(output_dir=str(tmp_path / "stamps"))
        listed = clew.list_stamps(limit=1)[0]
    # Assert
    assert listed.metadata["git"]["head"] == head
