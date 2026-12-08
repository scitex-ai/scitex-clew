"""Claim-store round trips and real artifact changes for located evidence."""

from __future__ import annotations

import hashlib
import wave

import pytest

from scitex_clew import add_claim, verify_all_claims, verify_claim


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
    claim = add_claim(
        manuscript.name,
        "text",
        claim_id="located",
        source_references=refs,
        project_root=tmp_path,
    )
    return claim, image, audio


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
    result = verify_claim(claim.claim_id, project_root=tmp_path)
    # Assert
    assert result["source_references"] == expected


def test_changed_reference_fails_claim_verification(tmp_path, located_claim):
    # Arrange
    _, image, _ = located_claim
    image.write_bytes(b"P2\n2 2\n255\n0 0 255 255\n")
    # Act
    result = verify_all_claims(project_root=tmp_path).to_dict()
    # Assert
    assert result["claims"][0]["outcome"] == "HASH_MISMATCH"


def test_missing_reference_fails_claim_verification(tmp_path, located_claim):
    # Arrange
    _, _, audio = located_claim
    audio.unlink()
    # Act
    result = verify_all_claims(project_root=tmp_path).to_dict()
    # Assert
    assert result["claims"][0]["outcome"] == "SOURCE_MISSING"


def test_reference_hashes_do_not_establish_claim_value(tmp_path, located_claim):
    # Arrange
    claim, _, _ = located_claim
    # Act
    result = verify_claim(claim.claim_id, project_root=tmp_path)
    # Assert
    assert result["source_verified"] is False
