"""The source uses no name that is newer than the oldest Python the package allows.

The tests run on Python 3.11 and later, so on 3.10 a module that imports a newer
name fails for the user and nowhere else. Read from the source, not run.
"""

from __future__ import annotations

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
#: Names that came with Python 3.11, by module; an empty set is the whole module.
_NEW_IN_311 = {
    "datetime": {"UTC"},
    "enum": {"StrEnum", "ReprEnum", "verify"},
    "contextlib": {"chdir"},
    "hashlib": {"file_digest"},
    "typing": {"Self", "LiteralString", "Never", "assert_never", "reveal_type", "Required"},
    "asyncio": {"TaskGroup", "timeout"},
    "tomllib": set(),
}


def _guarded(tree: ast.AST) -> set[ast.AST]:
    """Everything inside a ``try``: there a module may have an answer ready."""
    return {
        inner
        for node in ast.walk(tree)
        if isinstance(node, ast.Try)
        for inner in ast.walk(node)
    }


def _new_names(tree: ast.AST) -> list[str]:
    aliases = {
        alias.asname or alias.name: alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    found = []
    for node in set(ast.walk(tree)) - _guarded(tree):
        if isinstance(node, ast.ImportFrom) and node.module in _NEW_IN_311:
            names = _NEW_IN_311[node.module]
            found += [f"{node.module}.{a.name}" for a in node.names if not names or a.name in names]
        elif isinstance(node, ast.Import):
            found += [a.name for a in node.names if _NEW_IN_311.get(a.name) == set()]
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            module = aliases.get(node.value.id, "")
            if node.attr in _NEW_IN_311.get(module, ()):
                found.append(f"{module}.{node.attr}")
    return found


def test_the_source_needs_no_name_newer_than_the_oldest_python():
    # Arrange
    files = sorted(_SRC.rglob("*.py"))
    # Act
    newer = {
        str(path.relative_to(_SRC)): names
        for path in files
        if (names := _new_names(ast.parse(path.read_text(encoding="utf-8"))))
    }
    # Assert
    assert newer == {}


def test_a_newer_name_is_seen_in_both_ways_of_writing_it():
    # Arrange
    text = "from datetime import UTC\nimport datetime as _dt\nnow = _dt.UTC\n"
    # Act
    names = _new_names(ast.parse(text))
    # Assert
    assert names == ["datetime.UTC"] * 2
