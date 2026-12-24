#!/usr/bin/env python3
"""Looking at a project writes nothing into it; the first record does.

WHY THIS FILE EXISTS. Opening a list of claims used to create
``.scitex/clew/project-id`` in a project that had never used clew, whoever
looked (issue 440). A reader now works with a PLANNED id that nothing can be
recorded under, and the first write puts it on disk. Real files and the real
(per-test, throwaway) store from the autouse ``isolated_store`` fixture.
"""

import os

import pytest
import scitex_clew
from scitex_clew._claim._store import _open_store
from scitex_clew._db import get_db, reset_db
from scitex_clew._db._paths import project_root
from scitex_clew._db._rebase_store import read_marker
from scitex_clew._db._scope import (
    PROJECT_SCOPE_ENV,
    project_id_path,
    resolve_project_scope,
)
from scitex_clew._exchange._records import build_records
from scitex_dev.store import ANY_REVISION


@pytest.fixture
def project(tmp_path):
    """A project that never used clew, and no scope override in force."""
    previous = os.environ.pop(PROJECT_SCOPE_ENV, None)
    root = tmp_path / "paper"
    root.mkdir()
    (root / "pyproject.toml").write_text("[project]\nname = 'paper'\n")
    reset_db()
    with project_root(root):
        yield root
    reset_db()
    if previous is not None:
        os.environ[PROJECT_SCOPE_ENV] = previous


def _files(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def _put_claim(store, claim_id):
    store.put(
        {
            "claim_id": claim_id,
            "file_path": "paper.tex",
            "claim_type": "value",
            "status": "verified",
        },
        expected_revision=ANY_REVISION,
    )


def _claims():
    store = _open_store()
    try:
        return [row.values["claim_id"] for row in store.rows()]
    finally:
        store.close()


READERS = {
    "claims": lambda: scitex_clew.list_claims(),
    "runs": lambda: scitex_clew.list_runs(),
    "records": lambda: [
        row for table in build_records()["tables"].values() for row in table["rows"]
    ],
}


@pytest.mark.parametrize("name", sorted(READERS))
def test_reading_a_project_without_an_id_finds_nothing(project, name):
    # Arrange
    read = READERS[name]
    # Act
    found = read()
    # Assert
    assert list(found) == []


@pytest.mark.parametrize("name", sorted(READERS))
def test_reading_a_project_without_an_id_writes_nothing(project, name):
    # Arrange
    read = READERS[name]
    # Act
    read()
    # Assert
    assert _files(project) == ["pyproject.toml"]


def test_the_first_record_puts_the_planned_id_on_disk(project):
    # Arrange
    planned = resolve_project_scope()
    store = _open_store()
    # Act
    _put_claim(store, "n_patients")
    store.close()
    # Assert
    assert project_id_path(project).read_text().strip() == planned


def test_the_first_record_notes_where_the_project_lies(project):
    # Arrange
    store = _open_store()
    # Act
    _put_claim(store, "n_patients")
    store.close()
    # Assert
    assert read_marker(project)["project_root"] == str(project.resolve())


def test_a_queued_run_puts_the_id_on_disk(project):
    # Arrange
    db = get_db()
    # Act
    db.add_run("session-1", str(project / "analyse.py"))
    # Assert
    assert project_id_path(project).is_file()


def test_a_reader_opened_before_the_first_record_sees_it(project):
    # Arrange
    reader, writer = _open_store(), _open_store()
    # Act
    _put_claim(writer, "n_patients")
    seen = [row.values["claim_id"] for row in reader.rows()]
    reader.close()
    writer.close()
    # Assert
    assert seen == ["n_patients"]


def test_a_writer_uses_the_id_that_another_process_wrote_first(project):
    # Arrange
    store = _open_store()
    path = project_id_path(project)
    path.parent.mkdir(parents=True)
    path.write_text("clew-from-another-process\n")
    # Act
    _put_claim(store, "n_patients")
    store.close()
    # Assert
    assert (store.project, _claims()) == ("clew-from-another-process", ["n_patients"])


def test_a_deleted_id_is_not_used_again(project):
    # Arrange
    store = _open_store()
    _put_claim(store, "n_patients")
    store.close()
    first = store.project
    project_id_path(project).unlink()
    # Act
    second = resolve_project_scope()
    # Assert
    assert second != first


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write anywhere")
def test_a_project_that_cannot_be_written_is_known_by_its_path(project):
    # Arrange
    project.chmod(0o555)
    # Act
    scope = resolve_project_scope()
    project.chmod(0o755)
    # Assert
    assert scope == str(project.resolve())


# EOF
