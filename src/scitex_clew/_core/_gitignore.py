"""Keep generated files out of bulk staging with directory-local rules."""

import os
from pathlib import Path

from .._git._probe import run_git


def ensure_gitignore(
    directory: Path, rules: bytes, *generated: str, no_index: bool = False
) -> None:
    """Install directory-local rules and ask Git whether they take effect."""
    path = directory / ".gitignore"
    _ensure_trailing_rules(path, rules)

    if not generated:
        return
    inside = run_git(directory, "rev-parse", "--is-inside-work-tree")
    if inside is None or inside.strip() != "true":
        return  # A non-Git project still gets the directory-local rules.
    options = ("--no-index",) if no_index else ()
    for name in generated:
        # check-ignore rejects Git's literal pathspec option. Prefix the filename
        # with ./ so a leading colon is still treated as part of the name.
        ignored = run_git(
            directory,
            "--no-literal-pathspecs",
            "check-ignore",
            *options,
            "-q",
            "--",
            f"./{name}",
        )
        if ignored is None:
            raise PermissionError(
                f"Git could not verify generated-file protection: {directory / name}"
            )


def _ensure_trailing_rules(path: Path, rules: bytes) -> None:
    if path.is_symlink():
        raise PermissionError(f".gitignore is a symbolic link: {path}")
    patterns = rules.splitlines()
    try:
        original = path.read_bytes()
    except FileNotFoundError:
        original = b""
    else:
        if _ends_with_rules(original, patterns):
            return
        if not path.stat().st_mode & 0o222:
            raise PermissionError(f".gitignore is read-only: {path}")

    with path.open("a+b", buffering=0) as ignore:
        _lock_for_append(ignore)
        ignore.seek(0)
        original = ignore.read()
        if not _ends_with_rules(original, patterns):
            newline = b"\r\n" if b"\r\n" in original else b"\n"
            separator = newline if original and not original.endswith(b"\n") else b""
            ignore.write(separator + newline.join([*patterns, b""]))


def _ends_with_rules(content: bytes, patterns: list[bytes]) -> bool:
    lines = [
        line for line in content.splitlines() if line and not line.startswith(b"#")
    ]
    return lines[-len(patterns) :] == patterns


def _lock_for_append(file) -> None:
    """Hold a lock until the file closes."""
    if os.name == "nt":
        import msvcrt

        # Windows byte-range locks also block reads. Lock beyond the file.
        file.seek(1 << 30)
        msvcrt.locking(file.fileno(), msvcrt.LK_LOCK, 1)
    else:
        import fcntl

        fcntl.flock(file.fileno(), fcntl.LOCK_EX)
