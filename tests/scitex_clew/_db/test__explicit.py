#!/usr/bin/env python3
"""Tests for :func:`scitex_clew.project_store` — an explicit store per block.

A host (the SciTeX Hub) compiles many projects in one process and hands each
its own private store. Inside the block that store and scope are used, never
the process environment. Real PostgreSQL schemas, no mocks: the autouse
``isolated_store`` fixture points ``SCITEX_STORE_DSN`` at one throwaway
schema, and ``other_store`` below creates a SECOND one the environment does
not name.
"""

from __future__ import annotations

import os
import threading
import uuid
from urllib.parse import quote

import pytest

import scitex_clew as clew
from tests.conftest import WRITABLE_DSN, _connect


def _schema_dsn(schema: str) -> str:
    joiner = "&" if "?" in WRITABLE_DSN else "?"
    return f"{WRITABLE_DSN}{joiner}options={quote(f'-csearch_path={schema}', safe='')}"


@pytest.fixture()
def no_auto_export():
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    yield
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


@pytest.fixture()
def make_store():
    """Create throwaway schemas the environment does NOT name; drop them after."""
    created: list[str] = []

    def _make() -> str:
        schema = f"clewexplicit_{uuid.uuid4().hex[:16]}"
        with _connect() as conn, conn.cursor() as cur:
            cur.execute(f'CREATE SCHEMA "{schema}"')
        created.append(schema)
        return _schema_dsn(schema)

    yield _make
    with _connect() as conn, conn.cursor() as cur:
        for schema in created:
            cur.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


@pytest.fixture()
def env_unset():
    """``SCITEX_STORE_DSN`` really unset (as on a hub without it), restored after."""
    prev = os.environ.pop("SCITEX_STORE_DSN", None)
    yield
    if prev is not None:
        os.environ["SCITEX_STORE_DSN"] = prev


def _add(tmp_path, value: str, claim_id: str):
    tex = tmp_path / "paper.tex"
    tex.write_text(f"value {value}\n")
    return clew.add_claim(
        file_path=str(tex), claim_type="value", claim_value=value, claim_id=claim_id
    )


def _ids() -> set[str]:
    return {c.claim_id for c in clew.list_claims(limit=1000)}


class TestProjectStoreTarget:
    def test_claim_written_in_block_is_read_back_from_explicit_store(
        self, no_auto_export, make_store, tmp_path
    ):
        # Arrange
        dsn = make_store()
        with clew.project_store(dsn, project_scope="scope-a"):
            _add(tmp_path, "0.70", "acc")
        # Act
        with clew.project_store(dsn, project_scope="scope-a"):
            ids = _ids()
        # Assert
        assert ids == {"acc"}

    def test_claim_written_in_block_is_absent_from_env_store(
        self, no_auto_export, make_store, tmp_path
    ):
        # Arrange — the environment names the autouse schema, not this one.
        with clew.project_store(make_store(), project_scope="scope-a"):
            _add(tmp_path, "0.70", "acc")
        # Act
        ids = _ids()
        # Assert
        assert ids == set()

    def test_block_works_with_env_dsn_unset(
        self, no_auto_export, make_store, env_unset, tmp_path
    ):
        # Arrange
        dsn = make_store()
        # Act
        with clew.project_store(dsn, project_scope="scope-a"):
            _add(tmp_path, "0.70", "acc")
            ids = _ids()
        # Assert
        assert ids == {"acc"}

    def test_block_scope_wins_over_project_env(self, make_store):
        # Arrange
        from scitex_clew._db._scope import PROJECT_SCOPE_ENV, resolve_project_scope

        prev = os.environ.get(PROJECT_SCOPE_ENV)
        os.environ[PROJECT_SCOPE_ENV] = "env-scope"
        try:
            # Act
            with clew.project_store(make_store(), project_scope="scope-a"):
                scope = resolve_project_scope()
        finally:
            if prev is None:
                os.environ.pop(PROJECT_SCOPE_ENV, None)
            else:
                os.environ[PROJECT_SCOPE_ENV] = prev
        # Assert
        assert scope == "scope-a"

    def test_two_scopes_on_one_store_do_not_see_each_other(
        self, no_auto_export, make_store, tmp_path
    ):
        # Arrange
        dsn = make_store()
        with clew.project_store(dsn, project_scope="scope-a"):
            _add(tmp_path, "0.70", "acc")
        # Act
        with clew.project_store(dsn, project_scope="scope-b"):
            ids = _ids()
        # Assert
        assert ids == set()

    def test_store_target_inside_block_is_the_explicit_dsn(self, make_store):
        # Arrange
        dsn = make_store()
        # Act
        with clew.project_store(dsn, project_scope="scope-a"):
            target = clew.store_target("claims")
        # Assert
        assert target.dsn == dsn

    def test_block_restores_previous_target_on_exit(self, make_store):
        # Arrange
        before = clew.store_target("claims").dsn
        with clew.project_store(make_store(), project_scope="scope-a"):
            pass
        # Act
        after = clew.store_target("claims").dsn
        # Assert
        assert after == before

    def test_get_db_inside_block_uses_explicit_store(self, make_store):
        # Arrange
        from scitex_clew._db import get_db
        from scitex_clew._journal._file import store_fingerprint

        dsn = make_store()
        # Act
        with clew.project_store(dsn, project_scope="scope-a"):
            fingerprint = get_db().store_fingerprint
        # Assert
        assert fingerprint == store_fingerprint(dsn)

    def test_rejects_non_postgres_dsn(self):
        # Arrange
        dsn = "/tmp/claims.db"
        # Act
        with (
            pytest.raises(ValueError) as caught,
            clew.project_store(dsn, project_scope="scope-a"),
        ):
            pass
        # Assert
        assert "PostgreSQL DSN" in str(caught.value)

    def test_rejects_empty_scope(self, make_store):
        # Arrange
        dsn = make_store()
        # Act
        with (
            pytest.raises(ValueError) as caught,
            clew.project_store(dsn, project_scope="  "),
        ):
            pass
        # Assert
        assert "project_scope" in str(caught.value)


class TestProjectStoreThreads:
    def test_concurrent_blocks_each_read_only_their_own_store(
        self, no_auto_export, make_store, tmp_path
    ):
        # Arrange — two threads, two stores, entered INSIDE each thread.
        stores = {"a": make_store(), "b": make_store()}
        barrier = threading.Barrier(2)
        seen: dict[str, set] = {}
        errors: list[BaseException] = []

        def work(name: str) -> None:
            try:
                (tmp_path / name).mkdir()
                with clew.project_store(stores[name], project_scope=f"scope-{name}"):
                    _add(tmp_path / name, "0.70", f"claim_{name}")
                    barrier.wait(timeout=60)
                    seen[name] = _ids()
            except BaseException as exc:  # noqa: BLE001 - surfaced by the assert
                errors.append(exc)

        threads = [threading.Thread(target=work, args=(n,)) for n in stores]
        # Act
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=120)
        # Assert
        assert (errors, seen) == ([], {"a": {"claim_a"}, "b": {"claim_b"}})


# EOF
