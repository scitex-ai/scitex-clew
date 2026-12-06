#!/usr/bin/env python3
# stx-allow-file: STX-S001  (reason: CI bootstrap that configures the job's throwaway database before any store or session exists; it produces no data)
"""Make the job's throwaway PostgreSQL service non-durable, then prove it.

The CI database lives and dies inside one job, so crash safety buys nothing,
while every commit, CREATE TABLE and CREATE INDEX still waits on fsync to the
runner host's disk. Measured 2026-12-06 on a shared runner host (load average
~46): release run 47587372293's py3.11 leg sat in IO/DataFileImmediateSync on
CREATE INDEX test after test and took 3x+ the 11 min of its py3.12 sibling.
scitex-hub hit the same wall (its .github/ci/postgres_nondurable.py).

GitHub service containers take no command line, so ``-c fsync=off`` cannot be
passed at start. All three settings are reloadable, so ALTER SYSTEM plus
pg_reload_conf() applies them to every session opened afterwards. The data
directory is also on tmpfs (the service's ``options``).

Reads SCITEX_CLEW_TEST_DSN, the DSN the tests use. Exits 1 if any setting does
not read back "off": a durable database is exactly the slow configuration this
exists to remove, so it must not pass silently.
"""

from __future__ import annotations

import os
import sys
import time

import psycopg

NON_DURABLE = ("fsync", "full_page_writes", "synchronous_commit")


def main() -> int:
    dsn = os.environ["SCITEX_CLEW_TEST_DSN"]
    # ALTER SYSTEM cannot run inside a transaction block.
    with psycopg.connect(dsn, autocommit=True, connect_timeout=10) as conn:
        for setting in NON_DURABLE:
            conn.execute(f"ALTER SYSTEM SET {setting} = off")
        conn.execute("SELECT pg_reload_conf()")
    # A NEW session, so the read-back reflects the reloaded server defaults.
    # pg_reload_conf() only signals the postmaster; give it a moment.
    for _ in range(20):
        with psycopg.connect(dsn, connect_timeout=10) as conn:
            observed = {
                setting: conn.execute(f"SHOW {setting}").fetchone()[0]
                for setting in (*NON_DURABLE, "data_directory")
            }
        if all(observed[s] == "off" for s in NON_DURABLE):
            break
        time.sleep(0.5)
    for setting, value in observed.items():
        print(f"postgres SHOW {setting} = {value}")
    durable = [s for s in NON_DURABLE if observed[s] != "off"]
    if durable:
        print(f"::error::CI postgres is still durable: {', '.join(durable)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
