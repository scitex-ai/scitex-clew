"""The ``clew`` Web API end to end: sdk contract -> handler -> tenant store.

Real PostgreSQL (the suite's writable DSN), a tenant provisioned the way a
Cloud host provisions one, and scitex-sdk's own executor (scope check,
parameter validation, project resolution, response shaping). The host's role
is played by a small provider that hands out that tenant, which is exactly
what a host implements; nothing in Clew is replaced.
"""

from __future__ import annotations

import json
import os
import uuid

import pytest

from tests.scitex_clew._exchange._records_support import TENANT_OWNER
from tests.scitex_clew.tenant.test___init__ import _admin, _tenant_login

READ = ("clew:claims:read",)
WRITE = ("clew:claims:read", "clew:claims:write")


class _HostStore:
    """The host side of ``scitex_sdk.host.store_access``: one provisioned tenant."""

    access = None

    def store_access(self, project_id, request):
        return type(self).access


@pytest.fixture(scope="module", autouse=True)
def configured_django():
    import django
    from django.conf import settings

    if not settings.configured:
        # The same settings the hosted app's view tests configure, so the
        # order in which pytest collects the modules does not matter.
        settings.configure(
            SECRET_KEY="synthetic-preview-tests",
            DEFAULT_CHARSET="utf-8",
            INSTALLED_APPS=[
                "django.contrib.auth",
                "django.contrib.contenttypes",
                "scitex_sdk.app",
                "scitex_sdk.ui",
                "scitex_clew._django.apps.ClewAppConfig",
            ],
            SCITEX_APP_MODE="standalone",
        )
        django.setup()


@pytest.fixture(scope="module")
def tenant_login():
    from scitex_clew.tenant import provision_tenant

    with _tenant_login() as (scope, dsn):
        provision_tenant(_admin(), dsn, scope, owner_role=TENANT_OWNER)
        yield scope, dsn


@pytest.fixture
def tenant(tenant_login):
    """One project scope per test in the module's tenant."""
    from scitex_sdk.host import StoreAccess

    scope, dsn = tenant_login
    _HostStore.access = StoreAccess(
        tenant_id=scope.tenant_id,
        dsn=dsn,
        project_scope=f"api-test-{uuid.uuid4().hex}",
        owner_role=TENANT_OWNER,
    )
    yield
    _HostStore.access = None


@pytest.fixture
def api(tenant, tmp_path):
    """``call(op_id, scopes, **params)`` through scitex-sdk's executor."""
    from django.test import override_settings
    from scitex_clew._rest import OPERATIONS
    from scitex_sdk.app.api_exec import ApiCaller, execute
    from scitex_sdk.host import AccessError, ProjectAccess

    root = tmp_path / "project"
    root.mkdir()
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    saved = os.environ.get("SCITEX_DIR")
    os.environ["SCITEX_DIR"] = str(runtime)
    ops = {op.operation_id: op for op in OPERATIONS}

    def resolve(caller, project_id, write):
        if project_id != "owner/project":
            raise AccessError("Project not available", 404)
        return ProjectAccess(project_id, "Synthetic", root, can_write=True)

    def call(op_id, scopes=WRITE, item_id=None, **params):
        caller = ApiCaller(user=None, scopes=scopes, token_id="t1")
        with override_settings(SCITEX_PROJECT_STORE=_HostStore):
            result = execute(
                ops[op_id],
                caller,
                {"project": "owner/project", **params},
                item_id=item_id,
                resolve_project=resolve,
                request=object(),
            )
        return result.status, result.body

    yield root, call
    if saved is None:
        os.environ.pop("SCITEX_DIR", None)
    else:
        os.environ["SCITEX_DIR"] = saved


@pytest.fixture
def registered(api):
    root, call = api
    (root / "results.json").write_text(json.dumps({"auc": 0.91}))
    (root / "paper.tex").write_text("AUC was 0.91.\n")
    status, body = call(
        "clew.claims.create",
        claim_id="auc",
        file_path="paper.tex",
        claim_type="value",
        line_number=1,
        claim_value="0.91",
        value=0.91,
        source_file="results.json",
        source_keys={".": {"pointer": "/auc"}},
    )
    return root, call, status, body


def test_the_plugin_declares_four_claim_operations():
    # Arrange
    from scitex_clew._rest import OPERATIONS

    # Act
    urls = sorted(f"{op.method} {op.url}" for op in OPERATIONS)
    # Assert
    assert urls == [
        "GET /api/v1/clew/claims",
        "GET /api/v1/clew/claims/{claim_id}",
        "POST /api/v1/clew/claims",
        "POST /api/v1/clew/claims/validate",
    ]


def test_the_entry_point_publishes_the_plugin():
    # Arrange
    from importlib.metadata import entry_points

    # Act
    names = {ep.name: ep.value for ep in entry_points(group="scitex.apis")}
    # Assert
    assert names.get("clew") == "scitex_clew._rest:PLUGIN"


def test_create_registers_a_claim_and_answers_201(registered):
    # Arrange
    _, _, status, body = registered
    # Act
    data = body["data"]
    # Assert
    assert (status, data["id"], data["source_file"]) == (201, "auc", "results.json")


def test_list_returns_the_registered_claim(registered):
    # Arrange
    _, call, _, _ = registered
    # Act
    status, body = call("clew.claims.list", scopes=READ)
    # Assert
    assert (status, [c["id"] for c in body["data"]]) == (200, ["auc"])


def test_get_returns_one_claim(registered):
    # Arrange
    _, call, _, _ = registered
    # Act
    status, body = call("clew.claims.get", scopes=READ, item_id="auc")
    # Assert
    assert (status, body["data"]["claim_value"]) == (200, "0.91")


def test_get_of_an_unknown_claim_is_404(registered):
    # Arrange
    _, call, _, _ = registered
    # Act
    status, body = call("clew.claims.get", scopes=READ, item_id="nope")
    # Assert
    assert (status, body["code"]) == (404, "clew.claim_not_found")


def test_verify_reports_a_matching_source_as_supported(registered):
    # Arrange
    _, call, _, _ = registered
    # Act
    status, body = call("clew.claims.validate", strict=False)
    claim = body["data"]["claims"][0]
    # Assert
    assert (status, claim["outcome"], claim["state"]) == (200, "OK", "supported")


def test_verify_detects_a_changed_source(registered):
    # Arrange
    root, call, _, _ = registered
    (root / "results.json").write_text(json.dumps({"auc": 0.5}))
    # Act
    _, body = call("clew.claims.validate", strict=False)
    claim = body["data"]["claims"][0]
    # Assert
    assert (claim["outcome"], claim["code"], claim["state"]) == (
        "HASH_MISMATCH",
        12,
        "not_supported",
    )


def test_strict_verify_without_a_recorded_run_has_no_evidence_graph(registered):
    # Arrange
    _, call, _, _ = registered
    # Act
    _, body = call("clew.claims.validate")
    claim = body["data"]["claims"][0]
    # Assert
    assert (claim["outcome"], claim["state"]) == ("NO_LINEAGE", "no_evidence_graph")


def test_strict_verify_says_value_and_record_apart(registered):
    # Arrange
    _, call, _, _ = registered
    # Act
    _, body = call("clew.claims.validate")
    facts = body["data"]["claims"][0]["facts"]
    # Assert
    assert (facts["value"], facts["record"]) == ("matches", "none known")


def test_verify_asks_an_unchecked_value_for_its_registered_source(api):
    # Arrange -- 0.91 stands twice in the file, so nothing checks the value.
    from scitex_clew._sources import register_source

    root, call = api
    (root.parent / "pyproject.toml").write_text("[project]\nname = 'host'\n")
    (root / "results.json").write_text(json.dumps({"auc": 0.91, "best": 0.91}))
    (root / "paper.tex").write_text("AUC was 0.91.\n")
    (root / "other.csv").write_text("other\n")
    register_source(
        [root / "other.csv"],
        sources_path=root / ".scitex" / "clew" / "signed" / "sources.json",
        root=root,
    )
    call(
        "clew.claims.create",
        claim_id="auc",
        file_path="paper.tex",
        claim_type="value",
        line_number=1,
        claim_value="0.91",
        source_file="results.json",
    )
    # Act
    _, body = call("clew.claims.validate", strict=False)
    # Assert
    claim = body["data"]["claims"][0]
    assert (claim["outcome"], claim["severity"]) == ("UNSOURCED", "error")


def test_the_strict_field_says_what_an_outsider_may_not_have():
    # Arrange
    from scitex_clew._rest import OPERATIONS

    op = next(o for o in OPERATIONS if o.operation_id == "clew.claims.validate")
    # Act
    help_text = str(next(f for f in op.params if f.name == "strict"))
    # Assert
    assert "recorded run" in help_text


def test_a_read_scope_cannot_register(api):
    # Arrange
    _, call = api
    # Act
    status, body = call(
        "clew.claims.create", scopes=READ, file_path="paper.tex", claim_type="text"
    )
    # Assert
    assert (status, body["code"]) == (403, "api.insufficient_scope")


def test_a_source_outside_the_project_is_refused(api):
    # Arrange
    root, call = api
    (root.parent / "secret.json").write_text("{}")
    # Act
    status, _ = call(
        "clew.claims.create",
        file_path="paper.tex",
        claim_type="value",
        source_file="../secret.json",
    )
    # Assert
    assert status == 422


def test_a_link_to_outside_the_project_is_refused(api):
    # Arrange
    root, call = api
    (root.parent / "secret.json").write_text("{}")
    (root / "link.json").symlink_to(root.parent / "secret.json")
    # Act
    status, _ = call(
        "clew.claims.create",
        file_path="paper.tex",
        claim_type="value",
        source_file="link.json",
    )
    # Assert
    assert status == 422


def test_a_file_support_outside_the_project_is_refused(api):
    # Arrange
    root, call = api
    (root.parent / "secret.py").write_text("x = 1\n")
    # Act
    status, _ = call(
        "clew.claims.create",
        file_path="paper.tex",
        claim_type="text",
        supports=["file:../secret.py"],
    )
    # Assert
    assert status == 422


def test_a_link_planted_after_registration_blocks_verification(registered):
    # Arrange
    root, call, _, _ = registered
    secret = root.parent / "secret.json"
    secret.write_text(json.dumps({"auc": 0.91}))
    (root / "results.json").unlink()
    (root / "results.json").symlink_to(secret)
    # Act
    status, _ = call("clew.claims.validate", strict=False)
    # Assert
    assert status == 422


def test_an_invalid_claim_is_a_400_not_a_503(api):
    # Arrange
    _, call = api
    # Act
    status, body = call(
        "clew.claims.create",
        file_path="paper.tex",
        claim_type="text",
        supports=["auc-not-registered", "auc-not-registered"],
        source_keys={"pointer": "/x"},
    )
    # Assert
    assert (status, body["code"]) == (400, "clew.invalid_claim")
