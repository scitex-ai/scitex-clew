"""The strict source rule: EVERY start of a claim's chain must be registered.

A list with ``"every_start": true`` asks for more than one good root. What a
chain starts from is taken from the lineage resolver
(:func:`scitex_clew._chain._routes.resolve_lineage`), which binds an input to
the run that wrote these BYTES before they were read, never by path alone. So
these are starts, and each must be in the list with the same bytes:

* an input that no recorded run wrote before it was read, also when a run
  writes the same path afterwards, or wrote other bytes to it;
* the claim's own file, when the run it names did not write these bytes;
* a run that read no data at all: what it wrote came from its own text.

The walk ends at a listed file, also when a recorded run made it (a download):
the author vouches for it.

Settings files (YAML or TOML below ``config/``) that are not in the list are
no data and do not refuse a claim, and they do not ground one either. They are
a person's free choices: :func:`unlisted_settings` names them.

Not seen here: a value typed into a script that also reads listed data. Only
running again with changed input shows that.
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass
from pathlib import Path

from .._chain._routes import resolve_lineage, resolve_producer
from .._hash import hashes_match

_SHOWN = 3
#: Runs in a row. A cut chain would call its first run one without data.
_LONGEST_CHAIN = 10_000
_SETTINGS_SUFFIXES = {".yaml", ".yml", ".toml"}
_CODE_SUFFIXES = {".py", ".ipynb", ".r", ".jl", ".m", ".sh"}


@dataclass(frozen=True)
class Start:
    """One thing a chain starts from: a file as it was read, or a run."""

    path: str  # absolute path, or "" for a run that read no data
    hash: str
    session: str = ""


def _absolute(file_path: str) -> str:
    try:
        return str(Path(file_path).resolve())
    except OSError:
        return file_path


def _is_listed(abspath: str, file_hash, manifest) -> bool:
    """A valid entry of the list, read with the listed bytes."""
    return hashes_match(file_hash, manifest.pinned_for(abspath))


def is_settings_file(abspath: str, manifest) -> bool:
    """YAML or TOML below ``config/`` of the project, and not in the list."""
    path = Path(abspath)
    return (
        path.suffix.lower() in _SETTINGS_SUFFIXES
        and path.is_relative_to(Path(_absolute(str(manifest.root))) / "config")
        and all(str(entry.abspath) != abspath for entry in manifest.entries)
    )


def chain_starts(claim, manifest, db) -> list[Start]:
    """Everything the chain of ``claim`` starts from, settings files included."""
    if not claim.source_file:
        return []
    source, source_hash = _absolute(claim.source_file), claim.source_hash or ""
    if _is_listed(source, source_hash, manifest):
        return [Start(source, source_hash)]
    session = claim.source_session or resolve_producer(db, source, claim.source_hash)
    wrote_it = session and any(
        _absolute(rec["file_path"]) == source and hashes_match(rec["hash"], source_hash)
        for rec in db.get_file_records(session, role="output")
    )
    if not wrote_it:
        return [Start(source, source_hash)]

    lineage = resolve_lineage([session], db=db, max_depth=_LONGEST_CHAIN)
    bound: dict[str, list] = {}
    for binding in lineage.bindings:
        bound.setdefault(binding.child, []).append(binding)
    starts: list[Start] = []
    parents: dict[str, set[str]] = {}
    with_data: set[str] = set()  # runs that read data from outside the chain
    queue = [session]
    while queue:
        sid = queue.pop()
        if sid in parents:
            continue
        parents[sid] = set()
        for item in [*lineage.unbound_inputs.get(sid, []), *bound.get(sid, [])]:
            path, parent = _absolute(item.file_path), getattr(item, "parent", None)
            if parent and not _is_listed(path, item.hash, manifest):
                parents[sid].add(parent)
                continue
            # The walk ends at a listed file, whoever made it: the author vouches.
            starts.append(Start(path, item.hash or "", sid))
            if not is_settings_file(path, manifest):
                with_data.add(sid)
        queue.extend(parents[sid])
    # Data must come in from outside: runs that only feed each other have none.
    while grown := {s for s in parents.keys() - with_data if parents[s] & with_data}:
        with_data |= grown
    starts += [Start("", "", sid) for sid in parents.keys() - with_data]
    return sorted(set(starts), key=lambda s: (s.path, s.session))


def bad_starts(claim, manifest, db) -> list[Start]:
    """The starts that are not a valid, unchanged source of the list."""
    return [
        start
        for start in chain_starts(claim, manifest, db)
        if not is_settings_file(start.path, manifest)
        and not _is_listed(start.path, start.hash, manifest)
    ]


def every_start_registered(claim, manifest, db) -> bool:
    """True when the chain has starts and every one of them is registered."""
    return bool(chain_starts(claim, manifest, db)) and not bad_starts(
        claim, manifest, db
    )


def unlisted_settings(claim, manifest, db) -> list[str]:
    """Settings files the chain read that are not in the list."""
    return sorted(
        {
            start.path
            for start in chain_starts(claim, manifest, db)
            if is_settings_file(start.path, manifest)
        }
    )


def support_file_allowed(file_path: str, manifest) -> bool:
    """A ``file:`` support is code, settings or a listed source, never other data."""
    path = Path(file_path)
    abspath = _absolute(str(path if path.is_absolute() else Path(manifest.root) / path))
    return (
        path.suffix.lower() in _CODE_SUFFIXES
        or is_settings_file(abspath, manifest)
        or manifest.pinned_for(abspath) is not None
    )


def _why(start: Start, manifest) -> str:
    if not start.path:
        return f"run {start.session} (read no data: its values are typed or made up)"
    name = shlex.quote(start.path)
    for entry in manifest.entries:
        if str(entry.abspath) == start.path:
            reason = {
                "TAMPERED": "changed since it was listed",
                "MISSING": "missing",
            }.get(entry.reason, "the run read other bytes than the listed ones")
            return f"{name} ({reason})"
    return f"{name} (not in the list)"


def refusal(claim, manifest, db) -> str:
    """Which starts are not registered, and what the author can do."""
    bad = bad_starts(claim, manifest, db)
    if not bad:
        return (
            "Unsourced: it rests on no value of the listed data: name the file it "
            "comes from, or support it with claims that do"
        )
    more = len(bad) - _SHOWN
    return (
        "Unsourced: every file the chain starts from must be original data of "
        "this project's list. Not so: "
        + ", ".join(_why(start, manifest) for start in bad[:_SHOWN])
        + (f" (and {more} more)" if more > 0 else "")
        + ". Compute the value in a recorded run from the listed data only "
        "(shown by: clew list-sources). Only the author changes the list"
    )


# EOF
