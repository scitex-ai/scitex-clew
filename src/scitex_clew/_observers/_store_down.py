#!/usr/bin/env python3
"""One line, once per session, when the store cannot be reached.

Without a store nothing of a run is recorded. Every hook of the session then
fails for the same reason, and saying so at each of them buries the script's
own output. The reason is said once, in one line. Every failure is still kept
in :data:`._session.HOOK_FAILURES`, and files saved meanwhile in the ledger
(:mod:`._gaps`), so that claims resting on them are reported as unverified.
"""

from __future__ import annotations


from .._core import getLogger

logger = getLogger(__name__)

#: Reasons already said in this session.
_said: set[str] = set()


def is_store_down(exc: BaseException) -> bool:
    """Whether *exc* means that no store could be reached at all."""
    from scitex_dev.store import StoreTargetError

    return isinstance(exc, StoreTargetError)


def say_store_down(exc: BaseException, what: object) -> None:
    """Say once that nothing is recorded, first noticed at *what*, and why."""
    from .._capture import CAPTURE_ENV_VAR

    reason = (str(exc).strip().splitlines() or [type(exc).__name__])[0]
    if reason in _said:
        return
    _said.add(reason)
    logger.warning(
        "clew: provenance was NOT recorded, from %s on: %s. The script goes on, but "
        "its results cannot be verified. Set SCITEX_STORE_DSN to a PostgreSQL store "
        "that runs, or %s=0 to work without a record.",
        what,
        reason.rstrip("."),
        CAPTURE_ENV_VAR,
    )


def forget_store_down() -> None:
    """A new session says it again."""
    _said.clear()


# EOF
