#!/usr/bin/env python3
"""Chain-walk source gate — the reusable, pure groundedness check.

``is_grounded`` walks a claim's provenance chain to its root(s) and returns
``True`` iff AT LEAST ONE file in the chain (including the claim's own source)
matches a VALID registered-source manifest entry by ``(path, sha256)``.

This is the laundering guard: a mixed chain with >=1 registered root is
grounded; a chain whose every root is unregistered is not (→ ``unsourced``).

With ``every_start`` in the manifest one registered root is not enough: see
:mod:`._every_start`.

The function is PURE with respect to side effects (it reads the DB and the
already-loaded manifest; it never writes, prints, or touches the CLI), so the
compute-time follow-on (a session-exit observer) can call the identical logic.
"""

from __future__ import annotations

import shlex
from pathlib import Path
from typing import List, Tuple

from .._chain._routes import resolve_file_dag, resolve_producer
from . import _every_start
from ._manifest import SourcesManifest

#: Files an UNSOURCED message names before it only counts the rest.
_SHOWN_STARTS = 3


def _hash_consistent(recorded: str, pinned: str) -> bool:
    """Hash equality via :func:`scitex_clew._hash.hashes_match`.

    DB / claim records recorded before clew-fix-truncated-hash-comparison
    store a truncated (32-char) sha256; records recorded after that fix
    store the full 64-char digest, matching what the manifest pins. A
    truncated digest is a strict prefix of the full one; ``hashes_match`` tolerates exactly that legacy 32-char width
    (no other prefix). Empty hashes never match.
    """
    from .._hash import hashes_match

    return hashes_match(recorded, pinned)


def _resolve_abspath(file_path: str) -> str:
    """Resolve ``file_path`` to an absolute string (best-effort)."""
    try:
        return str(Path(file_path).resolve())
    except OSError:
        return file_path


def collect_chain_files(claim, db) -> list[tuple[str, str]]:
    """Collect ``(abspath, hash)`` candidates from a claim and its chain.

    Candidates are:

    1. The claim's own ``source_file`` + ``source_hash`` (so a claim pointing
       directly at a registered raw file is grounded by its own node — the
       biomarker case where the chain length is 0).
    2. Every file (any role) recorded for every session in the provenance DAG
       reachable from the claim's ``source_session`` (or the newest producer of
       ``source_file`` when only that is known).

    Reuses the EXISTING file-mediated walk
    (:func:`scitex_clew._chain._routes.resolve_file_dag`) — no custom traversal.
    """
    candidates: list[tuple[str, str]] = []

    if claim.source_file:
        candidates.append(
            (_resolve_abspath(claim.source_file), claim.source_hash or "")
        )

    session_id = claim.source_session
    if not session_id and claim.source_file:
        # Producer of the bytes the claim was registered against.
        session_id = resolve_producer(
            db, _resolve_abspath(claim.source_file), claim.source_hash
        )

    if session_id:
        _adjacency, all_ids = resolve_file_dag([session_id], db=db)
        for sid in all_ids:
            for fpath, fhash in db.get_file_hashes(sid).items():
                candidates.append((_resolve_abspath(fpath), fhash))

    return candidates


def is_grounded(claim, manifest: SourcesManifest, db) -> bool:
    """Return ``True`` iff the claim's chain reaches a VALID registered source.

    Parameters
    ----------
    claim : Claim
        The claim (needs ``source_file``, ``source_hash``, ``source_session``).
    manifest : SourcesManifest
        A loaded, tamper-checked manifest. When nothing is registered in it
        the function returns ``True`` (nothing to demote against — the caller
        normally gates on ``manifest.active`` before calling); when sources
        are registered but none can be used, ``False``.
    db : VerificationDB
        Provides the file-hash + producer lookups the chain walk needs.

    Returns
    -------
    bool
        ``True`` (grounded) iff at least one chain candidate matches a valid
        anchor by absolute path AND hash-consistency; ``False`` (unsourced)
        when every root is unregistered. With ``manifest.every_start``: iff
        every start is a valid anchor (:mod:`._every_start`).
    """
    # An UNTRUSTED manifest (unsigned or tampered under an enforcing
    # signing.pub) grounds NOTHING — its anchors can't be trusted, so every
    # claim is unsourced. Checked BEFORE the empty-anchor shortcut so signing
    # enforcement can't be bypassed by an empty/wiped anchor set.
    if not manifest.trusted:
        return False

    anchor_paths = manifest.anchor_paths()
    if not anchor_paths:
        return not manifest.entries and not manifest.every_start

    if not claim.source_file and getattr(claim, "supports", None):
        return _grounded_through_supports(claim, manifest, db, {claim.claim_id})

    if manifest.every_start:
        return _every_start.every_start_registered(claim, manifest, db)

    for abspath, fhash in collect_chain_files(claim, db):
        if abspath in anchor_paths:
            pinned = manifest.pinned_for(abspath)
            if pinned is not None and _hash_consistent(fhash, pinned):
                return True
    return False


def _chain_starts(claim, db) -> tuple[list[str], str | None]:
    """The files a claim's chain starts from, and the run that made its file.

    A start is a file some run of the chain read and none of them wrote; a
    chain without one starts at the claim's own file.
    """
    if not claim.source_file:
        return [], None
    source = _resolve_abspath(claim.source_file)
    session_id = claim.source_session or resolve_producer(db, source, claim.source_hash)
    if not session_id:
        return [source], None
    _adjacency, session_ids = resolve_file_dag([session_id], db=db)
    read, written = set(), set()
    for sid in session_ids:
        read.update(_resolve_abspath(p) for p in db.get_file_hashes(sid, role="input"))
        written.update(
            _resolve_abspath(p) for p in db.get_file_hashes(sid, role="output")
        )
    return sorted(read - written) or [source], session_id


def unsourced_message(claim, manifest: SourcesManifest, db) -> str:
    """What the author of an ungrounded claim can do about it."""
    if manifest.problem:
        return f"Unsourced: {manifest.problem}"
    if manifest.every_start and (claim.source_file or not claim.supports):
        return _every_start.refusal(claim, manifest, db)
    starts, session_id = _chain_starts(claim, db)
    if not starts:
        if manifest.every_start:
            return (
                "Unsourced: it must rest on claims whose data are all listed. A file: "
                "support can be code, settings or a listed source, nothing else: "
                + ", ".join(shlex.quote(entry) for entry in claim.supports[:_SHOWN_STARTS])
            )
        return "Unsourced: a claim it rests on reaches no registered source"
    shown = " ".join(shlex.quote(p) for p in starts[:_SHOWN_STARTS])
    more = len(starts) - _SHOWN_STARTS
    if manifest.signing_enforced:
        # Adding to a signed list removes its signature, and then NO claim is
        # sourced any more: that step belongs to the author, not to whoever
        # (often an agent) reads this line.
        return (
            f"Unsourced: its chain starts from {shown}"
            + (f" (and {more} more)" if more > 0 else "")
            + ", not from the signed list of this project's original data. "
            "Compute the value in a recorded run from a file of the list (shown by: "
            "clew list-sources). Only the author changes the list, and signs it again"
        )
    return (
        "Unsourced: its chain starts from no registered source. If these data "
        f"are the right ones, register them: clew register-source {shown}"
        + (f" (and {more} more)" if more > 0 else "")
        + ". If a step was done by hand or on another machine, register the file "
        "it delivered and record the reason: clew declare-exception "
        f"{session_id or 'SESSION_ID'} --reason '...'"
    )


def _grounded_through_supports(claim, manifest: SourcesManifest, db, seen) -> bool:
    """Groundedness of a claim with no source of its own (a sentence).

    Such a claim rests on its supports, so it is grounded iff every claim it
    rests on is grounded, recursively. A ``cite:`` entry (checked against the
    cited work) and a ``file:`` entry (a pinned code or config file) have no
    data lineage to ground; the support pass checks them. An unknown entry or
    a cycle is not grounded (the support pass reports SUPPORT_MISSING /
    CLAIM_CYCLE for it).
    """
    from .._claim._model import _resolve_claim
    from .._claim._supports import CITE_PREFIX, FILE_PREFIX

    if manifest.every_start and all(e.startswith(FILE_PREFIX) for e in claim.supports):
        return False
    for entry in claim.supports:
        if entry.startswith(FILE_PREFIX) and manifest.every_start:
            name = entry.removeprefix(FILE_PREFIX)
            if not _every_start.support_file_allowed(name, manifest):
                return False
        if entry.startswith((CITE_PREFIX, FILE_PREFIX)):
            continue
        if entry in seen:
            return False
        upstream = _resolve_claim(entry, db)
        if upstream is None:
            return False
        if upstream.source_file or not upstream.supports:
            if not is_grounded(upstream, manifest, db):
                return False
        elif not _grounded_through_supports(
            upstream, manifest, db, seen | {upstream.claim_id}
        ):
            return False
    return True


# EOF
