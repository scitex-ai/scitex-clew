"""Scanning the loaded modules must not load anything (real lazy imports)."""

from __future__ import annotations

import importlib.util
import sys
import types

import pytest

from scitex_clew import _capture
from scitex_clew._capture._external import ExternalPolicy
from scitex_clew._capture._modules import attributes, is_unloaded


@pytest.fixture
def lazy(tmp_path):
    """A project-local package, imported lazily and not used yet."""
    name = "clew_lazy_probe"
    init = tmp_path / name / "__init__.py"
    init.parent.mkdir()
    init.write_text("VALUE = 1\n")
    spec = importlib.util.spec_from_file_location(
        name, init, submodule_search_locations=[str(init.parent)]
    )
    spec.loader = importlib.util.LazyLoader(spec.loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    yield module
    sys.modules.pop(name, None)


def _local(project):
    capture = _capture.RunCapture(None, project, entry_script=None)
    return capture.local_modules()


def test_the_code_scan_leaves_a_lazy_module_unloaded(lazy, tmp_path):
    # Arrange
    project = tmp_path
    # Act
    _local(project)
    # Assert
    assert is_unloaded(lazy)


def test_code_that_has_not_run_is_not_recorded(lazy, tmp_path):
    # Arrange
    project = tmp_path
    # Act
    found = _local(project)
    # Assert
    assert "clew_lazy_probe" not in found


def test_a_lazy_module_is_recorded_once_it_was_used(lazy, tmp_path):
    # Arrange
    _ = lazy.VALUE
    # Act
    found = _local(tmp_path)
    # Assert
    assert "clew_lazy_probe" in found


def test_the_package_scan_leaves_a_lazy_module_unloaded(lazy, tmp_path):
    # Arrange
    project = tmp_path / "elsewhere"
    project.mkdir()
    # Act
    ExternalPolicy(str(project))._imported_package_dirs()
    # Assert
    assert is_unloaded(lazy)


def test_the_package_scan_still_knows_the_folder_of_a_lazy_module(lazy, tmp_path):
    # Arrange
    project = tmp_path / "elsewhere"
    project.mkdir()
    # Act
    dirs = ExternalPolicy(str(project))._imported_package_dirs()
    # Assert
    assert str((tmp_path / "clew_lazy_probe").resolve()) in dirs


@pytest.mark.parametrize("entry", [None, 3, object()])
def test_an_entry_that_is_no_module_has_no_attributes(entry):
    # Arrange
    expected = {}
    # Act
    found = attributes(entry)
    # Assert
    assert found == expected


def test_an_ordinary_module_shows_its_attributes():
    # Arrange
    module = types.ModuleType("plain")
    module.VALUE = 2
    # Act
    found = attributes(module)
    # Assert
    assert found["VALUE"] == 2


# EOF
