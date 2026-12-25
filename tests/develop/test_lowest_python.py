"""The oldest Python the package allows is one the tests run on.

Read from ``pyproject.toml`` and the workflow of the pull requests.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_WORKFLOW = _ROOT / ".github" / "workflows" / "pr-ci.yml"


def test_the_oldest_python_allowed_is_the_oldest_one_tested():
    # Arrange
    project = tomllib.loads((_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    allowed = project["project"]["requires-python"]
    matrix = re.search(
        r"python-version: .*?fromJson\('(\[.*?\])'\)",
        _WORKFLOW.read_text(encoding="utf-8"),
    )
    # Act
    tested = json.loads(matrix.group(1))
    # Assert
    assert allowed == f">={tested[0]}"
