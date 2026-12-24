"""Fixtures shared by the tests of the hooks."""

from __future__ import annotations

import os

import pytest


@pytest.fixture
def unreachable_store():
    """THE store resolves to a real Postgres endpoint that refuses connections.

    Port 9 (discard) on loopback: nothing listens, so libpq fails immediately
    with a genuine connection error — no mock, no network beyond loopback.
    """
    from scitex_clew._db import reset_db

    previous = os.environ.get("SCITEX_STORE_DSN")
    os.environ["SCITEX_STORE_DSN"] = (
        "postgresql://nobody@127.0.0.1:9/none?connect_timeout=2"
    )
    reset_db()
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("SCITEX_STORE_DSN", None)
        else:
            os.environ["SCITEX_STORE_DSN"] = previous
        reset_db()
