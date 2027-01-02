#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Registered-source manifest — host-side, hash-pinned trust whitelist.

Why this exists
---------------
``green = link-hash-consistency`` is not enough: a claim can be
link-hash-consistent yet reach NO true source (its provenance chain
terminates at a hand-made leaf). This module loads a human-registered
whitelist of *trusted source files*, each pinned by ``sha256``, so the
verify/export gate can demote an otherwise-green-but-ungrounded claim to
the ``unsourced`` verdict.

Manifest format (JSON)::

    {
      "schema": "sources-1.0",
      "sources": [{"path": "<relpath>", "sha256": "<hex>"}],
      "signature": null
    }

* ``path`` is relative to the project root (the ``.scitex/`` parent).
* ``sha256`` is the full 64-char hex digest of the file at registration
  time (the flat per-file v0.2 contract locked with scitex-dataset — NOT
  the nested ``digest{algo,value,of}`` capsule digest).
* ``every_start`` (optional, default ``false``): ``true`` asks that EVERY file
  a claim's chain starts from is registered and unchanged, not only one of
  them (see :func:`._gate.is_grounded`). It is part of the signed content.
* ``signature`` holds the manifest's Ed25519 signature (default ``null``
  for an unsigned manifest). Signature enforcement is LIVE and OPT-IN:
  committing ``<root>/.scitex/clew/signed/signing.pub`` activates it (see
  ``_check_manifest_signature``), after which an unsigned or badly-signed
  manifest is UNTRUSTED and anchors nothing (``SourcesManifest.trusted``).
  It fails CLOSED — if the pubkey is committed but verification is unavailable
  (python-cryptography / the ``[all]`` extra absent) the manifest is treated as
  untrusted, so signing cannot be bypassed by dropping the crypto dependency.
  (:func:`verify_signature` is a legacy no-op seam, superseded by
  ``_check_manifest_signature``.)

Resolution tiers: tier1 explicit arg > tier2 ``$SCITEX_CLEW_SOURCES`` >
tier3 ``<project_root>/.scitex/clew/signed/sources.json``. (This used to be
described as mirroring clew's store-path resolution; the store is no
longer a file and has no path tiers, so these tiers now stand alone.)

This manifest is READ by verify/export; it is NEVER written by verify or
any agent-facing code path. The only sanctioned writer is the
``clew register-source`` CLI (human-run) — see :mod:`._writer`.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, List, Optional, Set, Tuple, Union

from .._core import getLogger
from .._db._core import _find_project_root

_log = getLogger(__name__)

SOURCES_SCHEMA = "sources-1.0"

#: Folders of ``.scitex/clew`` a manifest can lie in (besides itself).
MANIFEST_FOLDERS = ("signed", "user_definitions")


def full_sha256(path: Union[str, Path]) -> str:
    """Return the full 64-char sha256 hex digest of ``path`` (streamed)."""
    hasher = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(8192), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


@dataclass
class SourceEntry:
    """One registered source: a hash-pinned trusted file.

    ``valid`` is the tamper-check outcome — ``True`` iff the file exists on
    disk AND its current sha256 equals the pinned value. An invalid entry is
    NOT a trust anchor and is surfaced loudly (``reason`` says why).
    """

    path: str  # relpath as stored in the manifest
    sha256: str  # pinned full hex digest
    abspath: Path  # resolved absolute path (root / path)
    valid: bool
    reason: str  # "OK" | "MISSING" | "TAMPERED"

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "sha256": self.sha256,
            "abspath": str(self.abspath),
            "valid": self.valid,
            "reason": self.reason,
        }


@dataclass
class SourcesManifest:
    """A loaded, tamper-checked registered-source manifest.

    ``active`` is the OPT-IN switch: the gate fires as soon as a source is
    registered, a ``signing.pub`` is committed, or a manifest was asked for by
    name. Only a project with none of these has no gate: its absent manifest
    loads as ``None`` (see :func:`load_sources_manifest`), an empty one is
    ``active is False``. A manifest that is asked for but cannot be used is
    active and grounds nothing; ``problem`` says why.
    """

    schema: str
    root: Path
    path: Path
    entries: List[SourceEntry] = field(default_factory=list)
    signature: Optional[Any] = None
    # Signature enforcement (set by load_sources_manifest). ``signing_enforced``
    # is True iff a ``signed/signing.pub`` is committed for this project; when
    # enforced, ``signature_valid`` is the Ed25519 verification result. When NOT
    # enforced (no committed pubkey) ``signature_valid`` is None and the manifest
    # is trusted as before (opt-in — zero behavior change until a key is added).
    signing_enforced: bool = False
    signature_valid: Optional[bool] = None
    #: Whose signature it is (:class:`._keys.SignatureState`), when checked.
    signature_state: Optional[Any] = None
    #: False for a manifest that was asked for but does not exist.
    found: bool = True
    #: True: every start of a chain must be registered, not only one of them.
    every_start: bool = False

    @property
    def valid_entries(self) -> List[SourceEntry]:
        return [e for e in self.entries if e.valid]

    @property
    def invalid_entries(self) -> List[SourceEntry]:
        return [e for e in self.entries if not e.valid]

    @property
    def trusted(self) -> bool:
        """False iff signing is ENFORCED but the manifest's signature is
        missing/invalid — an untrusted manifest anchors NOTHING (so a tampered
        or unsigned-under-an-enforcing-key manifest cannot ground any claim:
        "without the key it can't be run/edited")."""
        if not self.found:
            return False
        return not (self.signing_enforced and not self.signature_valid)

    @property
    def problem(self) -> str:
        """Why this manifest can ground no claim at all (``""`` when it can)."""
        if not self.found:
            missing = f"the source manifest {self.path} does not exist"
            if not self.signing_enforced:
                return missing
            return (
                f"{missing}, but this project has a signing.pub, so a signed list "
                "of its original data is expected: the author names the files with "
                "`clew register-source FILE ...` and signs the list with `clew sign`"
            )
        if not self.trusted:
            if self.signature_state is not None:
                return f"the source manifest {self.path} {self.signature_state.text}"
            return (
                f"the source manifest {self.path} has no valid signature for the "
                "committed signing.pub: re-sign it with `clew sign`"
            )
        if self.every_start and not self.entries:
            return f"{self.path} asks that every start is listed, and lists no source"
        if self.entries and not self.valid_entries:
            listed = ", ".join(f"{e.path} {e.reason}" for e in self.entries[:3])
            more = ", ..." if len(self.entries) > 3 else ""
            return (
                f"none of the {len(self.entries)} source(s) registered in "
                f"{self.path} can be used under {self.root}: {listed}{more}"
            )
        return ""

    @property
    def active(self) -> bool:
        """Gate FIRES iff signing is enforced (a committed signing.pub), a
        source is registered (usable or not), the list asks for
        ``every_start`` (also with no source left in it), or the manifest was asked for
        and is not there. A manifest that cannot be used blocks its claims
        instead of making the gate go dormant."""
        return (
            self.signing_enforced
            or bool(self.entries)
            or self.every_start
            or not self.found
        )

    def anchor_paths(self) -> Set[str]:
        """Resolved absolute paths of the VALID anchors (for grounding); EMPTY
        when the manifest is untrusted (unsigned/tampered under an enforcing key)."""
        if not self.trusted:
            return set()
        return {str(e.abspath) for e in self.valid_entries}

    def pinned_for(self, abspath: str) -> Optional[str]:
        """Pinned sha256 for a VALID anchor at ``abspath`` (else ``None``);
        always ``None`` when the manifest is untrusted."""
        if not self.trusted:
            return None
        for e in self.valid_entries:
            if str(e.abspath) == abspath:
                return e.sha256
        return None


def _project_root_for(sources_path: Path) -> Path:
    """Project root a manifest's relpaths resolve against.

    A manifest in ``<root>/.scitex/clew/`` or one of its manifest folders
    (:data:`MANIFEST_FOLDERS`) belongs to ``<root>``, from whatever directory
    it is read. The path is taken as written first, so a linked ``.scitex/``
    keeps its project. For a manifest elsewhere, fall back to the cwd-based
    project-root walk (same as the DB resolver).
    """
    for p in (Path(os.path.abspath(sources_path)), sources_path.resolve()):
        folder = p.parent.parent if p.parent.name in MANIFEST_FOLDERS else p.parent
        if folder.name == "clew" and folder.parent.name == ".scitex":
            return folder.parent.parent
    return _find_project_root()


def find_signing_pub(
    sources_path: Path, root: Optional[Union[str, Path]] = None
) -> Optional[Path]:
    """The committed ``signing.pub`` that applies to a manifest, else ``None``.

    The first of: the one of the manifest's project (``root``, or the project
    it lies in), one beside the manifest, and, when no ``root`` is given, the
    one of the current project.
    """
    owner = Path(root) if root is not None else _project_root_for(sources_path)
    candidates = [_signing_pub_of(owner), sources_path.parent / "signing.pub"]
    if root is None:
        candidates.append(_signing_pub_of(_find_project_root()))
    # keys.json alone still says that lists are signed here (see _keys).
    return next(
        (p for p in candidates if p.exists() or p.with_name("keys.json").exists()),
        None,
    )


def _signing_pub_of(root: Path) -> Path:
    return root / ".scitex" / "clew" / "signed" / "signing.pub"


def resolve_sources_path(
    sources_path: Optional[Union[str, Path]] = None,
) -> Tuple[Path, str]:
    """Resolve the manifest path via the three-tier precedence.

    tier1 explicit arg > tier2 ``$SCITEX_CLEW_SOURCES`` > tier3
    ``<project_root>/.scitex/clew/signed/sources.json``. The store-path resolver
    this once mirrored is gone — the store is not a file.

    Returns
    -------
    tuple of (Path, str)
        The resolved path and a human-readable label of the producing tier.
        This function only resolves — it neither creates nor requires the
        file.
    """
    if sources_path is not None:
        return Path(sources_path), "explicit sources_path argument"
    env_path = os.environ.get("SCITEX_CLEW_SOURCES")
    if env_path:
        return Path(env_path), "SCITEX_CLEW_SOURCES environment variable"
    # tier3: prefer the canonical signable location signed/sources.json, then
    # user_definitions/ (pre-rename), then the flat legacy path (see
    # _resolve_sources_tier3).
    return _resolve_sources_tier3(_find_project_root() / ".scitex" / "clew")


def _resolve_sources_tier3(clew_dir: Path) -> Tuple[Path, str]:
    """Tier-3 manifest precedence within a ``.scitex/clew`` dir.

    signed/sources.json > user_definitions/sources.json (pre-rename) > flat
    legacy sources.json. If none exists yet, default NEW manifests to signed/ so
    register-source + sign + the gate all share one canonical location. Split
    out (taking ``clew_dir`` explicitly) so it is exercisable against a real temp
    dir without patching the project-root walk.
    """
    signed = clew_dir / "signed" / "sources.json"
    for candidate, label in (
        (signed, "signed/ manifest (project-root walk)"),
        (
            clew_dir / "user_definitions" / "sources.json",
            "user_definitions/ manifest (pre-rename, project-root walk)",
        ),
        (clew_dir / "sources.json", "legacy .scitex/clew/sources.json"),
    ):
        if candidate.exists():
            return candidate, label
    return signed, "signed/ default (project-root walk; not yet created)"


def verify_signature(raw: dict, signature: Optional[str]) -> bool:
    """Legacy no-op signature seam — SUPERSEDED by ``_check_manifest_signature``.

    Signature enforcement is now LIVE via ``_check_manifest_signature``
    (opt-in through a committed ``signing.pub``, Ed25519, fail-closed), wired
    into :func:`load_sources_manifest`. This seam predates that path, is not
    the enforcement point, and always returns ``True``; trust is determined by
    ``SourcesManifest.trusted`` / ``SourcesManifest.active``. Retained
    for back-compat (still exported) — do not use it to gate trust.
    """
    return True


def _check_manifest_signature(
    raw: dict, pubkey_path: Optional[Path]
) -> Tuple[bool, Optional[bool], Optional[Any]]:
    """Determine signature-enforcement state for a manifest.

    Enforcement is OPT-IN: it activates only when a public key is committed
    (``pubkey_path``, see :func:`find_signing_pub`). Returns
    ``(signing_enforced, signature_valid, signature_state)``:

    * no committed pubkey -> ``(False, None, None)`` — signing NOT enforced (zero
      behavior change; the manifest stays trusted as before).
    * pubkey present -> ``(True, <signed by a current key>, <state>)`` — the
      manifest must carry a valid signature by a current key of the project
      (:func:`._keys.signature_state`), else it is untrusted and anchors nothing.

    Fails CLOSED: if a pubkey is committed but verification is unavailable
    (python-cryptography / the ``[all]`` extra not installed here), returns
    ``(True, False, None)`` — an unverifiable manifest is untrusted, so signing cannot
    be bypassed by dropping the crypto dependency.
    """
    if pubkey_path is None:
        return False, None, None

    try:
        from ._keys import signature_state

        state = signature_state(raw, pubkey_path)
    except RuntimeError as exc:  # pragma: no cover - only when [all] is absent
        _log.warning(
            "clew: signing.pub is committed at %s but signature verification is "
            "unavailable (%s) — the manifest is treated as UNTRUSTED. Install "
            "scitex-clew[all] in this environment to verify signed sources.",
            pubkey_path,
            exc,
        )
        return True, False, None

    if not state.valid:
        _log.warning(
            "clew: the source manifest %s. Until then every claim is unsourced "
            "(signing.pub: %s).",
            state.text,
            pubkey_path,
        )
    return True, state.valid, state


def load_sources_manifest(
    sources_path: Optional[Union[str, Path]] = None,
    *,
    root: Optional[Union[str, Path]] = None,
    required: bool = False,
) -> Optional[SourcesManifest]:
    """Load + tamper-check the registered-source manifest.

    Parameters
    ----------
    sources_path : str or Path, optional
        Explicit manifest path (tier 1). Falls through to
        ``$SCITEX_CLEW_SOURCES`` (tier 2) then the tier-3 default.
    root : str or Path, optional
        Project root the manifest relpaths resolve against. When ``None``,
        derived from the manifest location (canonical layout) or the cwd
        project-root walk.
    required : bool, optional
        The caller was asked for this very manifest: a missing file then
        loads as an active manifest that grounds nothing, not as ``None``.
        Always so for the file named by ``$SCITEX_CLEW_SOURCES``.

    Returns
    -------
    SourcesManifest or None
        ``None`` when the manifest file does not exist, was not asked for by
        name and no ``signing.pub`` is committed — the gate is then INACTIVE
        (opt-in: zero behavior change). A present manifest is parsed,
        schema-validated, and every entry tamper-checked (recompute each
        file's sha256 vs the pinned value).

    Raises
    ------
    ValueError
        On a malformed manifest (not JSON, wrong schema string, missing
        ``sources`` list, or a malformed entry). Fail-loud, never silent-empty.
    """
    resolved, _tier = resolve_sources_path(sources_path)
    resolved = Path(resolved)
    root_path = Path(root) if root is not None else _project_root_for(resolved)
    pubkey_path = find_signing_pub(resolved, root)
    if not resolved.exists():
        named = os.environ.get("SCITEX_CLEW_SOURCES")
        if not (required or pubkey_path or (named and Path(named) == resolved)):
            return None  # opt-in: no manifest => gate inactive
        missing = SourcesManifest(
            schema=SOURCES_SCHEMA,
            root=root_path,
            path=resolved,
            signing_enforced=pubkey_path is not None,
            signature_valid=False if pubkey_path is not None else None,
            found=False,
        )
        _warn_problem(missing)
        return missing

    try:
        raw = json.loads(resolved.read_text())
    except (json.JSONDecodeError, OSError) as exc:
        raise ValueError(
            f"Registered-source manifest is malformed (not valid JSON): "
            f"{resolved} — {exc}"
        ) from exc

    if not isinstance(raw, dict):
        raise ValueError(
            f"Registered-source manifest must be a JSON object: {resolved}"
        )
    schema = raw.get("schema")
    if schema != SOURCES_SCHEMA:
        raise ValueError(
            f"Registered-source manifest has unexpected schema {schema!r} "
            f"(expected {SOURCES_SCHEMA!r}): {resolved}"
        )
    sources = raw.get("sources")
    if not isinstance(sources, list):
        raise ValueError(
            f"Registered-source manifest 'sources' must be a list: {resolved}"
        )

    signature = raw.get("signature")
    every_start = raw.get("every_start", False)
    if not isinstance(every_start, bool):
        raise ValueError(
            f"Registered-source manifest 'every_start' must be true or false: {resolved}"
        )

    entries: List[SourceEntry] = []
    for i, item in enumerate(sources):
        if not isinstance(item, dict) or "path" not in item or "sha256" not in item:
            raise ValueError(
                f"Registered-source manifest entry #{i} is malformed "
                f"(need 'path' and 'sha256'): {item!r} in {resolved}"
            )
        rel = str(item["path"])
        pinned = str(item["sha256"]).lower()
        abspath = (root_path / rel).resolve()
        if not abspath.exists():
            valid, reason = False, "MISSING"
        else:
            current = full_sha256(abspath).lower()
            if current == pinned:
                valid, reason = True, "OK"
            else:
                valid, reason = False, "TAMPERED"
        entries.append(
            SourceEntry(
                path=rel,
                sha256=pinned,
                abspath=abspath,
                valid=valid,
                reason=reason,
            )
        )

    signing_enforced, signature_valid, state = _check_manifest_signature(raw, pubkey_path)
    manifest = SourcesManifest(
        schema=schema,
        root=root_path,
        path=resolved,
        entries=entries,
        signature=signature,
        signing_enforced=signing_enforced,
        signature_valid=signature_valid,
        signature_state=state,
        every_start=every_start,
    )
    if manifest.trusted:  # a signature problem was warned about above
        _warn_problem(manifest)
    return manifest


def _warn_problem(manifest: SourcesManifest) -> None:
    if manifest.problem:
        _log.warning(
            "clew: %s — every claim is unsourced until this is corrected.",
            manifest.problem,
        )


# EOF
