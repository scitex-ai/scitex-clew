#!/usr/bin/env python3
"""CLI tests for ``clew claim sync``.

Mirrors ``src/scitex_clew/_cli/_claim_sync.py``. Real store (own PostgreSQL
schema per test, tests/conftest.py) plus CliRunner; no mocks.
"""

from __future__ import annotations

import json
import os

import pytest

CliRunner = pytest.importorskip("click.testing").CliRunner

import scitex_clew as clew
from scitex_clew._cli._main import main


@pytest.fixture
def project(tmp_path):
    """A project root; auto-export off to keep the test to the store."""
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'p'\n")
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    yield tmp_path
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _write_claims(project, ids):
    path = project / "claims.yaml"
    entries = "".join(
        f"  - claim_id: {cid}\n    file_path: paper.tex\n"
        f"    claim_type: value\n    claim_value: '1'\n"
        for cid in ids
    )
    path.write_text("claims:\n" + entries if ids else "claims: []\n")
    return path


def _sync(project, ids, *extra):
    path = _write_claims(project, ids)
    return CliRunner().invoke(
        main,
        [
            "--json",
            "claim",
            "sync",
            "--registrar",
            "r",
            "--document",
            "d",
            "--from",
            str(path),
            "--project-root",
            str(project),
            *extra,
        ],
    )


def test_sync_reports_withdrawn_claims(project):
    # Arrange
    _sync(project, ["a", "b"])
    # Act
    result = _sync(project, ["a"])
    # Assert
    assert json.loads(result.output)["withdrawn"] == ["b"]


def test_dry_run_leaves_the_store_unchanged(project):
    # Arrange
    _sync(project, ["a", "b"])
    # Act
    _sync(project, [], "--dry-run")
    ids = {c.claim_id for c in clew.list_claims(project_root=project)}
    # Assert
    assert ids == {"a", "b"}


def test_conflict_exits_nonzero(project):
    # Arrange
    clew.add_claim(
        "paper.tex", "value", claim_value="1", claim_id="a", project_root=project
    )
    # Act
    result = _sync(project, ["a"])
    # Assert
    assert result.exit_code == 1


# EOF
