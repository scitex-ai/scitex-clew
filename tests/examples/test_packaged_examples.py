"""The example scripts are part of the built wheel (#240)."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("variant", ["sequential", "multi_parent"])
def test_wheel_includes_the_example_variant(variant):
    # Arrange
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    # Act
    included = config["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]
    # Assert
    assert included[f"examples/{variant}"] == f"scitex_clew/_example_data/{variant}"


@pytest.mark.parametrize("variant", ["sequential", "multi_parent"])
def test_included_directory_has_the_run_script(variant):
    # Arrange
    source = ROOT / "examples" / variant
    # Act
    script = source / "00_run_all.sh"
    # Assert
    assert script.is_file()
