"""The Hub Clew app's read worker and installed-package metadata records.

Earlier captures recorded the metadata of editable installs
(``/<pkg>/src/<pkg>.egg-info/PKG-INFO``) as external inputs of every run on a
host with such installs, so the worker refused a brand-new project's store
("outside the project") and the app showed an empty graph. Such a row is the
software environment, never data: the worker reads past it. Any other path
outside the project still fails closed.

A tenant store provisioned by the operator API, read by the real worker as
its tenant login. No mocks.
"""

from __future__ import annotations

import os

import pytest

from tests.scitex_clew._exchange._records_support import (
    TENANT_OWNER,
    TGT_SCOPE,
    _env,
    _store,
    _tenant_store,
)

#: What the Project tab asks for (``views.api.get_mermaid_dag`` defaults).
_PROJECT_GRAPH = {"session_id": None, "path_mode": "name", "target_file": None,
                  "target_files": None, "claims": False, "show_hashes": False}  # fmt: skip


def _worker(tenant, dsn, root, operation, parameters=None):
    """The Hub Clew app's real read worker, as it runs per request."""
    from scitex_clew._db import reset_db
    from scitex_clew._django.services.worker import OutsideProject, execute

    payload = {"dsn": dsn, "project_scope": TGT_SCOPE, "root": str(root),
               "tenant_id": str(tenant), "owner_role": TENANT_OWNER,
               "operation": operation, "parameters": parameters or {}}  # fmt: skip
    cwd = os.getcwd()
    try:
        with _env(SCITEX_STORE_DSN=dsn, SCITEX_CLEW_PROJECT=TGT_SCOPE):
            reset_db()
            return execute(payload)
    except OutsideProject as exc:
        return exc
    finally:
        os.chdir(cwd)
        reset_db()


def _record(root, external_path):
    """One in-project run that also read ``external_path`` from outside."""
    from scitex_clew._capture._external import external_info
    from scitex_clew._db import get_db
    from scitex_clew._tracker import SessionTracker

    script = root / "make.py"
    script.write_text("# make\n")
    raw = root / "raw.csv"
    raw.write_text("x\n1\n")
    out = root / "out.json"
    out.write_text("{}")
    run = SessionTracker("S-env", script_path=str(script))
    run.record_input(raw)
    run.record_output(out)
    run.finalize()
    get_db().add_file_hash(
        "S-env",
        str(external_path),
        "0" * 64,
        "input",
        external=external_info(str(external_path), None),
    )


def _read_store(base, case):
    """Record one project whose run read ``case`` from outside; read it back."""
    external = {
        "metadata": base / "lib" / "src" / "lib.egg-info" / "PKG-INFO",
        "data": base / "shared" / "raw.csv",
    }[case]
    external.parent.mkdir(parents=True)
    external.write_text("Name: lib\n" if case == "metadata" else "x\n1\n")
    root = base / case
    root.mkdir()
    with _env(SCITEX_CLEW_AUTO_EXPORT_CLAIMS="0"):
        with _tenant_store() as (tenant_id, dsn):
            with _store(dsn, TGT_SCOPE):
                _record(root, external)
            return {
                "status": _worker(tenant_id, dsn, root, "status"),
                "claims": _worker(tenant_id, dsn, root, "claims"),
                "mermaid": _worker(tenant_id, dsn, root, "mermaid", _PROJECT_GRAPH),
            }


@pytest.fixture
def metadata_store(tmp_path):
    return _read_store(tmp_path.resolve(), "metadata")


@pytest.fixture
def data_store(tmp_path):
    return _read_store(tmp_path.resolve(), "data")


def test_worker_reads_a_store_whose_run_read_package_metadata(metadata_store):
    # Arrange
    results = metadata_store
    # Act
    refused = [op for op, r in results.items() if isinstance(r, Exception)]
    # Assert
    assert refused == []


def test_worker_graph_shows_the_run_despite_package_metadata(metadata_store):
    # Arrange
    graph = metadata_store["mermaid"]["mermaid"]
    # Act
    drawn = ("make.py" in graph, "raw.csv" in graph)
    # Assert
    assert drawn == (True, True)


def test_worker_still_refuses_other_paths_outside_the_project(data_store):
    # Arrange
    from scitex_clew._django.services.worker import OutsideProject

    # Act
    status = data_store["status"]
    # Assert
    assert isinstance(status, OutsideProject)
