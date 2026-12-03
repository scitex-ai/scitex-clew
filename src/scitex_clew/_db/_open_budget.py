#!/usr/bin/env python3
"""How long clew lets one store's setup take, because it runs inside a save.

``get_db()`` runs INSIDE ``stx.io.save`` / ``stx.io.load`` (the post-save and
post-load hooks), so the time it spends opening stores is time the user's
save is held. scitex-dev bounds each ``Store()`` (``open_timeout``, default
60 s), which is right for a migration tool and far too long for a save.

The io hooks therefore create the database with ``get_db(open_timeout=``
:func:`store_open_timeout_s` ``)``, and the stores it opens (lazily ones too)
use that deadline. Other callers (CLI, verify, tests) keep scitex-dev's
default: a slow server is not a reason for them to fail. scitex-dev starts that deadline AFTER the connection is made,
so a first-run bootstrap of the per-user local cluster (``initdb`` + start,
legitimately slow once) is not mistaken for a stall; the connect has its own
``connect_timeout``. When the deadline expires the running setup statement is
cancelled on the server and :class:`scitex_dev.store.StoreOpenTimeoutError`
is raised. The io hooks then fail open (no provenance, one WARNING, a
provenance-gap record) and their circuit breaker skips the store for
``SCITEX_CLEW_STORE_RETRY_SECONDS``, so a save is held at most once per
process, for at most two eager stores times this value.

Measured cause (scitex-python CI, 2026-12-02): a save sat 60 s inside one
setup DDL statement of the ``file_hashes`` store although the 15 s
``lock_timeout`` was in force; ``lock_timeout`` bounds lock waits only.
"""

from __future__ import annotations

import os

__all__ = ["STORE_OPEN_TIMEOUT_ENV", "store_open_timeout_s"]

#: Env var: seconds one clew store's setup may take before it is cancelled.
STORE_OPEN_TIMEOUT_ENV = "SCITEX_CLEW_STORE_OPEN_TIMEOUT_S"
_DEFAULT_STORE_OPEN_TIMEOUT_S = 10.0


def store_open_timeout_s() -> float:
    """:data:`STORE_OPEN_TIMEOUT_ENV`, else 10 s; never "no deadline".

    A non-positive or unparsable value falls back to the default rather than
    meaning "wait forever", which is the hang this exists to prevent.
    """
    raw = os.environ.get(STORE_OPEN_TIMEOUT_ENV, "").strip()
    try:
        seconds = float(raw) if raw else _DEFAULT_STORE_OPEN_TIMEOUT_S
    except ValueError:
        return _DEFAULT_STORE_OPEN_TIMEOUT_S
    return seconds if seconds > 0 else _DEFAULT_STORE_OPEN_TIMEOUT_S


# EOF
