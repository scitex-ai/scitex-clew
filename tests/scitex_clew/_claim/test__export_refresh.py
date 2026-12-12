#!/usr/bin/env python3
"""Incremental claims.json updates match the full rebuild.

Real store, real files; no mocks.
"""

from __future__ import annotations

import json
import os
import warnings

import scitex_clew as clew


def _project(tmp_path):
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    (root / "results.json").write_text('{"a": 1}')
    return root


def _export_path(root):
    return root / ".scitex" / "clew" / "runtime" / "claims.json"


def _add(root, i, line=None):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            "paper.tex",
            "value",
            i if line is None else line,
            str(i),
            source_file="results.json",
            claim_id=f"c{i}",
            project_root=root,
        )


def _stable(document):
    document = dict(document)
    document.pop("generated_at")
    return document


def _incremental_then_full(root):
    incremental = json.loads(_export_path(root).read_text())
    with clew.project_root(root):
        clew.export_claims_json()
    return _stable(incremental), _stable(json.loads(_export_path(root).read_text()))


def test_incremental_adds_equal_the_full_rebuild(tmp_path):
    # Arrange
    root = _project(tmp_path)
    # Act: out of line order, so each add lands between existing entries
    for i in (5, 1, 3, 2, 4):
        _add(root, i)
    incremental, full = _incremental_then_full(root)
    # Assert
    assert incremental == full


def test_re_registering_a_claim_at_a_new_line_equals_the_full_rebuild(tmp_path):
    # Arrange
    root = _project(tmp_path)
    for i in (1, 2, 3):
        _add(root, i)
    # Act
    _add(root, 1, line=9)
    incremental, full = _incremental_then_full(root)
    # Assert
    assert incremental == full


def test_claims_added_while_auto_export_was_off_are_exported_next_time(tmp_path):
    # Arrange
    root = _project(tmp_path)
    _add(root, 1)
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    try:
        _add(root, 2)
    finally:
        del os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"]
    # Act
    _add(root, 3)
    # Assert
    ids = [c["claim_id"] for c in json.loads(_export_path(root).read_text())["claims"]]
    assert ids == ["c1", "c2", "c3"]


def test_full_mode_rebuilds_on_every_add(tmp_path):
    # Arrange
    root = _project(tmp_path)
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "full"
    # Act
    try:
        _add(root, 1)
        _add(root, 2)
    finally:
        del os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"]
    # Assert
    assert json.loads(_export_path(root).read_text())["claims_count"] == 2


def test_refresh_drops_a_superseded_claim(tmp_path):
    # Arrange
    root = _project(tmp_path)
    for i in (1, 2):
        _add(root, i)
    with clew.project_root(root):
        clew.supersede_claim("c1")
    # Act
    from scitex_clew._claim._export_refresh import refresh_claims_json

    with clew.project_root(root):
        out = refresh_claims_json(["c1"])
    # Assert
    assert [c["claim_id"] for c in json.loads(out.read_text())["claims"]] == ["c2"]


def test_refresh_without_an_existing_file_writes_the_full_export(tmp_path):
    # Arrange
    root = _project(tmp_path)
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    try:
        _add(root, 1)
    finally:
        del os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"]
    # Act
    from scitex_clew._claim._export_refresh import refresh_claims_json

    with clew.project_root(root):
        out = refresh_claims_json(["c1"])
    # Assert
    assert json.loads(out.read_text())["claims_count"] == 1


def test_exported_file_stays_read_only(tmp_path):
    # Arrange
    root = _project(tmp_path)
    _add(root, 1)
    # Act
    _add(root, 2)
    # Assert
    assert _export_path(root).stat().st_mode & 0o777 == 0o444


# EOF
