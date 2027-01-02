#!/usr/bin/env python3
"""Claim verification: value-vs-source (:mod:`scitex_clew._claim._verify`).

``source_keys`` (scitex-writer's shape: RFC 6901 pointer / csv cell) +
tolerance (declared, else implied by the written precision): verification
compares the claimed value with the value read from the source. A lineage
walk that raises is never reported OK.

Real store, real files, no mocks. The chain-error fault is a genuinely
corrupted provenance record written straight into the store.
"""

from __future__ import annotations

import hashlib
import json
import os
import warnings
import wave

import pytest
from scitex_dev.store import ANY_REVISION

import scitex_clew as clew
from scitex_clew._db import get_db
from scitex_clew._tracker import SessionTracker


@pytest.fixture(autouse=True)
def _no_claims_export():
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    yield
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _produce(tmp_path, name, content, sid="S1"):
    script = tmp_path / "make.py"
    script.write_text("# make\n")
    out = tmp_path / name
    out.write_text(content)
    tracker = SessionTracker(sid, script_path=str(script))
    tracker.record_output(out)
    tracker.finalize()
    return out


def _claim(tmp_path, display, source, **kw):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return clew.add_claim(
            str(tmp_path / "paper.tex"),
            "value",
            1,
            display,
            source_file=str(source),
            **kw,
        )


@pytest.fixture
def results_json(tmp_path):
    return _produce(
        tmp_path, "results.json", json.dumps({"test": {"auc": 0.8123, "n": 120}})
    )


@pytest.fixture
def table_csv(tmp_path):
    return _produce(
        tmp_path,
        "table.csv",
        "subject,metric,value\nS01,auc,0.91\nS02,auc,0.85\n",
        sid="S2",
    )




def test_verify_all_persists_statuses_in_the_same_transaction(tmp_path, results_json):
    # Arrange
    import psycopg

    for claim_id in ("first", "second"):
        _claim(
            tmp_path,
            "0.81",
            results_json,
            claim_id=claim_id,
            source_keys={".": "/test/auc"},
        )

    # Act
    clew.verify_all_claims()
    with psycopg.connect(os.environ["SCITEX_STORE_DSN"]) as conn:
        rows = conn.execute(
            "SELECT status, xmin::text FROM claims_rows ORDER BY claim_id"
        ).fetchall()

    # Assert
    assert (tuple(status for status, _ in rows), len({xid for _, xid in rows})) == (
        ("verified", "verified"),
        1,
    )


def _verify_one():
    return clew.verify_claim("replace-me")


def _verify_all():
    return clew.verify_all_claims()


def _wait_for_claim_write(connection, future):
    """Wait for the verifier to reach the oplog write boundary."""
    from time import monotonic, sleep

    deadline = monotonic() + 10
    while monotonic() < deadline:
        waiting = connection.execute(
            "SELECT 1 FROM pg_locks WHERE relation = 'claims_oplog'::regclass "
            "AND NOT granted"
        ).fetchone()
        if waiting:
            return
        if future.done():
            future.result()
            break
        sleep(0.01)
    raise RuntimeError("verification did not reach the locked claim write")


@pytest.mark.parametrize("verify", [_verify_one, _verify_all])
def test_verification_does_not_mark_a_concurrent_replacement(
    tmp_path, results_json, verify
):
    # Arrange
    from concurrent.futures import ThreadPoolExecutor

    from scitex_clew._claim._store import _open_store, open_shared_claims_store

    selector = {".": "/test/auc"}
    key = {"claim_id": "replace-me"}
    _claim(tmp_path, "0.81", results_json, **key, source_keys=selector)

    # Act
    with ThreadPoolExecutor(max_workers=1) as pool, open_shared_claims_store():
        store = _open_store()
        original = store.get(key).values["registered_at"]
        with store.batch() as raw:
            connection = raw._connection
            connection.execute("LOCK TABLE claims_oplog IN SHARE ROW EXCLUSIVE MODE")
            connection.execute("LOCK TABLE claims_oplog IN ROW EXCLUSIVE MODE")
            verification = pool.submit(verify)
            _wait_for_claim_write(connection, verification)
            _claim(tmp_path, "0.99", results_json, **key, source_keys=selector)
            # Simulate two registrations with the same local timestamp.
            store.put({**key, "registered_at": original}, expected_revision=ANY_REVISION)
        verification.result(timeout=10)
        replacement = store.get(key).values

    # Assert
    assert (
        replacement["claim_value"], replacement["status"], replacement["verified_at"]
    ) == ("0.99", "registered", None)


class TestValueCheck:
    def test_precision_implied_tolerance_passes(self, tmp_path, results_json):
        # Arrange — 0.81 written to 2 places -> ±0.005 covers 0.8123
        _claim(tmp_path, "0.81", results_json, source_keys={".": "/test/auc"})
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.exit_name == "OK"

    def test_value_outside_implied_tolerance_is_value_mismatch(
        self, tmp_path, results_json
    ):
        # Arrange
        _claim(tmp_path, "0.91", results_json, source_keys={".": "/test/auc"})
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert (result.exit_name, result.exit_code) == ("VALUE_MISMATCH", 21)

    def test_structured_value_fields_are_each_checked(self, tmp_path, results_json):
        # Arrange
        _claim(
            tmp_path,
            "AUC 0.81 (n=120)",
            results_json,
            value={"auc": 0.81, "n": 121},
            source_keys={"auc": {"pointer": "/test/auc"}, "n": "/test/n"},
            tolerance={"abs_tol": 0.01},
        )
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.exit_name == "VALUE_MISMATCH"

    def test_csv_row_selected_by_column_values(self, tmp_path, table_csv):
        # Arrange
        _claim(
            tmp_path,
            "0.91",
            table_csv,
            source_keys={".": {"row": {"subject": "S01"}, "column": "value"}},
        )
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.exit_name == "OK"

    def test_csv_row_index_mismatch(self, tmp_path, table_csv):
        # Arrange
        _claim(tmp_path, "0.91", table_csv, source_keys={".": {"row": 1, "column": 2}})
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.exit_name == "VALUE_MISMATCH"

    def test_unresolvable_pointer_is_verify_error(self, tmp_path, results_json):
        # Arrange
        _claim(tmp_path, "0.81", results_json, source_keys={".": "/test/nope"})
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.exit_name == "VERIFY_ERROR"



class TestChainErrorIsNeverOk:
    @staticmethod
    def _corrupt(path):
        get_db()._file_hashes.put(
            {
                "session_id": "S1",
                "file_path": str(path.resolve()),
                "role": "output",
                "derived_from": "{not json",
            },
            expected_revision=ANY_REVISION,
        )

    def test_corrupted_lineage_record_is_verify_error(self, tmp_path, results_json):
        # Arrange — a real corrupted provenance row: undecodable derived_from
        _claim(tmp_path, "x", results_json)
        self._corrupt(results_json)
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert (result.exit_name, result.verified) == ("VERIFY_ERROR", 0)

    def test_chain_error_is_reported_in_details(self, tmp_path, results_json):
        # Arrange
        claim = _claim(tmp_path, "x", results_json)
        self._corrupt(results_json)
        # Act
        result = clew.verify_claim(claim.claim_id)
        # Assert
        assert result["chain_status"] == "error"


# EOF


@pytest.fixture
def located_claim(tmp_path):
    manuscript = tmp_path / "report.txt"
    manuscript.write_text("Evidence is referenced here.", encoding="utf-8")
    image = tmp_path / "scan.pgm"
    image.write_bytes(b"P2\n2 2\n255\n255 0 255 255\n")
    audio = tmp_path / "sample.wav"
    with wave.open(str(audio), "wb") as stream:
        stream.setparams((1, 1, 8000, 0, "NONE", "not compressed"))
        stream.writeframes(bytes([128]) * 8000)
    refs = [
        {
            "artifact": {"path": "scan.pgm"},
            "selector": {
                "kind": "spatial",
                "bbox": [0, 0, 1, 1],
                "origin": "top-left",
                "unit": "pixel",
            },
        },
        {
            "artifact": {"path": "sample.wav"},
            "selector": {"kind": "temporal", "start": 0, "end": 0.5, "unit": "second"},
        },
    ]
    claim = clew.add_claim(
        manuscript.name,
        "text",
        claim_id="located",
        source_references=refs,
        project_root=tmp_path,
    )
    yield claim, image, audio


def test_located_artifacts_round_trip_through_claim_store(tmp_path, located_claim):
    # Arrange
    claim, image, audio = located_claim
    expected = [
        {
            "artifact": {
                "path": p.name,
                "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            },
            "selector": ref["selector"],
            "status": "verified",
        }
        for p, ref in zip((image, audio), claim.source_references)
    ]
    # Act
    result = clew.verify_claim(claim.claim_id, project_root=tmp_path)
    # Assert
    assert result["source_references"] == expected


def test_changed_reference_fails_claim_verification(tmp_path, located_claim):
    # Arrange
    _, image, _ = located_claim
    image.write_bytes(b"P2\n2 2\n255\n0 0 255 255\n")
    # Act
    result = clew.verify_all_claims(project_root=tmp_path).to_dict()
    # Assert
    assert result["claims"][0]["outcome"] == "HASH_MISMATCH"


def test_missing_reference_fails_claim_verification(tmp_path, located_claim):
    # Arrange
    _, _, audio = located_claim
    audio.unlink()
    # Act
    result = clew.verify_all_claims(project_root=tmp_path).to_dict()
    # Assert
    assert result["claims"][0]["outcome"] == "SOURCE_MISSING"


def test_reference_hashes_do_not_establish_claim_value(tmp_path, located_claim):
    # Arrange
    claim, _, _ = located_claim
    # Act
    result = clew.verify_claim(claim.claim_id, project_root=tmp_path)
    # Assert
    assert result["source_verified"] is False
