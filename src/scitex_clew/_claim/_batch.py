#!/usr/bin/env python3
"""Bulk claim registration — defer the claims.json export to one rebuild.

Every :func:`~scitex_clew.add_claim` refreshes ``claims.json``. Registering a
manuscript's claims one call at a time therefore rewrites the export once per
claim. :func:`claims_batch` collects those refreshes and runs ONE full
rebuild per project when the outermost block exits; :func:`add_claims`
registers a list of claims inside such a block and logs its progress.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Hashable, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeVar

from .._core._logging import getLogger

logger = getLogger(__name__)
T = TypeVar("T")

__all__ = ["Progress", "add_claims", "claims_batch", "defer_export", "once_per_batch"]


@dataclass
class _Batch:
    """What the outermost block keeps until it exits."""

    #: Projects whose claims.json is due.
    roots: dict[str, None] = field(default_factory=dict)
    #: Answers about source files that many claims share (``once_per_batch``).
    answers: dict[Hashable, object] = field(default_factory=dict)
    #: Open claims stores by process, database and project (``batch_store``).
    stores: dict[tuple[int, Hashable], object] = field(default_factory=dict)

    def close_stores(self) -> list[Exception]:
        """Close every store this process opened; the errors, if any.

        A forked process inherits the batch, but the connections in it are
        its parent's: closing them here would end them there.
        """
        errors = []
        for key in [key for key in self.stores if key[0] == os.getpid()]:
            try:
                self.stores.pop(key).close()
            except Exception as exc:  # noqa: BLE001 - the others must close too
                logger.warning("clew.claims_batch: a store did not close: %r", exc)
                errors.append(exc)
        return errors


_ACTIVE: ContextVar[_Batch | None] = ContextVar("clew_claims_batch", default=None)


def defer_export() -> bool:
    """Inside a batch: note this project's export as due and return True.

    Called by ``add_claim`` instead of refreshing ``claims.json`` itself.
    Outside a batch it returns False and the caller refreshes as usual.
    """
    batch = _ACTIVE.get()
    if batch is None:
        return False
    from ._portable import export_root

    batch.roots[str(export_root())] = None
    return True


def once_per_batch(key: Hashable, compute: Callable[[], T]) -> T:
    """``compute()``, but inside a batch only once per ``key``.

    For answers that depend on a file, not on the claim: a manuscript's
    hundreds of values come from a few dozen files, and following a file's
    lineage or asking git about it takes longer than storing the claim. The
    key must hold everything the answer depends on, the content hash included.
    An error is not kept. Outside a batch nothing is kept.
    """
    batch = _ACTIVE.get()
    if batch is None:
        return compute()
    if key not in batch.answers:
        batch.answers[key] = compute()
    return batch.answers[key]  # type: ignore[return-value]


def in_batch() -> bool:
    """True inside a :func:`claims_batch` block."""
    return _ACTIVE.get() is not None


def batch_store(key: Hashable, open_store: Callable[[], T]) -> T:
    """The batch's open store for ``key``. Only inside a batch (:func:`in_batch`).

    Opening a store is a connection plus its schema checks, for every claim
    of a manuscript again. The key must name the database AND the project: a
    batch may register into several projects, and a store writes into the one
    it was opened for. The batch closes its stores when it ends. A forked
    process gets a store of its own.
    """
    batch = _ACTIVE.get()
    if batch is None:
        raise RuntimeError("batch_store() needs an open claims_batch()")
    own = (os.getpid(), key)
    if own not in batch.stores:
        batch.stores[own] = open_store()
    return batch.stores[own]  # type: ignore[return-value]


def drop_batch_store(key: Hashable) -> None:
    """Forget the store for ``key``, so that the next claim opens a new one.

    After an error: the caller may catch it and go on with the next claim,
    which must not depend on what the error did to the connection.
    """
    batch = _ACTIVE.get()
    store = batch.stores.pop((os.getpid(), key), None) if batch else None
    if store is not None:
        try:
            store.close()
        except Exception as exc:  # noqa: BLE001 - the first error is the one to report
            logger.warning("clew.claims_batch: a store did not close: %r", exc)


class Progress:
    """INFO-level progress lines for a long loop: count, rate and ETA.

    Logs once every ``every`` items, and once at the end when anything was
    logged, so a short loop stays silent and a long one never looks hung.
    """

    def __init__(self, label: str, total: int | None = None, every: int = 100):
        self.label = label
        self.total = total
        self.every = max(1, int(every))
        self.done = 0
        self.started = time.perf_counter()
        self._logged = False

    def step(self, n: int = 1) -> None:
        before = self.done
        self.done += n
        if self.done // self.every > before // self.every:
            self._log()

    def finish(self) -> None:
        if self._logged:
            self._log(final=True)

    def _log(self, final: bool = False) -> None:
        self._logged = True
        elapsed = time.perf_counter() - self.started
        rate = self.done / elapsed if elapsed > 0 else 0.0
        if final:
            logger.info(
                "clew: %s: %d done in %.1f s (%.1f/s)",
                self.label,
                self.done,
                elapsed,
                rate,
            )
            return
        if self.total:
            remaining = max(self.total - self.done, 0)
            eta = remaining / rate if rate > 0 else float("nan")
            logger.info(
                "clew: %s: %d/%d (%.1f/s, ETA %.0f s)",
                self.label,
                self.done,
                self.total,
                rate,
                eta,
            )
        else:
            logger.info("clew: %s: %d (%.1f/s)", self.label, self.done, rate)


@contextmanager
def claims_batch(*, export: bool = True) -> Iterator[None]:
    """Register many claims with ONE claims.json rebuild at the end.

    Inside the block, :func:`~scitex_clew.add_claim` stores each claim as
    usual but does not refresh ``claims.json``. When the outermost block
    exits, every project that received claims gets one full rebuild
    (:func:`~scitex_clew.export_claims_json`), also when the block raised,
    so the claims already stored are exported. Blocks nest; only the
    outermost one exports.

    Parameters
    ----------
    export : bool
        False skips the closing rebuild (the caller exports itself).

    Examples
    --------
    >>> import scitex_clew as clew
    >>> with clew.claims_batch():
    ...     for row in rows:
    ...         clew.add_claim(**row)
    """
    if _ACTIVE.get() is not None:
        yield
        return
    batch = _Batch()
    token = _ACTIVE.set(batch)
    try:
        yield
    except BaseException:
        _ACTIVE.reset(token)
        batch.close_stores()
        if export:
            # The block's own error is the one to report; an export failure
            # on the way out is a warning, never a replacement for it.
            try:
                _export_roots(batch.roots)
            except Exception as exc:  # noqa: BLE001
                import warnings

                warnings.warn(
                    f"clew.claims_batch: claims.json export failed: {exc!r}",
                    RuntimeWarning,
                    stacklevel=3,
                )
        raise
    _ACTIVE.reset(token)
    errors = batch.close_stores()
    if export:
        _export_roots(batch.roots)
    if errors:
        raise errors[0]


def _export_roots(roots: Iterable[str]) -> None:
    from ._export_refresh import auto_export_mode

    if auto_export_mode() == "off":
        return
    from .._db._paths import project_root
    from ._export import export_claims_json

    for root in roots:
        with project_root(root):
            export_claims_json()


def add_claims(
    claims: Iterable[dict],
    *,
    project_root: str | Path | None = None,
    progress_every: int = 100,
) -> list:
    """Register many claims; claims.json is rebuilt once at the end.

    Parameters
    ----------
    claims : iterable of dict
        Keyword arguments of :func:`~scitex_clew.add_claim`, one dict per
        claim. A ``project_root`` given here applies to every claim that
        does not name its own.
    project_root : str or Path, optional
        The project to register into (see ``add_claim``).
    progress_every : int
        Log an INFO progress line (count, rate, ETA) every this many claims.

    Returns
    -------
    list of Claim
        The registered claims, in input order.
    """
    from ._register import add_claim

    items = list(claims)
    progress = Progress("registering claims", total=len(items), every=progress_every)
    registered = []
    with claims_batch():
        for kwargs in items:
            kwargs = dict(kwargs)
            if project_root is not None:
                kwargs.setdefault("project_root", project_root)
            registered.append(add_claim(**kwargs))
            progress.step()
        progress.finish()
    return registered


# EOF
