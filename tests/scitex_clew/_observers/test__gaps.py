#!/usr/bin/env python3
"""A save the store could not record must never yield a verified claim.

The io hooks fail open when the store is unavailable (a save must never
hang), and record the skipped save in a durable, store-independent ledger.
``verify_claim`` then reports a claim on exactly that content as UNVERIFIED,
in both modes, until a recorded save resolves the gap.

Real cluster, a real competing session holding the store's schema lock, real
files -- no mocks (PA-306).
"""

from __future__ import annotations

import json
import os
import warnings

import pytest
import scitex_clew as clew
from scitex_clew._claim._classify import _classify_claim
from scitex_clew._claim._verify import verify_claim
from scitex_clew._cli._exit_codes import UNVERIFIED
from scitex_clew._db import reset_db
from scitex_clew._db._paths import project_root
from scitex_clew._observers import on_io_save
from scitex_clew._observers._gaps import GAPS_DIR_ENV, gap_for, record_gap, resolve_gap


@pytest.fixture
def gaps_dir(tmp_path):
    """This test's own gap ledger directory."""
    previous = os.environ.get(GAPS_DIR_ENV)
    os.environ[GAPS_DIR_ENV] = str(tmp_path / "gaps")
    try:
        yield tmp_path / "gaps"
    finally:
        if previous is None:
            os.environ.pop(GAPS_DIR_ENV, None)
        else:
            os.environ[GAPS_DIR_ENV] = previous


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    tex = root / "paper.tex"
    tex.write_text("x\n" * 12)
    out = root / "results.json"
    out.write_text(json.dumps({"n": 3}))
    with project_root(root.resolve()):
        yield {"root": root, "tex": tex, "out": out}


@pytest.fixture(autouse=True)
def _closed_circuit():
    import scitex_clew._observers as obs

    obs._store_unavailable_until = 0.0
    obs._warned_io_failures.clear()
    yield
    obs._store_unavailable_until = 0.0
    obs._warned_io_failures.clear()


def _hold_runs_schema_lock():
    """Another session takes the advisory lock clew's runs Store() needs."""
    import psycopg
    from scitex_clew._db._core import RUNS_SCHEMA
    from scitex_dev.store import host_store
    from scitex_dev.store._dialect import get_dialect

    reset_db()
    target = host_store(pkg="scitex_clew", name="runs")
    key = get_dialect(target.backend).oplog_table(RUNS_SCHEMA)
    holder = psycopg.connect(os.environ["SCITEX_STORE_DSN"])
    holder.execute(
        "SELECT pg_advisory_xact_lock(hashtext(current_schema() || ':' || %s))",
        (key,),
    )
    return holder


@pytest.fixture
def saved_during_outage(gaps_dir, project):
    """``results.json`` saved while the store could not be opened."""
    saved = os.environ.get("SCITEX_STORE_SCHEMA_LOCK_TIMEOUT_S")
    os.environ["SCITEX_STORE_SCHEMA_LOCK_TIMEOUT_S"] = "1"
    holder = _hold_runs_schema_lock()
    try:
        on_io_save(project["out"], obj=None, kwargs={})
    finally:
        holder.rollback()
        holder.close()
        if saved is None:
            os.environ.pop("SCITEX_STORE_SCHEMA_LOCK_TIMEOUT_S", None)
        else:
            os.environ["SCITEX_STORE_SCHEMA_LOCK_TIMEOUT_S"] = saved
        reset_db()
        import scitex_clew._observers as obs

        obs._store_unavailable_until = 0.0  # the store is back for what follows
    return project


@pytest.fixture
def claim_on_gapped_output(saved_during_outage):
    p = saved_during_outage
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            str(p["tex"]), "value", 10, "3",
            source_file=str(p["out"]), claim_id="gapped", project_root=p["root"],
        )  # fmt: skip
    return verify_claim("gapped")


def test_a_skipped_save_leaves_a_durable_gap_record(saved_during_outage):
    # Arrange
    out = saved_during_outage["out"]
    # Act
    gap = gap_for(out)
    # Assert
    assert gap is not None


def test_a_claim_on_gapped_content_is_unverified_non_strict(claim_on_gapped_output):
    # Arrange
    result = claim_on_gapped_output
    # Act
    code = _classify_claim(result, strict=False)
    # Assert
    assert code == UNVERIFIED


def test_a_claim_on_gapped_content_is_unverified_strict(claim_on_gapped_output):
    # Arrange
    result = claim_on_gapped_output
    # Act
    code = _classify_claim(result, strict=True)
    # Assert
    assert code == UNVERIFIED


def test_a_claim_on_gapped_content_is_exported_as_unrecorded(
    claim_on_gapped_output, tmp_path
):
    # Arrange
    out = tmp_path / "claims.json"
    # Act
    clew.export_claims_json(path=out, read_only=False)
    # Assert
    assert json.loads(out.read_text())["claims"][0]["resolved_status"] == "unrecorded"


def test_the_hint_of_a_gapped_claim_says_to_save_again(
    claim_on_gapped_output, tmp_path
):
    # Arrange
    out = tmp_path / "hints.json"
    # Act
    clew.export_manuscript_hints(path=out, read_only=False)
    # Assert
    assert "Save it again" in json.loads(out.read_text())["hints"][0]["message"]


def test_a_gap_for_other_content_does_not_apply(saved_during_outage):
    # Arrange: the file was rewritten after the unrecorded save
    out = saved_during_outage["out"]
    out.write_text(json.dumps({"n": 4}))
    from scitex_clew._hash import hash_file

    # Act
    gap = gap_for(out, hash_file(out))
    # Assert
    assert gap is None


def test_cached_ledger_sees_a_gap_recorded_after_the_last_lookup(gaps_dir, tmp_path):
    # Arrange: the parsed ledger is cached between lookups
    out = tmp_path / "x.json"
    out.write_text("{}")
    gap_for(out)
    # Act
    record_gap(out, "store unavailable", None)
    # Assert
    assert gap_for(out) is not None


def test_cached_ledger_sees_a_resolution_appended_after_the_last_lookup(
    gaps_dir, tmp_path
):
    # Arrange
    out = tmp_path / "x.json"
    out.write_text("{}")
    record_gap(out, "store unavailable", None)
    gap_for(out)
    # Act
    resolve_gap(out)
    # Assert
    assert gap_for(out) is None


