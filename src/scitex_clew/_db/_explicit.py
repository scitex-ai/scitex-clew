#!/usr/bin/env python3
"""An explicit store for a block of clew calls — :func:`project_store`.

WHY THIS EXISTS
---------------
clew resolves WHICH store from the process environment
(``scitex_dev.store.host_store()``: ``$SCITEX_STORE_DSN``, else the per-user
local PostgreSQL) and WHICH project from the working tree
(:func:`._scope.resolve_project_scope`). That is right for a researcher's
shell, and wrong for a server that compiles many users' projects in one
process: a host such as the SciTeX Hub hands each project its OWN private
store (a tenant DSN plus the project's scope), and the environment of the
server process is nobody's.

Setting ``os.environ`` per request would be process-wide — two concurrent
requests on two projects would race for one variable and read each other's
records. So the host's answer is carried in a :class:`~contextvars.ContextVar`
instead, set for the duration of a ``with`` block:

    with scitex_clew.project_store(dsn, project_scope=scope):
        scitex_clew.list_claims(...)

Inside the block NO environment variable and no project file decides the
store or the scope: every clew store opened there (claims, runs, file hashes,
citations, stamps, ...) targets ``dsn``, and every record carries
``project_scope``. Outside it, nothing changes.

Context variables are per-thread (a new thread starts from an EMPTY context,
it does not inherit the parent's), so a host that runs the work on a worker
thread enters the block INSIDE that thread, from values it passes in.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

__all__ = ["explicit_db", "explicit_scope", "project_store", "store_target"]

_DSN_SCHEMES = ("postgres://", "postgresql://")


@dataclass
class _Explicit:
    """The store a :func:`project_store` block runs against."""

    dsn: str = field(repr=False)
    project_scope: str
    #: The block's own ``VerificationDB`` (``get_db()``), opened on first use
    #: and closed when the block exits — never the process-wide cached one,
    #: which answers for whatever store the environment names.
    db: Any = None


_EXPLICIT: ContextVar[_Explicit | None] = ContextVar(
    "clew_explicit_store", default=None
)


def explicit_scope() -> str | None:
    """The project scope pinned by the active :func:`project_store`, if any."""
    active = _EXPLICIT.get()
    return active.project_scope if active is not None else None


def store_target(name: str):
    """The :class:`scitex_dev.store.StoreTarget` clew's ``name`` store uses here.

    Inside a :func:`project_store` block, that block's DSN; otherwise
    ``scitex_dev.store.host_store()`` exactly as before. Inert: opens nothing,
    so ``store_target("claims").describe()`` names the store (without its
    credentials) for a log line.

    Parameters
    ----------
    name : str
        The clew store, e.g. ``"claims"``, ``"runs"``, ``"citations"``.

    Returns
    -------
    scitex_dev.store.StoreTarget
    """
    from scitex_dev.store import StoreTarget, host_store

    active = _EXPLICIT.get()
    if active is None:
        return host_store(pkg="scitex_clew", name=name)
    return StoreTarget.postgres(active.dsn, pkg="scitex_clew", name=name)


def explicit_db():
    """The active block's ``VerificationDB``, or None outside a block."""
    active = _EXPLICIT.get()
    if active is None:
        return None
    if active.db is None:
        from ._core import VerificationDB

        active.db = VerificationDB()
    return active.db


@contextmanager
def project_store(dsn: str, *, project_scope: str) -> Iterator[None]:
    """Run the clew calls in this block against an explicit store and project.

    For a host that owns per-project stores (a server compiling many users'
    manuscripts in one process): within the block every clew store targets
    ``dsn`` and every record is scoped to ``project_scope``, whatever
    ``$SCITEX_STORE_DSN``, ``$SCITEX_CLEW_PROJECT`` or the working tree say.
    Without such a host, do not use this: the environment-resolved default is
    the right store for a researcher's own runs.

    Context-local, never process-wide: concurrent blocks in different threads
    (or asyncio tasks) each see only their own store. A thread does not
    inherit the block of the thread that started it — enter the block inside
    the worker thread. Nested blocks: the innermost wins until it exits.

    Parameters
    ----------
    dsn : str
        PostgreSQL DSN of the store (``postgresql://...``). Never logged.
    project_scope : str
        The clew project scope the records belong to (for the SciTeX Hub,
        ``scitex_sdk.host.store_access(...).project_scope``).

    Raises
    ------
    ValueError
        ``dsn`` is not a PostgreSQL DSN, or ``project_scope`` is empty.

    Examples
    --------
    >>> import scitex_clew as clew
    >>> with clew.project_store(access.dsn, project_scope=access.project_scope):
    ...     claims = clew.list_claims()
    """
    if not isinstance(dsn, str) or not dsn.startswith(_DSN_SCHEMES):
        raise ValueError(
            "project_store(dsn=...) must be a PostgreSQL DSN starting with "
            "'postgres://' or 'postgresql://'."
        )
    if not isinstance(project_scope, str) or not project_scope.strip():
        raise ValueError("project_store(project_scope=...) must be a non-empty str.")

    from .._claim._store import open_shared_claims_store

    active = _Explicit(dsn=dsn, project_scope=project_scope.strip())
    token = _EXPLICIT.set(active)
    try:
        # One claims store for the whole block, opened against THIS target —
        # an enclosing environment-resolved shared store must not leak in.
        with open_shared_claims_store():
            yield
    finally:
        _EXPLICIT.reset(token)
        if active.db is not None:
            active.db.close()


# EOF
