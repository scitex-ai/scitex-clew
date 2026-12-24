#!/usr/bin/env python3
"""Claim-set sync: register one registrar's current claims, withdraw the rest.

A tool that registers claims on an author's behalf (a manuscript compiler, a
project script reading a claims spec) knows the CURRENT set of claims, not
the history of what it registered before. When the author deletes a claim
from that spec, plain :func:`add_claim` calls leave the old claim in the
store, in ``claims.json`` and in every total. :func:`sync_claims` closes that
gap: it registers or updates the given claims, then withdraws the claims the
same registrar registered for the same document that are no longer in the set.

Ownership
---------
A claim belongs to ``(registrar, document)`` through two reserved keys of its
``metadata`` (``metadata["registrar"]`` / ``metadata["document"]``), so no
schema change is needed and :func:`add_claim` callers can set them too.
``sync_claims`` only ever changes claims it owns:

- a claim of another registrar, of another document, or registered without a
  registrar is never updated or withdrawn; a spec naming such a claim's id is
  reported as a conflict and left alone;
- a claim registered without a registrar is never withdrawn by any sync.

Withdrawal
----------
A withdrawn claim keeps its row and history: its status becomes
``"withdrawn"`` and the row is hidden (a Store never deletes). Hidden rows are
excluded from :func:`list_claims`, ``claims.json``, the manuscript feed and
every total. Syncing the claim again brings it back.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from pathlib import Path
from typing import Any

from scitex_dev.store import ANY_REVISION

from .._db._paths import project_root as _project_root_cm
from ._batch import claims_batch
from ._model import CLAIM_TYPES, Claim, _generate_claim_id, _row_to_claim
from ._store import _open_store

__all__ = ["WITHDRAWN", "ClaimSpec", "SyncReport", "load_claim_specs", "sync_claims"]

#: The status a withdrawn claim carries (its row is also hidden).
WITHDRAWN = "withdrawn"

#: ``metadata`` keys that record who owns a claim.
OWNER_KEYS = ("registrar", "document")


@dataclass(frozen=True)
class ClaimSpec:
    """One claim as a registrar declares it: :func:`add_claim`'s arguments.

    ``claim_id`` should be given and stable (a figure label, a semantic key):
    without it the id is derived from ``(file_path, line_number, claim_type,
    claim_value)``, so moving or rewording the claim makes it a new claim and
    withdraws the old one.
    """

    file_path: str
    claim_type: str
    claim_id: str | None = None
    line_number: int | None = None
    claim_value: str | None = None
    source_file: str | None = None
    source_session: str | None = None
    value: Any = None
    source_keys: dict | None = None
    tolerance: dict | None = None
    metadata: dict | None = None
    source_references: list[dict] | None = None
    supports: list[str] | None = None

    @classmethod
    def from_dict(cls, data: Mapping) -> ClaimSpec:
        """Build a spec from a mapping (a ``claims.yaml`` entry); unknown keys raise."""
        if not isinstance(data, Mapping):
            raise ValueError(f"a claim spec must be a mapping, got {data!r}")
        names = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - names)
        if unknown:
            raise ValueError(
                f"unknown claim spec key(s) {unknown}; allowed: {sorted(names)}"
            )
        missing = [k for k in ("file_path", "claim_type") if not data.get(k)]
        if missing:
            raise ValueError(f"claim spec {dict(data)!r} is missing {missing}")
        return cls(**dict(data))


@dataclass
class SyncReport:
    """What :func:`sync_claims` did (or, with ``dry_run``, would do).

    Each list holds claim ids. ``conflicts`` holds ``{"claim_id", "reason"}``
    for specs that name a claim this registrar does not own (left untouched).
    """

    registrar: str
    document: str
    dry_run: bool = False
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    withdrawn: list[str] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        """Whether the store changed (or would change)."""
        return bool(self.added or self.updated or self.withdrawn)

    def to_dict(self) -> dict:
        return {**asdict(self), "changed": self.changed}

    def summary(self) -> str:
        """One line: ``added 2, updated 1, unchanged 5, withdrawn 1, conflicts 0``."""
        prefix = "(dry run) " if self.dry_run else ""
        counts = ", ".join(
            f"{name} {len(getattr(self, name))}"
            for name in ("added", "updated", "unchanged", "withdrawn", "conflicts")
        )
        return f"{prefix}{self.registrar} / {self.document}: {counts}"


def _resolve(path: str | None, root: Path | None) -> str | None:
    if not path:
        return None
    p = Path(path)
    if root is not None and not p.is_absolute():
        p = root / p
    return str(p.resolve())


def _prepare(spec: ClaimSpec, registrar: str, document: str, root: Path | None):
    """``(claim_id, add_claim kwargs, declared Claim fields)`` for one spec."""
    from .._core._source_reference import capture_source_references
    from .._db._paths import _find_project_root
    from ._locator import normalize_source_keys, normalize_tolerance
    from ._supports import normalize_supports, pin_file_supports

    if spec.claim_type not in CLAIM_TYPES:
        raise ValueError(
            f"Invalid claim_type '{spec.claim_type}'. Must be one of: {CLAIM_TYPES}"
        )
    metadata = dict(spec.metadata or {})
    for key, want in zip(OWNER_KEYS, (registrar, document)):
        if metadata.get(key, want) != want:
            raise ValueError(
                f"claim {spec.claim_id or spec.file_path}: metadata[{key!r}] is "
                f"{metadata[key]!r}, but this sync is for {key} {want!r}"
            )
        metadata[key] = want
    file_path = _resolve(spec.file_path, root)
    source_file = _resolve(spec.source_file, root)
    if spec.source_keys is not None and not source_file:
        raise ValueError("source_keys needs a source_file to locate into")
    if spec.claim_id is not None:
        claim_id = str(spec.claim_id).strip()
        if not claim_id:
            raise ValueError("claim_id, when given, must be a non-empty string")
    else:
        claim_id = _generate_claim_id(
            file_path, spec.line_number, spec.claim_type, spec.claim_value
        )
    kwargs = {
        **{f.name: getattr(spec, f.name) for f in fields(spec)},
        "file_path": file_path,
        "source_file": source_file,
        "claim_id": claim_id,
        "metadata": metadata,
    }
    source_hash = None
    if source_file and Path(source_file).is_file():
        from .._hash import hash_file

        source_hash = hash_file(source_file)
    base = root if root is not None else _find_project_root()
    supports, support_files = pin_file_supports(
        normalize_supports(spec.supports), base
    )
    references = spec.source_references
    declared = {
        "file_path": file_path,
        "line_number": spec.line_number,
        "claim_type": spec.claim_type,
        "claim_value": spec.claim_value,
        "source_file": source_file,
        "source_hash": source_hash,
        "value": spec.value,
        "source_keys": normalize_source_keys(spec.source_keys) or None,
        "tolerance": normalize_tolerance(spec.tolerance) or None,
        "metadata": metadata,
        "source_references": (
            capture_source_references(references, base) or None if references else None
        ),
        "supports": supports,
        "support_files": support_files,
    }
    if spec.source_session:
        declared["source_session"] = spec.source_session
    return claim_id, kwargs, declared


def _differs(claim: Claim, declared: dict) -> bool:
    """Whether a stored claim differs from what the spec declares.

    What Clew records by itself (git version, a changed source, the verified
    status) is not part of the spec and never makes a claim "updated".
    """
    return any(
        _plain(getattr(claim, name)) != _plain(want) for name, want in declared.items()
    )


def _plain(value):
    """``value`` as the store gives it back (JSON: tuples are lists)."""
    return json.loads(json.dumps(value))


def _withdraw(store, claim_id: str, now: str) -> None:
    key = {"claim_id": claim_id}
    store.put(
        {"claim_id": claim_id, "status": WITHDRAWN, "verified_at": now},
        expected_revision=ANY_REVISION,
    )
    store.hide(key, expected_revision=ANY_REVISION)


def sync_claims(
    registrar: str,
    document: str,
    claims: Iterable[ClaimSpec | Mapping],
    dry_run: bool = False,
    *,
    project_root: str | Path | None = None,
) -> SyncReport:
    """Make ``claims`` the current claim set of ``(registrar, document)``.

    Registers or updates every given claim, then withdraws the claims this
    registrar registered for this document that are not in ``claims``.
    Claims of other registrars or documents, and claims registered without a
    registrar, are never changed.

    Parameters
    ----------
    registrar : str
        Who registers the set (e.g. ``"scitex-writer.figures"``, or a
        project script's name). Recorded as ``metadata["registrar"]``.
    document : str
        The document the set belongs to (e.g. ``"manuscript"``). Recorded as
        ``metadata["document"]``; one document's sync never touches another's.
    claims : iterable of ClaimSpec or mapping
        The complete current set. Mappings take :class:`ClaimSpec`'s keys.
        An empty set withdraws every claim this registrar has for the document.
    dry_run : bool
        Report what would change without writing anything.
    project_root : str or Path, optional
        The project to sync (relative paths in the specs resolve against it).
        Default: resolved from the working directory, like :func:`add_claim`.

    Returns
    -------
    SyncReport
        Claim ids that were added, updated, unchanged and withdrawn, and the
        specs left alone because another owner holds their id.
    """
    for name, val in (("registrar", registrar), ("document", document)):
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"{name} must be a non-empty string, got {val!r}")
    root = Path(project_root).resolve() if project_root is not None else None
    specs = [c if isinstance(c, ClaimSpec) else ClaimSpec.from_dict(c) for c in claims]
    report = SyncReport(registrar=registrar, document=document, dry_run=dry_run)
    with _project_root_cm(root):
        # Inside the project scope: ``file:`` supports resolve against it.
        prepared = [_prepare(s, registrar, document, root) for s in specs]
        ids = [cid for cid, _, _ in prepared]
        dupes = sorted({cid for cid in ids if ids.count(cid) > 1})
        if dupes:
            raise ValueError(f"claim ids appear more than once in the set: {dupes}")
        store = _open_store()
        try:
            stored = {
                r.values["claim_id"]: _row_to_claim(r)
                for r in store.rows(include_hidden=False)
            }
        finally:
            store.close()
        mine = (registrar, document)
        to_register = []
        for cid, kwargs, declared in prepared:
            claim = stored.get(cid)
            if claim is None:  # new, or withdrawn/removed earlier
                report.added.append(cid)
                to_register.append(kwargs)
            elif (claim.registrar, claim.document) != mine:
                reason = (
                    f"registered by {claim.registrar!r} for document {claim.document!r}"
                    if claim.registrar
                    else "registered without a registrar"
                )
                report.conflicts.append({"claim_id": cid, "reason": reason})
            elif _differs(claim, declared) or claim.status == "superseded":
                report.updated.append(cid)
                to_register.append(kwargs)
            else:
                report.unchanged.append(cid)
        report.withdrawn.extend(
            cid
            for cid, claim in stored.items()
            if cid not in set(ids) and (claim.registrar, claim.document) == mine
        )
        if dry_run or not report.changed:
            return report

        from ._mutate import _auto_export
        from ._register import add_claim

        with claims_batch():
            for kwargs in to_register:
                add_claim(**kwargs)
            now = datetime.now().isoformat()
            store = _open_store()
            try:
                for cid in report.withdrawn:
                    _withdraw(store, cid, now)
            finally:
                store.close()
            _auto_export("sync_claims")
    return report


def load_claim_specs(path: str | Path) -> list[dict]:
    """Read claim specs from a YAML or JSON file.

    The file holds a list of claim mappings, or a mapping with a ``claims``
    list (other top-level keys are ignored). A file without any list raises:
    an empty set withdraws every claim, so it has to be written as
    ``claims: []`` and cannot come from a truncated or misspelt file.
    """
    import yaml

    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, Mapping):
        data = data.get("claims")
    if data is None:
        raise ValueError(
            f"{path}: no claims list found; write 'claims: []' to withdraw them all"
        )
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a list of claims or a 'claims' list")
    return data


# EOF
