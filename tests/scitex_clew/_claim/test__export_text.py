#!/usr/bin/env python3
"""The cached claims.json writer produces json.dumps(indent=2) bytes."""

from __future__ import annotations

import json
from datetime import datetime

from scitex_clew._claim._export_text import dump_document, recall, remember


def _payload(entries):
    return {
        "schema_version": "1.7",
        "nested": {"a": [1, {"b": None}], "text": "line\nbreak"},
        "claims": entries,
        "after": [],
    }


def _entry(i, **extra):
    return {
        "claim_id": f"c{i}",
        "value": {"auc": 0.91, "list": [1, 2]},
        "empty": {},
        "note": 'quote " and newline \n',
        "when": datetime(2026, 1, 2, 3, 4, 5),
        **extra,
    }


def test_document_matches_json_dumps_with_indent():
    # Arrange
    payload = _payload([_entry(1), _entry(2, extra=[])])
    # Act
    text = dump_document(payload)
    # Assert
    assert text == json.dumps(payload, indent=2, default=str)


def test_document_with_no_claims_matches_json_dumps():
    # Arrange
    payload = _payload([])
    # Act
    text = dump_document(payload)
    # Assert
    assert text == json.dumps(payload, indent=2, default=str)


def test_changed_entry_is_re_encoded():
    # Arrange
    dump_document(_payload([_entry(1)]))
    changed = _payload([_entry(1, status="verified")])
    # Act
    text = dump_document(changed)
    # Assert
    assert text == json.dumps(changed, indent=2, default=str)


def test_recall_forgets_a_file_changed_behind_its_back(tmp_path):
    # Arrange
    path = tmp_path / "claims.json"
    path.write_text("{}")
    remember(path, {"claims": []})
    path.write_text('{"claims": [1]}')
    # Act
    known = recall(path)
    # Assert
    assert known is None


# EOF
