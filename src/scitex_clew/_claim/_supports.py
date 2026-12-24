#!/usr/bin/env python3
"""Claim-to-claim supports: what a claim rests on, stored without new columns.

A sentence such as a conclusion is an inference that rests on evidence: the
statistics, figures, tables and values it cites, a cited reference, or (for a
methods sentence) the code or config it describes. Clew checks the chain of
evidence, not whether the inference is valid.

A support entry is one string:

* ``"<claim_id>"`` -- a registered value, statistic, figure or table claim;
* ``"cite:<bib key>"`` -- a citation claim (:mod:`scitex_clew._citation`);
* ``"file:<path>"`` -- a code or config file, hash-pinned at registration
  (project-relative when inside the project).

A ``text`` claim is never evidence: a sentence rests on evidence, not on
another sentence.

Storage: no new column
----------------------
The list lives in the claim's existing ``metadata`` JSON column, under the
reserved key :data:`SUPPORTS_KEY` (and the pinned file hashes under
:data:`SUPPORT_FILES_KEY`). A new column would make every existing store run
``ALTER TABLE`` when it is opened (scitex-dev's additive schema evolution),
which fails for a least-privilege role that may read and write rows but not
change the schema. A separate table would need ``CREATE TABLE`` on open, the
same privilege. The metadata column exists in every deployed store, so old
stores keep working with no DDL. The reserved keys are split off on read:
callers see their own ``metadata`` verbatim and the supports as
``Claim.supports``.

Legacy form
-----------
``register_intermediate`` used to pack ``{"name", "value", "supports"}`` as
JSON into ``claim_value``. Such rows still read back their supports
(:func:`legacy_supports`); :func:`migrate_claim_supports` moves them into
the metadata key, resolving a legacy intermediate's ``name`` to its id.
"""

from __future__ import annotations

import json
from pathlib import Path

__all__ = [
    "CITE_PREFIX",
    "EVIDENCE_TYPES",
    "FILE_PREFIX",
    "SUPPORTS_KEY",
    "SUPPORT_FILES_KEY",
    "check_support_graph",
    "legacy_supports",
    "migrate_claim_supports",
    "normalize_supports",
    "pin_file_supports",
    "split_metadata",
    "store_metadata",
]

SUPPORTS_KEY = "clew:supports"
SUPPORT_FILES_KEY = "clew:support_files"
#: Reserved: the git version of the claim's files (``Claim.git``).
GIT_KEY = "clew:git"
#: Reserved: the source changed to another script (:mod:`._source_change`).
SOURCE_CHANGE_KEY = "clew:source_change"
_RESERVED = (SUPPORTS_KEY, SUPPORT_FILES_KEY, GIT_KEY, SOURCE_CHANGE_KEY)
CITE_PREFIX = "cite:"
FILE_PREFIX = "file:"
#: Claim types that can be evidence for another claim.
EVIDENCE_TYPES = ("value", "statistic", "figure", "table")


def normalize_supports(supports) -> list[str]:
    """A clean, de-duplicated list of support entries (order kept)."""
    if supports is None:
        return []
    if isinstance(supports, str) or not hasattr(supports, "__iter__"):
        raise ValueError("supports must be a list of claim ids")
    out: list[str] = []
    for entry in supports:
        if not isinstance(entry, str) or not entry.strip():
            raise ValueError(f"support entries must be non-empty strings: {entry!r}")
        entry = entry.strip()
        if entry not in out:
            out.append(entry)
    return out


def split_metadata(raw: dict | None) -> tuple[dict | None, list[str], dict]:
    """Stored metadata -> ``(caller metadata, supports, pinned file hashes)``."""
    if not isinstance(raw, dict):
        return raw, [], {}
    caller = {k: v for k, v in raw.items() if k not in _RESERVED}
    supports = list(raw.get(SUPPORTS_KEY) or [])
    files = dict(raw.get(SUPPORT_FILES_KEY) or {})
    if not caller and any(key in raw for key in _RESERVED):
        caller = None
    return caller, supports, files


def store_metadata(
    caller: dict | None, supports: list[str], files: dict
) -> dict | None:
    """The metadata value to store: the caller's keys plus the reserved ones."""
    if not supports:
        return caller
    if caller and (SUPPORTS_KEY in caller or SUPPORT_FILES_KEY in caller):
        raise ValueError(f"metadata keys {SUPPORTS_KEY!r} are reserved; use supports=")
    out = dict(caller or {})
    out[SUPPORTS_KEY] = list(supports)
    if files:
        out[SUPPORT_FILES_KEY] = dict(files)
    return out


def has_native_supports(raw: dict | None) -> bool:
    return isinstance(raw, dict) and SUPPORTS_KEY in raw


def legacy_supports(claim_value: str | None) -> list[str] | None:
    """Supports packed into ``claim_value`` by the old ``register_intermediate``."""
    if not claim_value or not claim_value.startswith("{"):
        return None
    try:
        payload = json.loads(claim_value)
    except ValueError:
        return None
    if not isinstance(payload, dict) or not isinstance(payload.get("supports"), list):
        return None
    return [s for s in payload["supports"] if isinstance(s, str) and s.strip()]


def legacy_name(claim_value: str | None) -> str | None:
    """The ``name`` of an old ``register_intermediate`` claim, if it is one."""
    if legacy_supports(claim_value) is None:
        return None
    name = json.loads(claim_value).get("name")
    return name if isinstance(name, str) and name else None


def resolve_file(entry: str, root: Path) -> Path:
    """The file a ``file:`` entry names (relative entries resolve against root)."""
    path = Path(entry[len(FILE_PREFIX) :])
    return path if path.is_absolute() else root / path


def pin_file_supports(supports: list[str], root: Path) -> tuple[list[str], dict]:
    """Normalise ``file:`` entries to project-relative paths and pin their hashes."""
    from .._hash import hash_file

    entries: list[str] = []
    files: dict[str, str] = {}
    for entry in supports:
        if not entry.startswith(FILE_PREFIX):
            entries.append(entry)
            continue
        path = resolve_file(entry, root).resolve()
        if not path.is_file():
            raise ValueError(f"support {entry!r}: no such file: {path}")
        try:
            name = path.relative_to(root.resolve()).as_posix()
        except ValueError:
            name = str(path)
        entry = FILE_PREFIX + name
        if entry not in entries:
            entries.append(entry)
        files[entry] = hash_file(path)
    return entries, files


def _claim_edges(rows) -> dict[str, list[str]]:
    """``{claim_id: [supported-by claim ids]}`` over stored rows."""
    from ._model import _decode_json

    edges: dict[str, list[str]] = {}
    for row in rows:
        v = row.values
        raw = _decode_json(v.get("metadata"))
        if has_native_supports(raw):
            supports = split_metadata(raw)[1]
        else:
            supports = legacy_supports(v.get("claim_value")) or []
        edges[v["claim_id"]] = [
            s for s in supports if not s.startswith((CITE_PREFIX, FILE_PREFIX))
        ]
    return edges


def check_support_graph(claim_id: str, supports: list[str], rows) -> None:
    """Refuse self-support, a text claim as evidence, and a cycle (ValueError)."""
    if claim_id in supports:
        raise ValueError(f"claim {claim_id!r} cannot support itself")
    types = {r.values["claim_id"]: r.values.get("claim_type") for r in rows}
    for entry in supports:
        if types.get(entry) == "text":
            raise ValueError(
                f"claim {entry!r} is a text claim and cannot be evidence; a claim "
                f"rests on {', '.join(EVIDENCE_TYPES)}, cite: or file: supports"
            )
    edges = _claim_edges(rows)
    edges[claim_id] = [
        s for s in supports if not s.startswith((CITE_PREFIX, FILE_PREFIX))
    ]
    # Depth-first from each support: reaching claim_id again closes a cycle.
    for start in edges[claim_id]:
        stack = [(start, [claim_id, start])]
        seen: set[str] = set()
        while stack:
            node, path = stack.pop()
            if node == claim_id:
                raise ValueError(f"supports form a cycle: {' -> '.join(path)}")
            if node in seen:
                continue
            seen.add(node)
            stack.extend((nxt, [*path, nxt]) for nxt in edges.get(node, ()))


def check_new_supports(claim_id: str, metadata: dict | None) -> None:
    """:func:`check_support_graph` for a claim about to be stored."""
    supports = split_metadata(metadata)[1]
    if not supports:
        return
    from ._store import _open_store

    store = _open_store()
    try:
        rows = store.rows()
    finally:
        store.close()
    check_support_graph(claim_id, supports, rows)


def migrate_claim_supports(*, dry_run: bool = False) -> dict:
    """Move legacy ``claim_value`` supports into the metadata key (no DDL).

    Each legacy entry is resolved to a claim id: an existing id is kept, a
    legacy intermediate's ``name`` becomes that claim's id, anything else is
    kept as written (it then verifies as ``SUPPORT_MISSING``, never dropped
    silently). Returns ``{"migrated": {id: [supports]}, "unresolved": {id:
    [entries]}}``.
    """
    from scitex_dev.store import ANY_REVISION

    from ._model import _decode_json
    from ._store import _open_store

    store = _open_store()
    try:
        rows = store.rows()
        ids = {r.values["claim_id"] for r in rows}
        by_name = {}
        for r in rows:
            name = legacy_name(r.values.get("claim_value"))
            if name:
                by_name.setdefault(name, r.values["claim_id"])
        migrated: dict[str, list[str]] = {}
        unresolved: dict[str, list[str]] = {}
        for r in rows:
            v = r.values
            raw = _decode_json(v.get("metadata"))
            legacy = legacy_supports(v.get("claim_value"))
            if not legacy or has_native_supports(raw):
                continue
            resolved = []
            for entry in legacy:
                target = entry if entry in ids else by_name.get(entry, entry)
                if target not in ids:
                    unresolved.setdefault(v["claim_id"], []).append(entry)
                if target not in resolved and target != v["claim_id"]:
                    resolved.append(target)
            migrated[v["claim_id"]] = resolved
            if not dry_run:
                meta = store_metadata(
                    raw if isinstance(raw, dict) else None, resolved, {}
                )
                store.put(
                    {"claim_id": v["claim_id"], "metadata": json.dumps(meta)},
                    expected_revision=ANY_REVISION,
                )
    finally:
        store.close()
    return {"migrated": migrated, "unresolved": unresolved, "dry_run": dry_run}


# EOF
