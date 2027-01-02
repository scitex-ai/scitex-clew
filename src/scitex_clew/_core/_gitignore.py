"""Keep generated files out of bulk staging with directory-local rules."""

from pathlib import Path

from .._git._probe import run_git


def ensure_gitignore(directory: Path, rules: bytes, *generated: str) -> None:
    """Install directory-local rules and ask Git whether they take effect."""
    path = directory / ".gitignore"
    try:
        with path.open("xb") as ignore:
            ignore.write(rules)
    except FileExistsError:
        # Preserve existing rules. Accept comments, blank lines and CRLF.
        if path.is_symlink() or _patterns(path.read_bytes()) != rules.splitlines():
            raise PermissionError(f"existing .gitignore prevents protection: {path}")

    inside = run_git(directory, "rev-parse", "--is-inside-work-tree")
    if inside is None or inside.strip() != "true":
        return  # A non-Git project still gets the directory-local rules.
    # A public signing key may already have been deliberately committed.
    # Check ignore precedence independently of the current Git index.
    for name in (".gitignore", *generated):
        # check-ignore rejects Git's literal pathspec option. Prefix the filename
        # with ./ so a leading colon is still treated as part of the name.
        ignored = run_git(
            directory,
            "--no-literal-pathspecs",
            "check-ignore",
            "--no-index",
            "-q",
            "--",
            f"./{name}",
        )
        if ignored is None:
            raise PermissionError(
                f"Git could not verify generated-file protection: {directory / name}"
            )


def _patterns(rules: bytes) -> list[bytes]:
    return [line for line in rules.splitlines() if line and not line.startswith(b"#")]
