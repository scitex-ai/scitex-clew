#!/usr/bin/env python3
"""Tests for Clew's store list and provisioning (``clew store provision``).

Real isolated store (no mocks); AAA, one assertion each.
"""

from __future__ import annotations

from click.testing import CliRunner
from scitex_clew._db._stores import (
    ClewStoreNotProvisioned,
    explain_unprovisioned,
    provision_stores,
    store_schemas,
)
from scitex_dev.store import StoreProvisionError, StoreSchemaOutdatedError


class _Target:
    def describe(self):
        return "postgres db=paper"


class TestStoreSchemas:
    def test_lists_every_store_clew_opens(self):
        # Arrange
        # Act
        names = [schema.name for schema in store_schemas()]
        # Assert
        assert names == [
            "runs",
            "file_hashes",
            "verification_results",
            "session_parents",
            "environments",
            "claims",
            "citations",
            "stamps",
        ]


class TestExplainUnprovisioned:
    def _raise(self):
        with explain_unprovisioned("runs", _Target()):
            raise StoreProvisionError("Store 'runs' needs PostgreSQL DDL")

    def test_names_the_fix_command(self):
        # Arrange
        # Act
        try:
            self._raise()
        except ClewStoreNotProvisioned as exc:
            message = str(exc)
        # Assert
        assert "clew store provision" in message

    def test_still_a_store_provision_error(self):
        # Arrange
        # Act
        try:
            self._raise()
        except StoreProvisionError as exc:
            caught = exc
        # Assert -- existing `except StoreProvisionError` callers are unchanged
        assert isinstance(caught, ClewStoreNotProvisioned)

    def test_names_the_database_without_credentials(self):
        # Arrange
        # Act
        try:
            self._raise()
        except ClewStoreNotProvisioned as exc:
            message = str(exc)
        # Assert
        assert "postgres db=paper" in message


class TestExplainOutdated:
    def _raise(self):
        with explain_unprovisioned("claims", _Target()):
            raise StoreSchemaOutdatedError(
                "Store 'claims' is older than its declaration",
                schema_name="claims",
                table="claims_rows",
                missing_fields=("source_references",),
            )

    def test_names_the_tenant_migration_command(self):
        # Arrange
        # Act
        try:
            self._raise()
        except ClewStoreNotProvisioned as exc:
            message = str(exc)
        # Assert
        assert "scitex-dev store migrate" in message

    def test_says_the_store_is_older_not_missing(self):
        # Arrange
        # Act
        try:
            self._raise()
        except ClewStoreNotProvisioned as exc:
            message = str(exc)
        # Assert
        assert "older than this Clew" in message


class TestProvisionStores:
    def test_unmanaged_database_gets_every_store(self):
        # Arrange -- the isolated test schema is not a managed database
        # Act
        report = provision_stores()
        # Assert
        assert [r["ready"] for r in report] == [True] * len(store_schemas())

    def test_dry_run_creates_nothing(self):
        # Arrange
        # Act
        report = provision_stores(dry_run=True)
        # Assert
        assert {r["ready"] for r in report} == {None}

    def test_cli_reports_each_store(self):
        # Arrange
        from scitex_clew._cli._main import main

        # Act
        result = CliRunner().invoke(main, ["store", "provision", "--dry-run"])
        # Assert
        assert "stamps" in result.output
