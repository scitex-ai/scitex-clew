"""Add generated-file ignore rules without rewriting project-owned lines."""

import errno
from fcntl import LOCK_EX, flock
from pathlib import Path


def ensure_gitignore(directory: Path, rules: str) -> None:
    """Append the missing rules, keeping the existing bytes and rule order."""
    path = directory / ".gitignore"
    comment, *patterns = rules.encode("utf-8").splitlines()
    try:
        original = path.read_bytes()
    except FileNotFoundError:
        original = b""
    if not _missing_rules(original, patterns):
        return

    # Respect a deliberately read-only file even under a privileged account.
    if path.exists() and not path.stat().st_mode & 0o222:
        raise PermissionError(errno.EACCES, ".gitignore is read-only", str(path))

    with path.open("a+b") as ignore:
        flock(ignore.fileno(), LOCK_EX)
        ignore.seek(0)
        original = ignore.read()
        missing = _missing_rules(original, patterns)
        if missing:
            newline = b"\r\n" if b"\r\n" in original else b"\n"
            separator = b"" if not original or original.endswith(b"\n") else newline
            marker = [] if comment in original.splitlines() else [comment]
            ignore.write(separator + newline.join([*marker, *missing, b""]))


def _missing_rules(original: bytes, patterns: list[bytes]) -> list[bytes]:
    """Find the suffix to add so that a later exception keeps its effect."""
    index = 0
    for line in original.splitlines():
        if line == patterns[index]:
            index += 1
            if index == len(patterns):
                return []
    return patterns[index:]
