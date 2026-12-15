"""Handlers of the ``clew`` Web API (see :mod:`scitex_clew._rest`).

Each handler receives the host's authorized project in ``call.project`` and
asks the host for that project's private store; the store is then read or
written in a separate process, one request per process
(:func:`scitex_clew._django.services.project_store.execute`).
"""

from __future__ import annotations

import os
from pathlib import Path

try:
    from scitex_sdk.app.api_exec import ApiPage, ApiProblem
    from scitex_sdk.host import AccessError, store_access
except ImportError as exc:  # the host side needs the [gui] extra
    raise ImportError('The Clew Web API needs: pip install "scitex-clew[gui]"') from exc

from scitex_clew._django.services import project_store

#: Seconds a verification may take before the host answers 503 (retryable).
VERIFY_TIMEOUT_ENV = "SCITEX_CLEW_API_VERIFY_TIMEOUT"
DEFAULT_VERIFY_TIMEOUT = 120.0


def execute(context: dict, operation: str, parameters: dict, **options):
    """Run one store operation; Clew's failures answer with ``clew.*`` codes."""
    try:
        return project_store.execute(context, operation, parameters, **options)
    except project_store.ClewUnavailable as exc:
        raise ApiProblem(
            503, "clew.store_unavailable", str(exc), retryable=True
        ) from None
    except project_store.ClewRequestError as exc:
        if exc.status == 422:
            raise ApiProblem(422, "clew.path_outside_project", str(exc)) from None
        raise ApiProblem(400, "clew.invalid_claim", str(exc)) from None


def _context(call) -> dict:
    project = call.project
    store = store_access(call.request, project.id)
    return {
        "tenant_id": str(store.tenant_id),
        "dsn": store.dsn,
        "project_scope": store.project_scope,
        "root": str(project.root),
        "owner_role": store.owner_role,
    }


def _relative(call, value: str | None) -> str | None:
    """A project-relative path; one that resolves outside is refused (400)."""
    if value is None:
        return None
    root = call.project.root.resolve()
    try:
        path = call.project.path(value)
    except AccessError:
        raise ApiProblem(
            422, "clew.path_outside_project", "Paths must stay inside the project"
        ) from None
    return path.relative_to(root).as_posix()


def _filters(call) -> dict:
    return {
        "file_path": _relative(call, call.params.get("file_path")),
        "claim_type": call.params.get("claim_type"),
    }


def _addressed(call, claim: dict) -> dict:
    """The claim with ``id`` (the item URL's key) and project-relative paths.

    Clew records absolute paths on the host; a caller sees them relative to
    the project, never the host's directory layout.
    """
    root = call.project.root.resolve()
    shown = {"id": claim["claim_id"], **claim}
    for name in ("file_path", "source_file"):
        value = shown.get(name)
        if isinstance(value, str) and value.startswith("/"):
            path = Path(value)
            shown[name] = (
                path.relative_to(root).as_posix() if path.is_relative_to(root) else None
            )
    return shown


def list_claims(call) -> ApiPage:
    parameters = {
        **_filters(call),
        "status": call.params.get("status"),
        "limit": call.offset + call.limit + 1,
    }
    data = execute(_context(call), "claims", parameters)
    claims = data["claims"][call.offset :]
    items = [_addressed(call, claim) for claim in claims[: call.limit]]
    return ApiPage(items=items, has_more=len(claims) > call.limit)


def get_claim(call) -> dict:
    data = execute(_context(call), "claim_get", {"claim_id": call.id})
    if data.get("claim") is None:
        raise ApiProblem(404, "clew.claim_not_found", "No such claim in this project")
    return _addressed(call, data["claim"])


def create_claim(call) -> dict:
    params = dict(call.params)
    for name in ("file_path", "source_file"):
        params[name] = _relative(call, params.get(name))
    supports = params.get("supports")
    if supports is not None:
        if not all(isinstance(entry, str) for entry in supports):
            raise ApiProblem(
                400, "api.invalid_parameter", "supports must be a list of strings"
            )
        params["supports"] = [
            "file:" + _relative(call, entry[len("file:") :])
            if entry.startswith("file:")
            else entry
            for entry in supports
        ]
    parameters = {key: value for key, value in params.items() if value is not None}
    return _addressed(call, execute(_context(call), "claim_add", parameters)["claim"])


def verify_claims(call) -> dict:
    parameters = {
        **{key: value for key, value in _filters(call).items() if value is not None},
        "strict": call.params.get("strict", True),
    }
    try:
        timeout = float(os.environ.get(VERIFY_TIMEOUT_ENV, DEFAULT_VERIFY_TIMEOUT))
    except ValueError:
        timeout = DEFAULT_VERIFY_TIMEOUT
    return execute(_context(call), "verify", parameters, timeout=timeout)


# EOF
