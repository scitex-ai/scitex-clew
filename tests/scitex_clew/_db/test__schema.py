#!/usr/bin/env python3
"""The tables of clew's store: which fields can be searched by index."""

from __future__ import annotations

import pytest


@pytest.mark.parametrize("field", ["session_id", "file_path"])
def test_file_hashes_can_be_searched_without_reading_the_table(field):
    # Arrange
    from scitex_clew._db._schema import FILE_HASHES_SCHEMA

    # Act
    policy = FILE_HASHES_SCHEMA.fields[field]
    # Assert
    assert policy.indexed is True

# EOF
