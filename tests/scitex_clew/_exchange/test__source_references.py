"""Opt-in source references in signed, store-free evidence bundles."""

from __future__ import annotations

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
    return root, claim


@pytest.fixture
def reference_bundle(reference_project, signing_key):
    root, _ = reference_project
    path, _ = export_bundle(
        root,
        include_source_references=True,
        signer=load_signer(signing_key),
    )
    return path


def test_default_export_omits_references(reference_project):
    root, _ = reference_project
    path, document = export_bundle(root)

    assert "source_references" not in document["claims"][0]
    assert verify_bundle(path, root)["files"]["checked"] == 0


def test_opt_in_signs_and_verifies_distinct_artifacts_once(
    reference_project, reference_bundle
):
    root, claim = reference_project
    document, _ = load_bundle(reference_bundle)
    report = verify_bundle(reference_bundle, root)

    assert document["claims"][0]["source_references"] == claim.source_references
    assert report["schema_valid"] and report["signature"]["valid"]
    assert report["ok"]
    assert report["files"]["checked"] == report["files"]["matched"] == 2


def test_missing_and_changed_reference_are_detected(
    reference_project, reference_bundle
):
    root, _ = reference_project
    (root / "recording.wav").unlink()
    (root / "image.pgm").write_bytes(b"changed")

    report = verify_bundle(reference_bundle, root)

    assert not report["ok"]
    assert report["signature"]["valid"]
    assert [(item["path"], item["role"]) for item in report["files"]["missing"]] == [
        ("recording.wav", "source_reference")
    ]
    assert [(item["path"], item["role"]) for item in report["files"]["mismatched"]] == [
        ("image.pgm", "source_reference")
    ]


def test_selector_edit_breaks_signature(reference_project, reference_bundle):
    root, _ = reference_project
    document, _ = load_bundle(reference_bundle)
    document["claims"][0]["source_references"][2]["selector"]["end"] = 0.7
    write_bundle(document, reference_bundle)

    report = verify_bundle(reference_bundle, root)

    assert not report["ok"]
    assert report["files"]["matched"] == 2
    assert report["signature"]["valid"] is False


def test_reversed_selector_fails_semantic_validation(
    reference_project, reference_bundle
):
    root, _ = reference_project
    document, _ = load_bundle(reference_bundle)
    del document["signature"]
    document["claims"][0]["source_references"][2]["selector"]["end"] = 0.01
    write_bundle(document, reference_bundle)

    report = verify_bundle(reference_bundle, root)

    assert not report["ok"]
    assert {finding["code"] for finding in report["findings"]} == {
        "source_reference_invalid"
    }


def test_reference_symlink_outside_project_fails(reference_project, reference_bundle):
    root, _ = reference_project
    artifact = root / "image.pgm"
    outside = root.parent / "outside.pgm"
    artifact.rename(outside)
    artifact.symlink_to(outside)

    report = verify_bundle(reference_bundle, root)

    assert not report["ok"]
    assert report["files"]["mismatched"][0]["status"] == "not_portable"
    assert report["files"]["mismatched"][0]["actual"] is None
