#!/usr/bin/env python3
"""Tests for ``scitex_clew._groupers._config``: where the ``grouper`` is read.

Real files and a real ``$SCITEX_DIR`` (set and undone), one assertion each.
"""

from __future__ import annotations

import json
import os
from contextlib import chdir

import pytest

from scitex_clew._db._paths import project_root
from scitex_clew._groupers._config import load_project_config


@pytest.fixture(autouse=True)
def user_scope(tmp_path):
    prev = os.environ.get("SCITEX_DIR")
    os.environ["SCITEX_DIR"] = str(tmp_path / "home")
    yield tmp_path / "home" / "clew"
    if prev is None:
        os.environ.pop("SCITEX_DIR", None)
    else:
        os.environ["SCITEX_DIR"] = prev


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    (root / ".git").mkdir(parents=True)
    with chdir(root):
        yield root


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_grouper_of_the_user_scope_is_read(user_scope, project):
    # Arrange
    _write(user_scope / "config.yaml", "grouper: {type: auto}\n")
    # Act
    config = load_project_config()
    # Assert
    assert config.get("grouper") == {"type": "auto"}


def test_grouper_in_the_config_folder_is_read(project):
    # Arrange
    _write(project / ".scitex/clew/config/grouping.yaml", "grouper: {type: auto}\n")
    # Act
    config = load_project_config()
    # Assert
    assert config.get("grouper") == {"type": "auto"}


def test_grouper_of_the_project_replaces_the_whole_user_one(user_scope, project):
    # Arrange — a merged spec would keep the user's regex beside `auto`.
    _write(user_scope / "config.yaml", "grouper: {type: pattern, regex: P1}\n")
    _write(project / ".scitex/clew/config.yaml", "grouper: {type: auto}\n")
    # Act
    config = load_project_config()
    # Assert
    assert config["grouper"] == {"type": "auto"}


def test_nearest_folder_still_wins_inside_a_project(project):
    # Arrange
    _write(project / ".scitex/clew/config.yaml", "grouper: {type: auto}\n")
    nested = {"type": "pattern", "regex": "P1"}
    _write(project / "sub/.scitex/clew/config.yaml", json.dumps({"grouper": nested}))
    # Act
    with chdir(project / "sub"):
        config = load_project_config()
    # Assert
    assert config["grouper"] == nested


def test_json_config_is_still_read(project):
    # Arrange
    _write(project / ".scitex/clew/config.json", '{"grouper": {"type": "auto"}}')
    # Act
    config = load_project_config()
    # Assert
    assert config["grouper"] == {"type": "auto"}


def test_named_project_is_read_instead_of_the_current_one(tmp_path, project):
    # Arrange
    _write(project / ".scitex/clew/config.yaml", "grouper: {type: auto}\n")
    other = tmp_path / "other"
    spec = {"type": "pattern", "regex": "P1"}
    _write(other / ".scitex/clew/config.yaml", json.dumps({"grouper": spec}))
    # Act
    with project_root(other):
        config = load_project_config()
    # Assert
    assert config["grouper"] == spec


def test_no_config_gives_an_empty_dict(project):
    # Arrange
    start = project
    # Act
    config = load_project_config(start)
    # Assert
    assert config == {}


# EOF
