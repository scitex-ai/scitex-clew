"""Store-free verification of a REAL signed bundle, and detection of tampering.

Tampering is done for real on a private copy of the project (``project_copy``):
a data file is edited, the bundle text is edited, the signature is replaced.
No mocks.
"""

from __future__ import annotations

import base64
import json
import wave

import pytest

from scitex_clew import add_claim
from scitex_clew._exchange import (
    export_bundle,
    load_bundle,
    load_signer,
    verify_bundle,
    write_bundle,
)

BUNDLE = ".scitex/clew/evidence-bundle.json"


def _codes(result: dict) -> set[str]:
    return {f["code"] for f in result["findings"]}


def test_untouched_project_verifies(signed_bundle, bundle_project):
    # Arrange
    root = bundle_project
    # Act
    result = verify_bundle(signed_bundle, root)
    # Assert
    assert (result["ok"], result["findings"]) == (True, [])


def test_signature_is_reported_valid(signed_bundle, bundle_project):
    # Arrange
    root = bundle_project
    # Act
    result = verify_bundle(signed_bundle, root)
    # Assert
    assert (result["signed"], result["signature"]["valid"]) == (True, True)


def test_changed_input_file_is_a_hash_mismatch(project_copy):
    # Arrange
    (project_copy / "data" / "in.csv").write_text("x\n1\n2\n4\n")
    # Act
    result = verify_bundle(project_copy / BUNDLE, project_copy)
    # Assert
    assert [m["path"] for m in result["files"]["mismatched"]] == ["data/in.csv"]


def test_changed_script_is_a_hash_mismatch(project_copy):
    # Arrange
    script = project_copy / "scripts" / "stats.py"
    script.write_text(script.read_text() + "\n# edited\n")
    # Act
    result = verify_bundle(project_copy / BUNDLE, project_copy)
    # Assert
    assert [m["path"] for m in result["files"]["mismatched"]] == ["scripts/stats.py"]


def test_missing_output_is_reported_not_raised(project_copy):
    # Arrange
    (project_copy / "scripts" / "report_out" / "summary.json").unlink()
    # Act
    result = verify_bundle(project_copy / BUNDLE, project_copy)
    # Assert
    assert [m["path"] for m in result["files"]["missing"]] == [
        "scripts/report_out/summary.json"
    ]


def test_missing_output_fails_verification(project_copy):
    # Arrange
    (project_copy / "scripts" / "report_out" / "summary.json").unlink()
    # Act
    result = verify_bundle(project_copy / BUNDLE, project_copy)
    # Assert
    assert result["ok"] is False


def test_allow_missing_turns_missing_files_into_warnings(project_copy):
    # Arrange
    (project_copy / "scripts" / "report_out" / "summary.json").unlink()
    # Act
    result = verify_bundle(project_copy / BUNDLE, project_copy, allow_missing=True)
    # Assert
    assert result["ok"] is True


def test_edited_bundle_breaks_its_signature(project_copy):
    # Arrange
    path = project_copy / BUNDLE
    doc = json.loads(path.read_text())
    doc["claims"][0]["stated_value"] = 999
    path.write_text(json.dumps(doc))
    # Act
    result = verify_bundle(path, project_copy)
    # Assert
    assert _codes(result) == {"signature_invalid"}


def test_replaced_signature_value_is_invalid(project_copy):
    # Arrange
    path = project_copy / BUNDLE
    doc = json.loads(path.read_text())
    doc["signature"]["value"] = base64.b64encode(b"\0" * 64).decode()
    path.write_text(json.dumps(doc))
    # Act
    result = verify_bundle(path, project_copy)
    # Assert
    assert result["signature"]["valid"] is False


def test_unsigned_bundle_says_signed_false(project_copy):
    # Arrange
    path = project_copy / BUNDLE
    doc = json.loads(path.read_text())
    del doc["signature"]
    path.write_text(json.dumps(doc))
    # Act
    result = verify_bundle(path, project_copy)
    # Assert
    assert (result["ok"], result["signed"]) == (True, False)


def test_unexpected_signing_key_fails(signed_bundle, bundle_project):
    # Arrange
    other = "0123456789abcdef"
    # Act
    result = verify_bundle(signed_bundle, bundle_project, expected_key_id=other)
    # Assert
    assert _codes(result) == {"signature_invalid"}


def test_schema_violation_is_a_finding(project_copy):
    # Arrange
    path = project_copy / BUNDLE
    doc = json.loads(path.read_text())
    doc["runs"][0]["inputs"] = {"/etc/passwd": "0" * 64}
    del doc["signature"]
    path.write_text(json.dumps(doc))
    # Act
    result = verify_bundle(path, project_copy)
    # Assert
    assert "schema_invalid" in _codes(result)


def test_unreadable_bundle_is_a_finding_not_a_crash(tmp_path):
    # Arrange
    path = tmp_path / "bundle.json"
    path.write_text("{not json")
    # Act
    result = verify_bundle(path, tmp_path)
    # Assert
    assert _codes(result) == {"unreadable"}


# EOF


@pytest.fixture
def reference_project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / ".git").mkdir()
    (root / "paper.txt").write_text("Example photograph and recording.\n")
    (root / "image.pgm").write_bytes(b"P5\n2 2\n255\n" + bytes(4))
    with wave.open(str(root / "recording.wav"), "wb") as audio:
        audio.setparams((1, 1, 8_000, 0, "NONE", "not compressed"))
        audio.writeframes(bytes(8_000))

    claim = add_claim(
        "paper.txt",
        "text",
        line_number=1,
        claim_value="Example photograph and recording.",
        claim_id="selected-sources",
        project_root=root,
        source_references=[
            {
                "artifact": {"path": "image.pgm"},
                "selector": {
                    "kind": "spatial",
                    "bbox": [x, 0, x + 1, 1],
                    "unit": "pixel",
                    "origin": "top-left",
                },
            }
            for x in (0, 1)
        ]
        + [
            {
                "artifact": {"path": "recording.wav"},
                "selector": {
                    "kind": "temporal",
                    "start": 0.1,
                    "end": 0.5,
                    "unit": "second",
                },
            }
        ],
    )
    yield root, claim


@pytest.fixture
def reference_bundle(reference_project, signing_key):
    root, _ = reference_project
    path, _ = export_bundle(
        root,
        include_source_references=True,
        signer=load_signer(signing_key),
    )
    yield path


def test_default_export_omits_references(reference_project):
    # Arrange
    root, _ = reference_project
    path, document = export_bundle(root)
    # Act
    report = verify_bundle(path, root)
    # Assert
    assert (
        "source_references" in document["claims"][0],
        report["files"]["checked"],
    ) == (False, 0)


def test_opt_in_signs_and_verifies_distinct_artifacts_once(
    reference_project, reference_bundle
):
    # Arrange
    root, claim = reference_project
    document, _ = load_bundle(reference_bundle)
    # Act
    report = verify_bundle(reference_bundle, root)
    # Assert
    assert (
        document["claims"][0]["source_references"],
        report["schema_valid"],
        report["signature"]["valid"],
        report["ok"],
        report["files"]["checked"],
        report["files"]["matched"],
    ) == (claim.source_references, True, True, True, 2, 2)


def test_missing_and_changed_reference_are_detected(
    reference_project, reference_bundle
):
    # Arrange
    root, _ = reference_project
    (root / "recording.wav").unlink()
    (root / "image.pgm").write_bytes(b"changed")
    # Act
    report = verify_bundle(reference_bundle, root)
    # Assert
    assert (
        report["ok"],
        report["signature"]["valid"],
        [(item["path"], item["role"]) for item in report["files"]["missing"]],
        [(item["path"], item["role"]) for item in report["files"]["mismatched"]],
    ) == (
        False,
        True,
        [("recording.wav", "source_reference")],
        [("image.pgm", "source_reference")],
    )


def test_selector_edit_breaks_signature(reference_project, reference_bundle):
    # Arrange
    root, _ = reference_project
    document, _ = load_bundle(reference_bundle)
    document["claims"][0]["source_references"][2]["selector"]["end"] = 0.7
    write_bundle(document, reference_bundle)
    # Act
    report = verify_bundle(reference_bundle, root)
    # Assert
    assert (report["ok"], report["files"]["matched"], report["signature"]["valid"]) == (
        False,
        2,
        False,
    )


def test_reversed_selector_fails_semantic_validation(
    reference_project, reference_bundle
):
    # Arrange
    root, _ = reference_project
    document, _ = load_bundle(reference_bundle)
    del document["signature"]
    document["claims"][0]["source_references"][2]["selector"]["end"] = 0.01
    write_bundle(document, reference_bundle)
    # Act
    report = verify_bundle(reference_bundle, root)
    # Assert
    assert (report["ok"], {finding["code"] for finding in report["findings"]}) == (
        False,
        {"source_reference_invalid"},
    )


def test_reference_symlink_outside_project_fails(reference_project, reference_bundle):
    # Arrange
    root, _ = reference_project
    artifact = root / "image.pgm"
    outside = root.parent / "outside.pgm"
    artifact.rename(outside)
    artifact.symlink_to(outside)
    # Act
    report = verify_bundle(reference_bundle, root)
    # Assert
    item = report["files"]["mismatched"][0]
    assert (report["ok"], item["status"], item["actual"]) == (
        False,
        "not_portable",
        None,
    )
