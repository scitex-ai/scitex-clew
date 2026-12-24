#!/usr/bin/env python3
"""Tests for ``scitex_clew._claim._sync`` (``sync_claims``).

Mirrors ``src/scitex_clew/_claim/_sync.py``. Real store (each test has its own
PostgreSQL schema from tests/conftest.py); no mocks; no benchmark data.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

import scitex_clew as clew
from scitex_clew._claim import ClaimSpec, load_claim_specs, sync_claims
from scitex_clew._claim._store import _open_store

REG = "test-registrar"
DOC = "manuscript"


@pytest.fixture
def project(tmp_path):
    """A project root with auto-export to its canonical claims.json enabled."""
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'p'\n")
    (tmp_path / "paper.tex").write_text("x\n")
    saved = {
        k: os.environ.pop(k, None)
        for k in ("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", "SCITEX_CLEW_CLAIMS_JSON")
    }
    yield tmp_path
    for k, v in saved.items():
        if v is not None:
            os.environ[k] = v


def _spec(cid: str, value: str = "1.0") -> dict:
    return {
        "claim_id": cid,
        "file_path": "paper.tex",
        "claim_type": "value",
        "claim_value": value,
    }


def _active_ids(project: Path) -> set[str]:
    return {c.claim_id for c in clew.list_claims(limit=1000, project_root=project)}


def _sync(project, specs, registrar=REG, document=DOC, **kw):
    return sync_claims(registrar, document, specs, project_root=project, **kw)


def test_first_sync_adds_every_claim(project):
    # Arrange
    specs = [_spec("a"), _spec("b")]
    # Act
    report = _sync(project, specs)
    # Assert
    assert (sorted(report.added), _active_ids(project)) == (["a", "b"], {"a", "b"})


def test_smaller_set_withdraws_exactly_the_removed_claims(project):
    # Arrange
    _sync(project, [_spec("a"), _spec("b"), _spec("c")])
    # Act
    report = _sync(project, [_spec("a"), _spec("c")])
    # Assert
    assert (report.withdrawn, report.unchanged, _active_ids(project)) == (
        ["b"],
        ["a", "c"],
        {"a", "c"},
    )


def test_changed_value_is_reported_as_updated(project):
    # Arrange
    _sync(project, [_spec("a", "1.0")])
    # Act
    report = _sync(project, [_spec("a", "2.0")])
    # Assert
    assert report.updated == ["a"]


@pytest.fixture
def evidence(project):
    """A git project and one claim with a source and a code file as support."""
    (project / "result.json").write_text('{"n": 1.0}')
    (project / "method.py").write_text("n = 1\n")
    for args in (
        ["init", "-q"],
        ["add", "."],
        ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"],
    ):
        subprocess.run(["git", *args], cwd=project, check=True)
    spec = {
        **_spec("a"),
        "source_file": "result.json",
        "source_keys": {".": {"pointer": "/n"}},
        "supports": ["file:method.py"],
    }
    _sync(project, [spec])
    return spec


def test_unchanged_claim_keeps_its_verification_status(project, evidence):
    # Arrange
    clew.verify_all_claims(project_root=project)
    before = clew.list_claims(limit=10, project_root=project)[0]
    # Act
    report = _sync(project, [evidence])
    after = clew.list_claims(limit=10, project_root=project)[0]
    # Assert
    assert (report.unchanged, after.status, after.verified_at) == (
        ["a"],
        before.status,
        before.verified_at,
    )


@pytest.mark.parametrize("name", ["result.json", "method.py"])
def test_changed_source_or_support_file_is_an_update(project, evidence, name):
    # Arrange
    path = project / name
    path.write_text(path.read_text() + "\n")
    # Act
    report = _sync(project, [evidence])
    # Assert
    assert report.updated == ["a"]


def test_withdrawn_claim_keeps_its_row_marked_withdrawn(project):
    # Arrange
    _sync(project, [_spec("a"), _spec("b")])
    _sync(project, [_spec("a")])
    # Act
    with clew.project_root(project):
        store = _open_store()
        try:
            row = store.get({"claim_id": "b"}, include_hidden=True)
            hidden = store.is_hidden({"claim_id": "b"})
        finally:
            store.close()
    # Assert
    assert (row.values["status"], hidden) == ("withdrawn", True)


def test_resyncing_a_withdrawn_claim_restores_it(project):
    # Arrange
    _sync(project, [_spec("a"), _spec("b")])
    _sync(project, [_spec("a")])
    # Act
    report = _sync(project, [_spec("a"), _spec("b")])
    # Assert
    assert (report.added, _active_ids(project)) == (["b"], {"a", "b"})


def test_other_registrar_and_document_claims_are_untouched(project):
    # Arrange
    _sync(project, [_spec("other-reg")], registrar="someone-else")
    _sync(project, [_spec("other-doc")], document="supplement")
    _sync(project, [_spec("mine")])
    # Act
    report = _sync(project, [])
    # Assert
    assert (report.withdrawn, _active_ids(project)) == (
        ["mine"],
        {"other-reg", "other-doc"},
    )


def test_claim_without_registrar_is_never_withdrawn(project):
    # Arrange
    clew.add_claim(
        "paper.tex", "value", claim_value="3", claim_id="manual", project_root=project
    )
    _sync(project, [_spec("mine")])
    # Act
    _sync(project, [])
    # Assert
    assert _active_ids(project) == {"manual"}


def test_spec_naming_another_owners_claim_is_a_conflict_left_alone(project):
    # Arrange
    clew.add_claim(
        "paper.tex", "value", claim_value="3", claim_id="manual", project_root=project
    )
    # Act
    report = _sync(project, [_spec("manual", "99")])
    claim = clew.list_claims(limit=10, project_root=project)[0]
    # Assert
    assert ([c["claim_id"] for c in report.conflicts], claim.claim_value) == (
        ["manual"],
        "3",
    )


def test_dry_run_changes_nothing(project):
    # Arrange
    _sync(project, [_spec("a", "1.0"), _spec("b")])
    # Act
    report = _sync(project, [_spec("a", "2.0"), _spec("c")], dry_run=True)
    claims = {
        c.claim_id: c.claim_value
        for c in clew.list_claims(limit=10, project_root=project)
    }
    # Assert
    assert (report.added, report.updated, report.withdrawn, claims) == (
        ["c"],
        ["a"],
        ["b"],
        {"a": "1.0", "b": "1.0"},
    )


def test_claims_json_excludes_withdrawn_claims(project):
    # Arrange
    _sync(project, [_spec("a"), _spec("b")])
    # Act
    _sync(project, [_spec("a")])
    payload = json.loads(
        (project / ".scitex" / "clew" / "runtime" / "claims.json").read_text()
    )
    # Assert
    assert ([c["claim_id"] for c in payload["claims"]], payload["claims_count"]) == (
        ["a"],
        1,
    )


def test_registrar_and_document_are_recorded_on_the_claim(project):
    # Arrange
    spec = ClaimSpec(
        file_path="paper.tex", claim_type="value", claim_id="a", claim_value="1"
    )
    # Act
    _sync(project, [spec])
    claim = clew.list_claims(limit=10, project_root=project)[0]
    # Assert
    assert (claim.registrar, claim.document) == (REG, DOC)


def test_duplicate_ids_in_the_set_are_rejected(project):
    # Arrange
    specs = [_spec("a"), _spec("a")]
    # Act
    call = lambda: _sync(project, specs)  # noqa: E731
    # Assert
    with pytest.raises(ValueError, match="more than once"):
        call()


def test_empty_registrar_is_rejected(project):
    # Arrange
    specs = [_spec("a")]
    # Act
    call = lambda: _sync(project, specs, registrar=" ")  # noqa: E731
    # Assert
    with pytest.raises(ValueError, match="registrar must be a non-empty"):
        call()


def test_unknown_spec_key_is_rejected():
    # Arrange
    data = {**_spec("a"), "colour": "red"}
    # Act
    call = lambda: ClaimSpec.from_dict(data)  # noqa: E731
    # Assert
    with pytest.raises(ValueError, match="unknown claim spec key.*colour"):
        call()


def test_load_claim_specs_reads_a_claims_mapping(tmp_path):
    # Arrange
    path = tmp_path / "claims.yaml"
    path.write_text(
        "claims:\n  - claim_id: a\n    file_path: p.tex\n    claim_type: value\n"
    )
    # Act
    specs = load_claim_specs(path)
    # Assert
    assert [s["claim_id"] for s in specs] == ["a"]


@pytest.mark.parametrize("text", ["", "# nothing\n", "claim:\n  - a\n", "claims:\n"])
def test_load_claim_specs_refuses_a_file_without_a_list(tmp_path, text):
    # Arrange
    spec = tmp_path / "claims.yaml"
    spec.write_text(text, encoding="utf-8")
    # Act
    # Assert
    with pytest.raises(ValueError, match="no claims list found"):
        load_claim_specs(spec)


def test_load_claim_specs_reads_a_written_empty_list(tmp_path):
    # Arrange
    spec = tmp_path / "claims.yaml"
    spec.write_text("claims: []\n", encoding="utf-8")
    # Act
    specs = load_claim_specs(spec)
    # Assert
    assert specs == []


# EOF
