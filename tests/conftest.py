"""Pytest fixtures and rootdir marker for this package.

An empty conftest.py at tests/ is the canonical SciTeX
convention (audit-project PS208) — it pins the pytest
rootdir and gives downstream fixtures a home.

subprocess coverage is configured in pyproject.toml via coverage.py's subprocess patch; test collection must not install .pth files or overwrite caller-owned coverage environment variables.

Store isolation (clew's Postgres migration):
`isolated_store` below is autouse — every test gets its OWN throwaway
PostgreSQL schema, handed to clew through `SCITEX_STORE_DSN`, so the live
fleet store is never touched and no two tests can see each other's rows.
There are no mocks and no fakes: the tests run against a real database.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from urllib.parse import quote

import pytest

# ---------------------------------------------------------------------------
# The explicitly selected disposable cluster these tests write to. Never
# infer a cluster from the developer's environment or a managed fleet default.
# ---------------------------------------------------------------------------
WRITABLE_DSN = os.environ.get("SCITEX_CLEW_TEST_DSN")


def _connect():
    """Open an autocommit connection to the writable cluster.

    A missing driver SKIPS — that is a property of the interpreter, not of
    the code under test. Everything else FAILS: an unreachable or read-only
    cluster means these tests did not run, and saying so out loud is the
    whole point.
    """
    psycopg = pytest.importorskip(
        "psycopg", reason="psycopg is not installed in this interpreter"
    )
    if not WRITABLE_DSN:
        pytest.fail(
            "Set SCITEX_CLEW_TEST_DSN explicitly to a disposable PostgreSQL cluster",
            pytrace=False,
        )
    try:
        target = psycopg.conninfo.conninfo_to_dict(WRITABLE_DSN)
        ports = target.get("port", "").split(",")
        if not all(port.isdecimal() and 0 < int(port) < 65536 for port in ports):
            raise ValueError("an explicit port is required")
        if any(int(port) in {55432, 55433, 61503} for port in ports):
            raise ValueError("managed and SAC database endpoints are forbidden")
        hosts = target.get("host", "").split(",")
        if not all(
            host in {"127.0.0.1", "localhost", "::1"} or host.startswith("/")
            for host in hosts
        ):
            raise ValueError("an explicit loopback or Unix-socket host is required")
        if target.get("hostaddr") and not all(
            address in {"127.0.0.1", "::1"} for address in target["hostaddr"].split(",")
        ):
            raise ValueError("non-loopback hostaddr is forbidden")
    except (ValueError, psycopg.ProgrammingError):
        pytest.fail(
            "SCITEX_CLEW_TEST_DSN must name an explicit disposable local endpoint; managed/SAC endpoints are forbidden",
            pytrace=False,
        )
    try:
        return psycopg.connect(WRITABLE_DSN, connect_timeout=10, autocommit=True)
    except Exception as exc:  # noqa: BLE001 - re-raised as an explicit failure
        pytest.fail(
            f"clew's tests need a WRITABLE PostgreSQL cluster and could not "
            f"connect to the explicit test endpoint: {type(exc).__name__}\n"
            "This is a FAILURE, not a skip — a skipped store suite is "
            "indistinguishable from a passing one. Override the target with "
            "SCITEX_CLEW_TEST_DSN.",
            pytrace=False,
        )


@pytest.fixture(scope="session")
def _writable_cluster():
    """Assert once per session that the target cluster accepts writes."""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT pg_is_in_recovery()")
        (in_recovery,) = cur.fetchone()
    if in_recovery:
        pytest.fail(
            "The explicit test endpoint is a READ-ONLY STANDBY (pg_is_in_recovery() is "
            "true). CREATE SCHEMA raises there, so every store test would "
            "error or skip. Point SCITEX_CLEW_TEST_DSN at the primary.",
            pytrace=False,
        )
    return WRITABLE_DSN


@pytest.fixture(autouse=True)
def isolated_store(_writable_cluster):
    """Give this test its own PostgreSQL schema, and drop it afterwards.

    clew resolves its stores through `scitex_dev.store.host_store()`, whose
    single switch is `SCITEX_STORE_DSN`. Setting that to a DSN carrying
    `options=-csearch_path=<schema>` puts every table clew creates inside a
    throwaway schema; `DROP SCHEMA ... CASCADE` then removes the lot.

    `reset_db()` runs on both edges because `get_db()` caches the global
    `VerificationDB` for the life of the process, and a cached instance
    would keep answering from the PREVIOUS test's schema.
    """
    from scitex_clew._db import reset_db

    schema = f"clewtest_{uuid.uuid4().hex[:16]}"
    previous = os.environ.get("SCITEX_STORE_DSN")

    with _connect() as conn, conn.cursor() as cur:
        cur.execute(f'CREATE SCHEMA "{schema}"')

    # Socket DSNs already contain a query. Preserve the selected endpoint
    # while adding this test's isolated schema.
    joiner = "&" if "?" in WRITABLE_DSN else "?"
    os.environ["SCITEX_STORE_DSN"] = (
        f"{WRITABLE_DSN}{joiner}options={quote(f'-csearch_path={schema}', safe='')}"
    )
    reset_db()
    try:
        yield schema
    finally:
        reset_db()
        if previous is None:
            os.environ.pop("SCITEX_STORE_DSN", None)
        else:
            os.environ["SCITEX_STORE_DSN"] = previous
        with _connect() as conn, conn.cursor() as cur:
            cur.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


@pytest.fixture(autouse=True)
def isolated_journal(tmp_path):
    """Give this test its own recording-journal directory.

    Every tracker writes a journal (scitex_clew._journal) and every tracker
    start replays dead processes' journals; a shared directory would let one
    test's leftovers be replayed (or skipped) by another.
    """
    from scitex_clew._journal import JOURNAL_DIR_ENV

    previous = os.environ.get(JOURNAL_DIR_ENV)
    os.environ[JOURNAL_DIR_ENV] = str(tmp_path / "clew-journal")
    try:
        yield Path(os.environ[JOURNAL_DIR_ENV])
    finally:
        if previous is None:
            os.environ.pop(JOURNAL_DIR_ENV, None)
        else:
            os.environ[JOURNAL_DIR_ENV] = previous


@pytest.fixture(autouse=True)
def isolated_gap_ledger(tmp_path):
    """Give this test its own provenance-gap ledger (never the user root)."""
    from scitex_clew._observers._gaps import GAPS_DIR_ENV

    previous = os.environ.get(GAPS_DIR_ENV)
    os.environ[GAPS_DIR_ENV] = str(tmp_path / "clew-gaps")
    try:
        yield Path(os.environ[GAPS_DIR_ENV])
    finally:
        if previous is None:
            os.environ.pop(GAPS_DIR_ENV, None)
        else:
            os.environ[GAPS_DIR_ENV] = previous


@pytest.fixture(autouse=True)
def isolated_doi_cache(tmp_path):
    """Give this test its own online-DOI answer cache (never ~/.scitex)."""
    from scitex_clew._citation._online import CACHE_ENV

    previous = os.environ.get(CACHE_ENV)
    os.environ[CACHE_ENV] = str(tmp_path / "clew-doi-cache")
    try:
        yield Path(os.environ[CACHE_ENV])
    finally:
        if previous is None:
            os.environ.pop(CACHE_ENV, None)
        else:
            os.environ[CACHE_ENV] = previous

