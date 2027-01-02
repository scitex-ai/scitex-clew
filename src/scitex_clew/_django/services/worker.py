"""One request per process, authenticated tenant, explicit project scope.

This adapter checks all twenty physical Clew tables before reading rows.
Unsupported package schemas fail closed and require compatibility tests.
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import redirect_stdout
from dataclasses import fields, is_dataclass
from enum import Enum
from pathlib import Path
from uuid import UUID


class OutsideProject(Exception):
    pass


class InvalidRequest(Exception):
    """A caller error Clew itself named (for example an unknown claim type)."""


def _json_default(value):
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        result = {field.name: getattr(value, field.name) for field in fields(value)}
        for name in ("is_verified", "is_verified_from_scratch"):
            if hasattr(value, name):
                result[name] = getattr(value, name)
        return result
    raise TypeError(type(value).__name__)


def execute(payload: dict):
    try:
        import psycopg
    except ModuleNotFoundError as exc:
        from scitex_clew._django._optional import gui_dependency_error

        gui_dependency_error(exc)
    from scitex_dev.store import TenantScope, inspect_tenant_store

    os.environ["SCITEX_STORE_DSN"] = payload["dsn"]
    os.environ["SCITEX_CLEW_PROJECT"] = payload["project_scope"]
    root = Path(payload["root"]).resolve()
    os.chdir(root)
    from scitex_clew.tenant import tenant_schemas

    scope = TenantScope(UUID(payload["tenant_id"]))
    with psycopg.connect(payload["dsn"]) as connection:
        for schema in tenant_schemas():
            status = inspect_tenant_store(
                connection, schema, scope, owner_role=payload["owner_role"]
            )
            if not status.ready:
                raise RuntimeError("Tenant catalogue check failed")

    import scitex_clew as clew
    from scitex_clew._db import get_db

    operation, parameters = payload["operation"], payload["parameters"]
    db = get_db()
    try:
        if operation == "runs":
            runs = db.list_runs(**parameters)
            return {
                "runs": runs,
                "count": len(runs),
                "limit": parameters["limit"],
                "offset": parameters["offset"],
            }
        if operation == "stats":
            return {
                **db.stats(),
                "db_found": True,
                "db_path": None,
                "backend": "postgresql",
            }
        if operation == "dataset_readers":
            # The dataset provenance contract (1.1): which recorded runs READ
            # these project-relative paths, answered from this tenant store.
            from scitex_clew._dataset_readers import records_from_db

            return records_from_db(db, root, list(parameters["paths"]))
        if operation == "claims":
            claims = clew.list_claims(**parameters)
            return {
                "claims": [claim.to_dict() for claim in claims],
                "count": len(claims),
            }
        if operation == "claim_get":
            from scitex_clew._claim._model import _resolve_claim

            claim = _resolve_claim(parameters["claim_id"], db)
            return {"claim": claim.to_dict() if claim is not None else None}

        from scitex_clew._capture._external import is_package_metadata

        def checked(path):
            if path and not (root / path).resolve().is_relative_to(root):
                raise OutsideProject

        for row in db._file_hashes.rows():
            values = row.values
            if (
                values.get("external")
                and values.get("role") == "input"
                and is_package_metadata(values.get("file_path") or "")
            ):
                # Installed-package metadata an older capture recorded as an
                # input (an editable install's ``*.egg-info/PKG-INFO``): the
                # software environment, never project data. Every other
                # path outside the project still fails closed.
                continue
            checked(values.get("file_path"))
        for row in db._runs.rows():
            checked(row.values.get("script_path"))
        for claim in clew.list_claims(limit=1_000_000, include_superseded=True):
            checked(claim.file_path)
            checked(claim.source_file)
        if operation == "claim_add":
            # The caller names project-relative paths only; every path the
            # claim will hash (its manuscript, its source, its file supports)
            # must resolve inside the project, links included.
            for name in ("file_path", "source_file"):
                checked(parameters.get(name))
            for entry in parameters.get("supports") or ():
                if isinstance(entry, str) and entry.startswith("file:"):
                    checked(entry[len("file:") :])
            try:
                claim = clew.add_claim(**parameters, project_root=root)
            except ValueError as exc:
                raise InvalidRequest(str(exc)) from None
            return {"claim": claim.to_dict()}
        if operation == "verify":
            from scitex_clew._evidence_provider._report import ENVIRONMENT_AS_NOTE
            from scitex_clew._evidence_provider._states import classify_outcome
            from scitex_clew._exchange._relpaths import text_without_host_paths

            # The same verdict as the evidence report: how a package was
            # installed on this server says nothing about the claim.
            result = clew.verify_all_claims(
                project_root=root,
                **{"severity_overrides": ENVIRONMENT_AS_NOTE, **parameters},
            )
            summary = result.to_dict()

            def shown(text):
                # Callers see project-relative paths, never the host layout.
                if not isinstance(text, str):
                    return text
                return text_without_host_paths(text, root)

            claims = []
            for row in result.claims:
                state, reason, provider_status = classify_outcome(
                    row.outcome, row.details
                )
                claims.append(
                    {
                        "claim_id": row.claim_id,
                        "location": shown(row.location),
                        "claim_value": row.claim_value,
                        "outcome": row.outcome,
                        "code": provider_status["code"],
                        "state": state,
                        "reason": shown(reason),
                        "severity": row.severity,
                        # Value and record apart: a right number whose file
                        # came from no recorded run is not a wrong number.
                        "facts": row.facts,
                        "details": [shown(detail) for detail in row.details],
                    }
                )
            summary["claims"] = claims
            return summary
        if operation == "status":
            return clew.status()
        if operation == "run":
            if db.get_run(parameters["session_id"]) is None:
                return {
                    "session_id": parameters["session_id"],
                    "status": "unknown",
                    "is_verified": False,
                    "files": [],
                }
            return clew.run(parameters["session_id"], from_scratch=False)
        if operation == "chain":
            return clew.chain(parameters["target"])
        if operation == "dag_json":
            from scitex_clew._viz._json import generate_dag_json

            return generate_dag_json(**parameters)
        if operation == "mermaid":
            return {"mermaid": clew.generate_mermaid_dag(**parameters)}
        raise ValueError("Unsupported read operation")
    finally:
        db.close()


def main() -> int:
    output = sys.stdout
    try:
        payload = json.load(sys.stdin)
        with redirect_stdout(sys.stderr):
            data = execute(payload)
        result, code = {"success": True, "data": data}, 0
    except OutsideProject:
        result, code = {"success": False, "code": "outside_project"}, 1
    except InvalidRequest as exc:
        result = {"success": False, "code": "invalid_request", "message": str(exc)}
        code = 1
    except Exception:  # noqa: BLE001 — sanitize errors at the HTTP/process boundary
        result, code = {"success": False, "code": "store_unavailable"}, 1
    json.dump(result, output, default=_json_default)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
