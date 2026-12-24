"""The public tenant surface a Cloud host uses to give a project its store.

Real PostgreSQL (the suite's writable DSN), real operator API, no mocks: a
tenant LOGIN is created the way a host creates it, then provisioned through
:func:`scitex_clew.tenant.provision_tenant`, then read by the hosted Clew
app's own request worker.
"""

from __future__ import annotations

import os
import uuid
from contextlib import contextmanager

import pytest

from tests.conftest import WRITABLE_DSN, _connect
from tests.scitex_clew._exchange._records_support import TENANT_OWNER, _dsn


@contextmanager
def _tenant_login():
    """An unprivileged tenant LOGIN (and the owner role), as a host creates them."""
    from scitex_dev.store import TenantScope

    scope, password = TenantScope(uuid.uuid4()), uuid.uuid4().hex
    created_owner = False
    with _connect() as conn:
        if (
            conn.execute(
                "SELECT 1 FROM pg_roles WHERE rolname=%s", (TENANT_OWNER,)
            ).fetchone()
            is None
        ):
            conn.execute(f"CREATE ROLE {TENANT_OWNER} NOLOGIN NOBYPASSRLS")
            created_owner = True
        conn.execute(f"CREATE ROLE {scope.principal} LOGIN PASSWORD '{password}'")
    try:
        yield scope, _dsn(scope.namespace, scope.principal, password)
    finally:
        with _connect() as conn:
            conn.execute(f'DROP SCHEMA IF EXISTS "{scope.namespace}" CASCADE')
            roles = [scope.principal] + ([TENANT_OWNER] if created_owner else [])
            for role in roles:
                conn.execute(f"DROP OWNED BY {role}")
                conn.execute(f"DROP ROLE {role}")


def _admin():
    from scitex_dev.store import StoreTarget

    return StoreTarget.postgres(WRITABLE_DSN, pkg="scitex_clew")


@pytest.fixture(scope="module")
def provisioned():
    """Provision twice, then let the request worker read the result."""
    from scitex_clew._db import reset_db
    from scitex_clew._django.services.worker import execute
    from scitex_clew.tenant import provision_tenant

    with _tenant_login() as (scope, dsn):
        first = provision_tenant(_admin(), dsn, scope, owner_role=TENANT_OWNER)
        second = provision_tenant(_admin(), dsn, scope, owner_role=TENANT_OWNER)
        payload = {
            "dsn": dsn,
            "project_scope": "tenant-provision-scope",
            "root": os.getcwd(),
            "tenant_id": str(scope.tenant_id),
            "owner_role": TENANT_OWNER,
            "operation": "stats",
            "parameters": {},
        }
        cwd = os.getcwd()
        saved = {
            k: os.environ.get(k) for k in ("SCITEX_STORE_DSN", "SCITEX_CLEW_PROJECT")
        }
        try:
            reset_db()
            stats = execute(payload)
        finally:
            os.chdir(cwd)
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            reset_db()
        yield {"first": first, "second": second, "stats": stats}


def test_tenant_schemas_names_every_store_clew_opens():
    # Arrange
    from scitex_clew._db._stores import store_schemas
    from scitex_clew.tenant import tenant_schemas

    # Act
    names = [schema.name for schema in tenant_schemas()]
    # Assert
    assert names == [schema.name for schema in store_schemas()]


@pytest.fixture
def tenant_ledgers(tmp_path):
    """A provisioned tenant writing the manuscript ledgers as its own login.

    This is what a hosted Writer compile does: it registers the manuscript's
    citations (and stamps, environments) through the tenant DSN, which may not
    create tables. Before every Clew store was provisioned, the first such
    write failed with "permission denied for schema scitex_u_...".
    """
    import scitex_clew as clew
    from scitex_clew._attest._stamp import _stamps_store
    from scitex_clew.tenant import provision_tenant

    from tests.scitex_clew._exchange._records_support import _store

    root = tmp_path
    bib = root / "refs.bib"
    bib.write_text("@article{Smith2020,\n  title = {A Study},\n  year = {2020},\n}\n")
    manuscript = root / "manuscript.tex"
    manuscript.write_text("As shown \\cite{Smith2020}.\n")
    with _tenant_login() as (scope, dsn):
        provision_tenant(_admin(), dsn, scope, owner_role=TENANT_OWNER)
        with _store(dsn, "tenant-ledger-scope"):
            clew.register_citations(
                ["Smith2020"],
                [str(bib)],
                manuscript_file=str(manuscript),
                resolver=None,
            )
            keys = [c.cite_key for c in clew.list_citations()]
            _stamps_store().close()
        yield {"keys": keys}


def test_tenant_login_registers_citations_in_a_provisioned_store(tenant_ledgers):
    # Arrange
    observed = tenant_ledgers
    # Act
    keys = observed["keys"]
    # Assert
    assert keys == ["Smith2020"]


def test_first_provisioning_creates_every_tenant_store(provisioned):
    # Arrange
    from scitex_clew.tenant import tenant_schemas

    # Act
    created = provisioned["first"]
    # Assert
    assert created == tuple(schema.name for schema in tenant_schemas())


def test_repeat_provisioning_creates_nothing(provisioned):
    # Arrange
    second = provisioned["second"]
    # Act
    created = len(second)
    # Assert
    assert created == 0


def test_the_request_worker_reads_a_provisioned_tenant(provisioned):
    # Arrange
    stats = provisioned["stats"]
    # Act
    backend = stats.get("backend")
    # Assert
    assert backend == "postgresql"


@pytest.fixture(scope="module")
def reprovisioned_older_store():
    """A tenant whose claims store predates ``source_references``, provisioned again.

    The column is dropped as the cluster admin to recreate a store written by
    a Clew older than 0.55; the second ``provision_tenant`` must add it back
    as the owner, since the tenant login may not.
    """
    from scitex_clew.tenant import provision_tenant

    with _tenant_login() as (scope, dsn):
        provision_tenant(_admin(), dsn, scope, owner_role=TENANT_OWNER)
        with _connect() as conn:
            conn.execute(
                f'ALTER TABLE "{scope.namespace}".claims_rows '
                "DROP COLUMN source_references"
            )
        provision_tenant(_admin(), dsn, scope, owner_role=TENANT_OWNER)
        with _connect() as conn:
            found = conn.execute(
                "SELECT 1 FROM information_schema.columns WHERE table_schema=%s "
                "AND table_name='claims_rows' AND column_name='source_references'",
                (scope.namespace,),
            ).fetchone()
        yield {"column_present": found is not None}


def test_reprovisioning_adds_a_field_an_older_store_lacks(reprovisioned_older_store):
    # Arrange
    observed = reprovisioned_older_store
    # Act
    present = observed["column_present"]
    # Assert
    assert present is True


@pytest.fixture
def backfilled_older_tenant():
    """A tenant provisioned before the citations store was a tenant store.

    Its citations tables are dropped as the cluster admin; provisioning again
    (the host's backfill) must create exactly that store, after which the
    request worker's catalogue check passes for every store.
    """
    from scitex_clew._citation._model import CITATIONS_SCHEMA
    from scitex_clew.tenant import _ready, provision_tenant, tenant_schemas
    from scitex_dev.store._dialect._postgres import PostgresDialect

    with _tenant_login() as (scope, dsn):
        provision_tenant(_admin(), dsn, scope, owner_role=TENANT_OWNER)
        with _connect() as conn:
            for table in PostgresDialect().schema_tables(CITATIONS_SCHEMA):
                conn.execute(f'DROP TABLE "{scope.namespace}"."{table}" CASCADE')
        created = provision_tenant(_admin(), dsn, scope, owner_role=TENANT_OWNER)
        ready = [
            _ready(dsn, schema, scope, TENANT_OWNER).ready
            for schema in tenant_schemas()
        ]
        yield {"created": created, "ready": ready}


def test_reprovisioning_creates_a_store_an_older_tenant_lacks(backfilled_older_tenant):
    # Arrange
    observed = backfilled_older_tenant
    # Act
    created = observed["created"]
    # Assert
    assert created == ("citations",)


def test_backfilled_tenant_passes_the_worker_check(backfilled_older_tenant):
    # Arrange
    observed = backfilled_older_tenant
    # Act
    ready = observed["ready"]
    # Assert
    assert all(ready)


def test_provisioning_refuses_a_missing_tenant_login():
    # Arrange
    from scitex_clew.tenant import provision_tenant
    from scitex_dev.store import StoreProvisionError, TenantScope

    scope = TenantScope(uuid.uuid4())
    dsn = _dsn(scope.namespace, scope.principal, "no-such-login")
    # Act
    attempt = lambda: provision_tenant(_admin(), dsn, scope, owner_role=TENANT_OWNER)
    # Assert
    with pytest.raises(StoreProvisionError):
        attempt()


def test_project_scope_is_minted_into_the_project(tmp_path):
    # Arrange
    from scitex_clew.tenant import project_scope_for

    # Act
    scope = project_scope_for(tmp_path)
    # Assert
    assert (tmp_path / ".scitex/clew/project-id").read_text().strip() == scope


def test_project_scope_reuses_the_persisted_id(tmp_path):
    # Arrange
    from scitex_clew.tenant import project_scope_for

    first = project_scope_for(tmp_path)
    # Act
    again = project_scope_for(tmp_path)
    # Assert
    assert again == first


def test_project_scope_reads_an_id_a_run_already_wrote(tmp_path):
    # Arrange
    from scitex_clew.tenant import project_scope_for

    (tmp_path / ".scitex/clew").mkdir(parents=True)
    (tmp_path / ".scitex/clew/project-id").write_text("clew-existing\n")
    # Act
    scope = project_scope_for(tmp_path)
    # Assert
    assert scope == "clew-existing"


def test_project_scope_without_create_does_not_mint(tmp_path):
    # Arrange
    from scitex_clew.tenant import project_scope_for

    # Act
    scope = project_scope_for(tmp_path, create=False)
    # Assert
    assert scope is None
