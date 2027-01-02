"""Install a default ignore file without editing project-owned rules."""

from pathlib import Path


def ensure_gitignore(directory: Path, rules: str) -> None:
    """Write the rules once, leaving any existing ignore file intact."""
    try:
        with (directory / ".gitignore").open("x", encoding="utf-8") as ignore:
            ignore.write(rules)
    except FileExistsError:
        pass
