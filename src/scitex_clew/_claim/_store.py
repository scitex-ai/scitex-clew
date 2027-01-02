#!/usr/bin/env python3
"""The claims :class:`~scitex_dev.store.Store` — schema + open helper.

Split out of ``_model.py`` (which was about to cross the repo's 512-line
limit) so the schema declaration and the Store-construction plumbing have
their own home, separate from the ``Claim`` dataclasses and the
resolve/update helpers that use them.

Why ``host_store()``
--------------------
``host_store()`` resolves THE store this host uses (ADR-0006):
``SCITEX_STORE_DSN`` when set, otherwise the per-host PostgreSQL over its
UNIX socket. It is the single switch — this module constructs no DSN and
no path of its own.

An earlier revision opened a local file-backed target instead, on the
argument that clew's claims ledger is many portable per-PROJECT files that
must work with zero fleet infrastructure and stay readable as a plain
``.db``. That rationale is overruled: a file has no concept of WHO, so the
portability it buys is the portability of a store nobody can be
authenticated against.

The claims store's physical tables (``claims_rows`` / ``claims_oplog`` /
``claims_cursor`` / ``claims_identity``) share the one host database with
clew's other stores. The names do not collide — the dialect always
suffixes the store name.

WHAT THE PER-PROJECT FILE USED TO DO, AND WHAT DOES IT NOW. ``claim_id`` is
author-chosen, and the old per-project file was what kept two manuscripts'
``acute_n_sig_pathways`` apart. One host database would have made them the
SAME row, with ``MergeRule.LAST_WRITER_WINS`` picking a winner silently.

So the identity is ``(project, claim_id)``, not ``claim_id``. The scope is
resolved in one place — :mod:`scitex_clew._db._scope` — and applied by
:class:`~scitex_clew._db._scope.ProjectScopedStore` to reads and writes
alike, so a lookup cannot miss a row it just wrote. Call sites never
mention the project; a scope threaded by hand through every call site is
one that gets forgotten at exactly one of them, silently.
"""

from __future__ import annotations

import functools
import re
import socket
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING

from scitex_dev.store import (
    ANY_REVISION,
    FieldKind,
    FieldPolicy,
    FieldRole,
    MergeRule,
    Schema,
    Store,
    WriterPolicy,
)

from .._core._times import local_stamp
from .._db._explicit import store_target
from .._db._scope import ProjectScopedStore

if TYPE_CHECKING:
    from ._model import Claim

__all__ = [
    "_CLAIMS_SCHEMA",
    "_node_id",
    "_open_store",
    "open_shared_claims_store",
    "shared_claims_store",
]


def _node_id() -> str:
    """The Store node id — the oplog's origin and the HLC's tie-breaker.

    clew has no fleet identity of its own to draw on, so the hostname — the
    Store docstring's own suggested stand-in — is what identifies "who
    wrote this" across the many concurrent local processes that touch the
    host store.
    """
    return socket.gethostname() or "clew"


# ---------------------------------------------------------------------------
# One record per claim, keyed by claim_id.
#
# ``hidden`` is new: the old table did a real ``DELETE FROM claims`` for
# ``remove_claim`` / ``remove_claims_by_prefix`` (see ``_mutate.py``). A
# Store never deletes a row — ``Store.hide()`` sets this flag instead — so a
# HIDE_FLAG field is required where there was none before.
# ---------------------------------------------------------------------------
_CLAIMS_SCHEMA = Schema.build(
    "claims",
    {
        "project": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.IDENTITY,
            required=True,
            merge=MergeRule.IMMUTABLE,
            indexed=False,
        ),
        "claim_id": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.IDENTITY,
            required=True,
            merge=MergeRule.IMMUTABLE,
            indexed=False,
        ),
        "file_path": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=True,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=True,
        ),
        "line_number": FieldPolicy(
            kind=FieldKind.INTEGER,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "claim_type": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=True,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "claim_value": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "source_session": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=True,
        ),
        "source_file": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=True,
        ),
        "source_hash": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        # Native structured claim data (nullable, additive; each JSON text).
        # ``claim_value`` stays the human display string; these carry what a
        # caller (e.g. scitex-writer) used to pack into it:
        #   value       — structured claimed value (scalar or {field: value})
        #   source_keys — {field | ".": locator} into source_file
        #   tolerance   — claim-level {"abs_tol", "rel_tol"}
        #   metadata    — free-form caller data, stored verbatim
        #   source_references — hash-pinned locations inside project artifacts
        # See ``_claim/_locator.py`` for the locator/tolerance rules.
        **{
            name: FieldPolicy(
                kind=FieldKind.TEXT,
                role=FieldRole.DATA,
                required=False,
                merge=MergeRule.LAST_WRITER_WINS,
                indexed=False,
            )
            for name in ("value", "source_keys", "tolerance", "metadata", "source_references")
        },
        "registered_at": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "verified_at": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "status": FieldPolicy(
            kind=FieldKind.TEXT,
            role=FieldRole.DATA,
            required=True,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
        "hidden": FieldPolicy(
            kind=FieldKind.BOOL,
            role=FieldRole.HIDE_FLAG,
            required=False,
            merge=MergeRule.LAST_WRITER_WINS,
            indexed=False,
        ),
    },
)


def _new_store(project: str | None = None) -> ProjectScopedStore:
    # The target of an enclosing ``scitex_clew.project_store()`` block when
    # there is one (see ``_db/_explicit.py``), otherwise the host store; the
    # scope follows the same rule inside ``resolve_project_scope()`` unless
    # ``project`` pins it.
    from .._db._stores import explain_unprovisioned

    target = store_target("claims")
    with explain_unprovisioned("claims", target):
        raw = Store(
            target,
            _CLAIMS_SCHEMA,
            node=_node_id(),
            # clew stores are written by many concurrent processes on one
            # project — there is no single durable "owner" per claim, so
            # MULTI_WRITER (no per-record ownership check) is correct.
            writer_policy=WriterPolicy.MULTI_WRITER,
        )
    store = ProjectScopedStore(raw, project=project)
    if project is None:
        # A project directory that moved since its claims were recorded is
        # re-keyed here before anything reads a claim path (see
        # ``_db/_rebase_store.py``); a no-op file read when it did not move.
        from .._db._rebase_store import adopt_moved_root

        adopt_moved_root(store.project)
    return store


class _Borrowed:
    """The pass's shared claims store, lent to one caller: ``close`` is a no-op
    (the pass closes it), everything else is the store itself."""

    def __init__(self, store: ProjectScopedStore) -> None:
        self._shared = store

    def __getattr__(self, name: str):
        return getattr(self._shared, name)

    def close(self) -> None:
        return None

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None


class _FromBatch(_Borrowed):
    """A batch's store, lent to one caller, who closes it in a ``finally``.

    Closed while an error is on its way out, the store leaves the batch.
    ``sys.exc_info()`` also sees an error that somebody further out is handling:
    a batch run inside an ``except`` block opens its store for every claim again,
    as slow as without a batch, and as right.
    """

    def __init__(self, store: ProjectScopedStore, key: tuple) -> None:
        super().__init__(store)
        self._key_in_batch = key

    def close(self) -> None:
        if sys.exc_info()[0] is not None:
            from ._batch import drop_batch_store

            drop_batch_store(self._key_in_batch)

    def __exit__(self, *exc) -> None:
        self.close()


#: The claims store shared by every ``_open_store()`` inside a
#: :func:`shared_claims_store` block (None outside one).
_SHARED: ContextVar[_Borrowed | None] = ContextVar("clew_shared_claims", default=None)


@contextmanager
def shared_claims_store():
    """Within the block, every ``_open_store()`` returns ONE open store.

    Opening a store is a connection plus its schema checks (~0.1 s). A
    verify pass resolves, checks and re-stamps every claim, and each step
    used to open (and close) its own store — three opens per claim, which
    made ``clew verify`` cost ~0.3 s per claim before any verification.
    Nested blocks reuse the outer store; it is closed when the outermost
    block exits.
    """
    if _SHARED.get() is not None:
        yield
        return
    with open_shared_claims_store():
        yield


@contextmanager
def open_shared_claims_store():
    """Like :func:`shared_claims_store`, but always opens a NEW shared store.

    For ``scitex_clew.project_store()``, whose block changes WHICH store is
    the right one: reusing an enclosing block's store would answer from the
    wrong target. The previous shared store is restored on exit.
    """
    store = _new_store()
    token = _SHARED.set(_Borrowed(store))
    try:
        yield
    finally:
        _SHARED.reset(token)
        store.close()


def with_shared_claims_store(func):
    """Run ``func`` inside :func:`shared_claims_store`."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        with shared_claims_store():
            return func(*args, **kwargs)

    return wrapper


def _open_store() -> Store:
    """Open (creating if absent) the claims :class:`Store` on the host store.

    A fresh ``Store`` per call — mirroring the open / do-work / close
    lifecycle every caller in this package already used. Callers are
    responsible for ``store.close()`` (wrap the call in ``try/finally``,
    exactly as before). Inside a :func:`shared_claims_store` block the
    block's one store is returned instead, and ``close()`` leaves it open.
    Inside a ``claims_batch()`` the same holds for the batch's store of this
    database and project, until an error passes through its user.
    """
    shared = _SHARED.get()
    if shared is not None:
        return shared
    from .._db._scope import resolve_project_scope
    from ._batch import batch_store, in_batch

    if not in_batch():
        return _new_store()
    key = (store_target("claims"), resolve_project_scope())
    return _FromBatch(batch_store(key, _new_store), key)


def _resolve_claim(identifier: str, db) -> Claim | None:
    """Resolve a claim by ID or location string."""
    from ._model import _row_to_claim

    store = _open_store()
    try:
        # Try claim_id first
        row = store.get({"claim_id": identifier})
        if row is not None:
            return _row_to_claim(row)

        # Try location format: file.tex:L42
        match = re.match(r"^(.+):L(\d+)$", identifier)
        if match:
            fpath = str(Path(match.group(1)).resolve())
            line = int(match.group(2))
            for row in store.rows():
                if (
                    row.values["file_path"] == fpath
                    and row.values["line_number"] == line
                ):
                    return _row_to_claim(row)
            return None

        # Try file path only (returns first match, NULL line_number first —
        # mirrors the original ``ORDER BY line_number`` NULL-first order).
        fpath = str(Path(identifier).resolve())
        candidates = [r for r in store.rows() if r.values["file_path"] == fpath]
        if not candidates:
            return None
        candidates.sort(
            key=lambda r: (
                (0, 0)
                if r.values["line_number"] is None
                else (1, r.values["line_number"])
            )
        )
        return _row_to_claim(candidates[0])
    finally:
        store.close()


def _row_version(row) -> tuple:
    return row.origin, row.seq, row.hlc


def _persist_status_updates(
    updates: list[tuple[str, str, str, Claim | None]],
) -> None:
    """Retry the whole status batch if PostgreSQL rejects a concurrent write."""
    from scitex_dev.store._errors import SeqAllocationError

    store = _open_store()
    try:
        for attempt in range(3):
            try:
                with store.batch() as raw:
                    # A concurrent row replacement after our snapshot makes
                    # PostgreSQL reject the upsert. This uses the tenant's
                    # existing write privileges on the rows and append-only log.
                    raw._connection.execute(
                        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
                    )
                    for update in updates:
                        _put_status(store, *update)
                return
            except Exception as exc:
                # A fixed snapshot cannot see an oplog sequence winner either.
                # Retry from fresh rows, keeping the original verified versions.
                sqlstate = getattr(exc, "sqlstate", None)
                retryable = isinstance(exc, SeqAllocationError) or sqlstate in {
                    "40001",  # serialization_failure
                    "40P01",  # deadlock_detected
                }
                if not retryable or attempt == 2:
                    raise
    finally:
        store.close()


def _put_status(store, claim_id, status, checked_at, registration=None) -> None:
    key = {"claim_id": claim_id}
    row = store.get(key)
    if row is None or (
        registration is not None and registration._store_version != _row_version(row)
    ):
        return
    store.put(
        {**key, "status": status, "verified_at": checked_at},
        expected_revision=ANY_REVISION,
    )


def _update_claim_status(
    claim_id: str, status: str, db, *, registration: Claim | None = None
) -> None:
    _persist_status_updates([(claim_id, status, local_stamp(), registration)])


def _write_status_updates(updates: list[tuple[Claim, str, str]]) -> None:
    """Persist the pass in one transaction, after the verification reads."""
    _persist_status_updates(
        [
            (claim.claim_id, status, checked_at, claim)
            for claim, status, checked_at in sorted(
                updates, key=lambda item: item[0].claim_id
            )
        ]
    )


# EOF
