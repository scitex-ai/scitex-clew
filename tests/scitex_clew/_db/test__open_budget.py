"""clew opens its stores inside stx.io.save, so the open has a short budget.

Incident (scitex-python CI, 2026-12-02): ``scitex.io.save`` -> clew's
post-save hook -> ``get_db()`` -> ``Store()`` for ``file_hashes`` sat inside
one setup DDL statement for the whole 60 s pytest timeout, with the 15 s
``lock_timeout`` already in force -- the stall was not a lock wait.

These tests reproduce a server-side stall that is NOT a lock wait (an event
trigger sleeping inside DDL in this test's schema; real PostgreSQL, no mocks)
and pin that the save hook returns within the clew open budget, and that
several PROCESSES opening clew's stores on one fresh database at once all
finish within a bound. Every call runs under a hard join timeout so a
regression fails instead of hanging the suite.
"""

from __future__ import annotations

import multiprocessing
import os
import threading
import time
import uuid

import pytest
from scitex_clew._db._open_budget import STORE_OPEN_TIMEOUT_ENV, store_open_timeout_s

from tests.conftest import _connect

HARD_TIMEOUT_S = 30.0
BUDGET_S = 2.0
PROCESSES = 6
CONCURRENT_BOUND_S = 25.0


@pytest.fixture(autouse=True)
def _clean_observer_state():
    """No tracker, closed circuit, nothing warned -- before and after."""
    import scitex_clew._observers as obs
    from scitex_clew._tracker import set_tracker

    def clear() -> None:
        set_tracker(None)
        obs._store_unavailable_until = 0.0
        obs._warned_io_failures.clear()

    clear()
    yield
    clear()


@pytest.fixture
def stalled_setup_ddl(isolated_store):
    """Every DDL statement in this test's schema stalls 30 s server-side.

    An event trigger is database-wide and needs a superuser: SKIP otherwise.
    It sleeps only when ``current_schema()`` is this test's schema.
    """
    from scitex_clew._db import reset_db

    tag = uuid.uuid4().hex[:12]
    fn, trig = f"public.clew_stall_fn_{tag}", f"clew_stall_trg_{tag}"
    with _connect() as conn:
        is_super = conn.execute(
            "SELECT rolsuper FROM pg_roles WHERE rolname = current_user"
        ).fetchone()[0]
        if not is_super:
            pytest.skip(
                "an event trigger (the server-side stall) needs a superuser role"
            )
        conn.execute(
            f"CREATE FUNCTION {fn}() RETURNS event_trigger LANGUAGE plpgsql AS $$ "
            f"BEGIN IF current_schema() = '{isolated_store}' THEN "
            "PERFORM pg_sleep(30); END IF; END $$"
        )
        conn.execute(
            f"CREATE EVENT TRIGGER {trig} ON ddl_command_start EXECUTE FUNCTION {fn}()"
        )
    saved = os.environ.get(STORE_OPEN_TIMEOUT_ENV)
    os.environ[STORE_OPEN_TIMEOUT_ENV] = str(BUDGET_S)
    reset_db()
    try:
        yield
    finally:
        if saved is None:
            os.environ.pop(STORE_OPEN_TIMEOUT_ENV, None)
        else:
            os.environ[STORE_OPEN_TIMEOUT_ENV] = saved
        with _connect() as conn:
            conn.execute(f"DROP EVENT TRIGGER IF EXISTS {trig}")
            conn.execute(f"DROP FUNCTION IF EXISTS {fn}()")
        reset_db()


def _timed_in_thread(fn) -> dict:
    outcome: dict = {}

    def run() -> None:
        started = time.monotonic()
        try:
            fn()
            outcome["result"] = "returned"
        except BaseException as exc:  # noqa: BLE001 - the hook must not raise
            outcome["result"] = f"raised {type(exc).__name__}"
        outcome["seconds"] = time.monotonic() - started

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(HARD_TIMEOUT_S)
    outcome.setdefault("result", "HUNG")
    return outcome


def test_save_hook_returns_when_store_setup_stalls_without_a_lock(
    stalled_setup_ddl, tmp_path
):
    # Arrange
    from scitex_clew._observers import on_io_save

    path = tmp_path / "out.npy"
    # Act
    outcome = _timed_in_thread(lambda: on_io_save(path, obj=None, kwargs={}))
    # Assert
    assert outcome["result"] == "returned"


def test_save_hook_is_held_no_longer_than_the_open_budget(stalled_setup_ddl, tmp_path):
    # Arrange
    from scitex_clew._observers import on_io_save

    path = tmp_path / "out.npy"
    # Act
    outcome = _timed_in_thread(lambda: on_io_save(path, obj=None, kwargs={}))
    # Assert -- the budget (plus the cancel round-trip), not the 30 s stall
    assert outcome.get("seconds", HARD_TIMEOUT_S) < BUDGET_S + 6.0


@pytest.mark.parametrize("raw", ["0", "-3", "not-a-number"])
def test_a_meaningless_setting_falls_back_to_a_real_deadline(raw):
    # Arrange -- "no deadline" must never be expressible
    saved = os.environ.get(STORE_OPEN_TIMEOUT_ENV)
    os.environ[STORE_OPEN_TIMEOUT_ENV] = raw
    try:
        # Act
        seconds = store_open_timeout_s()
    finally:
        if saved is None:
            os.environ.pop(STORE_OPEN_TIMEOUT_ENV, None)
        else:
            os.environ[STORE_OPEN_TIMEOUT_ENV] = saved
    # Assert
    assert seconds == 10.0


def _get_db_in_process(dsn: str, root: str, start, results) -> None:
    os.environ["SCITEX_STORE_DSN"] = dsn
    from scitex_clew._db import get_db
    from scitex_clew._db._paths import project_root

    start.wait(HARD_TIMEOUT_S)
    began = time.monotonic()
    try:
        with project_root(root):
            get_db().close()
        results.put(("opened", time.monotonic() - began))
    except BaseException as exc:  # noqa: BLE001 - reported to the parent
        results.put((f"{type(exc).__name__}: {exc}"[:200], time.monotonic() - began))


def test_processes_opening_clew_stores_on_a_fresh_database_all_finish_in_bound(
    isolated_store, tmp_path
):
    # Arrange -- one fresh schema, N processes (as xdist workers are), one start gun
    ctx = multiprocessing.get_context("spawn")
    start, results = ctx.Event(), ctx.Queue()
    dsn = os.environ["SCITEX_STORE_DSN"]
    procs = []
    for i in range(PROCESSES):
        root = tmp_path / f"proj{i}"
        root.mkdir()
        procs.append(
            ctx.Process(
                target=_get_db_in_process, args=(dsn, str(root), start, results)
            )
        )
    for proc in procs:
        proc.start()
    # Act
    began = time.monotonic()
    start.set()
    outcomes = []
    for _ in procs:
        try:
            outcomes.append(results.get(timeout=HARD_TIMEOUT_S))
        except Exception:  # noqa: BLE001 - a missing result is a hang
            outcomes.append(("HUNG", HARD_TIMEOUT_S))
    elapsed = time.monotonic() - began
    for proc in procs:
        proc.join(5)
        if proc.is_alive():
            proc.kill()
    # Assert
    assert [r for r, _ in outcomes] == [
        "opened"
    ] * PROCESSES and elapsed < CONCURRENT_BOUND_S
