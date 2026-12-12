#!/usr/bin/env python3
"""Every store Clew keeps, and how a database gets all of them.

WHY THIS EXISTS
---------------
Clew's records live in eight stores in ONE database: the run lineage (runs,
file hashes, verification results, session parents, environments) and the
manuscript ledgers (claims, citations, stamps). A claim verifies only when
its run lineage is in the same database as the claim.

A PostgreSQL database that declares scitex-dev's managed role contract
(``scitex_store_owner`` / ``scitex_rw``) refuses to let an application login
create tables, so each store must be provisioned by the database's migration
identity first. Until now Clew published no list of its stores and no command
to provision them: a host or a researcher provisioned what they had hit, and a
project whose ``claims`` store was provisioned but whose ``runs`` store was
not recorded claims with no lineage. Every recording session then failed with
a bare ``StoreProvisionError`` and every claim showed as unverified.

* :func:`store_schemas` — the single list of Clew's stores.
* :func:`provision_stores` — create all of them in one database (the
  ``clew store provision`` command).
* :func:`explain_unprovisioned` — re-raise a refused open with the store, the
  database (without credentials) and the command that fixes it.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from scitex_dev.store import StoreProvisionError, StoreSchemaOutdatedError

__all__ = [
    "ClewStoreNotProvisioned",
    "explain_unprovisioned",
    "provision_stores",
    "store_schemas",
]

#: The command a refused open names.
PROVISION_COMMAND = "clew store provision --dsn <migration-identity DSN>"


class ClewStoreNotProvisioned(StoreProvisionError):
    """A Clew store is missing from (or outdated in) a managed database."""


def store_schemas() -> tuple[Any, ...]:
    """Every store Clew opens, run lineage first, then the manuscript ledgers."""
    from .._attest._stamp import STAMPS_SCHEMA
    from .._citation._model import CITATIONS_SCHEMA
    from .._claim._store import _CLAIMS_SCHEMA
    from ._schema import (
        ENVIRONMENTS_SCHEMA,
        FILE_HASHES_SCHEMA,
        RUNS_SCHEMA,
        SESSION_PARENTS_SCHEMA,
        VERIFICATION_RESULTS_SCHEMA,
    )

    return (
        RUNS_SCHEMA,
        FILE_HASHES_SCHEMA,
        VERIFICATION_RESULTS_SCHEMA,
        SESSION_PARENTS_SCHEMA,
        ENVIRONMENTS_SCHEMA,
        _CLAIMS_SCHEMA,
        CITATIONS_SCHEMA,
        STAMPS_SCHEMA,
    )


def _describe(target: Any) -> str:
    describe = getattr(target, "describe", None)
    try:
        return str(describe()) if callable(describe) else "the configured store"
    except Exception:  # noqa: BLE001 - only a label for the message
        return "the configured store"


def unprovisioned_message(name: str, target: Any, cause: BaseException) -> str:
    """The actionable message for a refused open of store ``name``."""
    names = ", ".join(schema.name for schema in store_schemas())
    return (
        f"Clew store {name!r} is not provisioned in {_describe(target)}, and "
        "this database does not let the current login create tables "
        f"({cause}). Clew keeps all of its stores ({names}) in one database; "
        "with any of them missing, sessions record no lineage and every claim "
        "shows as unverified. Provision all of them once, as the database's "
        f"migration identity:\n    {PROVISION_COMMAND}\nthen re-run. If the "
        "claims were registered in a different database, set SCITEX_STORE_DSN "
        "to the same value in every process that runs analyses or compiles."
    )


def outdated_message(name: str, target: Any, cause: BaseException) -> str:
    """The actionable message for an open of a store older than this Clew."""
    return (
        f"Clew store {name!r} in {_describe(target)} is older than this Clew "
        f"and the current login may not alter it ({cause}). Apply the new "
        "fields once, as the database's migration identity:\n"
        f"    {PROVISION_COMMAND}\n"
        "or, for hosted tenant stores (one namespace per tenant):\n"
        "    scitex-dev store migrate --dsn <owner DSN> --schema "
        "scitex_clew.tenant:tenant_schemas --owner-role <owner role> "
        "--all-namespaces\nthen re-run."
    )


@contextmanager
def explain_unprovisioned(name: str, target: Any) -> Iterator[None]:
    """Turn a store-open refusal into :class:`ClewStoreNotProvisioned`.

    Subclasses ``StoreProvisionError``, so callers that already catch it are
    unchanged; only the message now says what to run.
    """
    try:
        yield
    except ClewStoreNotProvisioned:
        raise
    except StoreSchemaOutdatedError as exc:
        raise ClewStoreNotProvisioned(outdated_message(name, target, exc)) from exc
    except StoreProvisionError as exc:
        raise ClewStoreNotProvisioned(unprovisioned_message(name, target, exc)) from exc


def _target(dsn: str | None, name: str) -> Any:
    from scitex_dev.store import StoreTarget

    from ._explicit import store_target

    if dsn:
        return StoreTarget.postgres(dsn, pkg="scitex_clew", name=name)
    return store_target(name)


def _is_managed(target: Any) -> bool:
    """Whether the database declares scitex-dev's managed role contract."""
    from scitex_dev.store import Backend
    from scitex_dev.store._dialect import get_dialect
    from scitex_dev.store._provision import requires_privileged_provisioning

    connection = get_dialect(Backend.POSTGRES).connect(target)
    try:
        return requires_privileged_provisioning(connection)
    finally:
        connection.close()


def provision_stores(
    dsn: str | None = None,
    *,
    owner_role: str | None = None,
    writer_role: str | None = None,
    dry_run: bool = False,
) -> list[dict]:
    """Create every Clew store (:func:`store_schemas`) in one database.

    Idempotent. On a database with scitex-dev's managed role contract, or
    when ``owner_role`` / ``writer_role`` are given, each store is created by
    ``scitex_dev.store.provision_store_acl`` (owner role owns the tables, the
    writer role gets DML) — run this as the database's migration identity. On
    any other database each store is simply opened once, which creates it.

    Parameters
    ----------
    dsn : str, optional
        The database to provision, as a login allowed to create the tables.
        Default: the store Clew uses here (``SCITEX_STORE_DSN`` / host store).
    owner_role, writer_role : str, optional
        The NOLOGIN owner and DML roles. Default: scitex-dev's
        ``scitex_store_owner`` / ``scitex_rw`` on a managed database.
    dry_run : bool, optional
        Report the stores and the mode; create nothing.

    Returns
    -------
    list of dict
        One ``{"store", "mode", "ready"}`` record per store.
    """
    from scitex_dev.store import (
        DEFAULT_OWNER_ROLE,
        DEFAULT_WRITER_ROLE,
        Store,
        WriterPolicy,
        provision_store_acl,
    )

    from ._schema import resolve_node_id

    schemas = store_schemas()
    explicit_roles = owner_role is not None or writer_role is not None
    managed = explicit_roles or _is_managed(_target(dsn, schemas[0].name))
    mode = "acl" if managed else "open"
    report = []
    for schema in schemas:
        target = _target(dsn, schema.name)
        if dry_run:
            report.append({"store": schema.name, "mode": mode, "ready": None})
            continue
        if managed:
            status = provision_store_acl(
                target,
                schema,
                owner_role=owner_role or DEFAULT_OWNER_ROLE,
                writer_role=writer_role or DEFAULT_WRITER_ROLE,
            )
            ready = bool(status.ready)
        else:
            Store(
                target,
                schema,
                node=resolve_node_id(),
                writer_policy=WriterPolicy.MULTI_WRITER,
            ).close()
            ready = True
        report.append({"store": schema.name, "mode": mode, "ready": ready})
    return report


# EOF
