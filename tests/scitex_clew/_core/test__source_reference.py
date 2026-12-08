"""Unit tests for portable spatial and temporal source references."""

from __future__ import annotations

import hashlib
import json

import pytest

from scitex_clew._core._source_reference import (
    capture_source_references,
    normalize_source_reference,
    verify_source_references,
)

SPATIAL = {
    "kind": "spatial",
    "bbox": [0, 4, 640, 480],
    "unit": "pixel",
    "origin": "top-left",
}
TEMPORAL = {"kind": "temporal", "start": 0.1, "end": 2.5, "unit": "second"}


def _reference(path, selector=None, digest=None):
    artifact = {"path": path}
    if digest is not None:
        artifact["sha256"] = digest
    return {"artifact": artifact, "selector": SPATIAL if selector is None else selector}


def test_capture_round_trips_through_json_with_full_digests(tmp_path):
    # Arrange
    image = tmp_path / "画像.png"
    image.write_bytes(b"selector validation does not decode the referenced image")
    audio = tmp_path / "clip.wav"
    audio.write_bytes(b"or decode the referenced audio")

    # Act
    captured = capture_source_references(
        [_reference(image.name), _reference(audio.name, TEMPORAL)], tmp_path
    )

    # Assert
    assert json.loads(json.dumps(captured, allow_nan=False)) == [
        _reference(image.name, SPATIAL, hashlib.sha256(image.read_bytes()).hexdigest()),
        _reference(
            audio.name, TEMPORAL, hashlib.sha256(audio.read_bytes()).hexdigest()
        ),
    ]


def test_capture_accepts_a_matching_supplied_digest_in_uppercase(tmp_path):
    # Arrange
    content = b"captured bytes"
    (tmp_path / "sample.pdf").write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()
    page = {
        "kind": "spatial",
        "bbox": [0, 4.5, 38.5, 47],
        "unit": "point",
        "origin": "bottom-left",
        "page": 1,
    }

    # Act
    captured = capture_source_references(
        [_reference("sample.pdf", page, digest.upper())], tmp_path
    )

    # Assert
    assert captured == [_reference("sample.pdf", page, digest)]


def test_capture_rejects_a_stale_supplied_digest(tmp_path):
    # Arrange
    (tmp_path / "sample.pdf").write_bytes(b"different bytes")

    # Act
    # Assert
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        capture_source_references([_reference("sample.pdf", digest="0" * 64)], tmp_path)


def test_verify_reports_missing_mismatched_and_verified_artifacts_in_order(tmp_path):
    # Arrange
    paths = [tmp_path / name for name in ("one.png", "two.png", "three.wav")]
    for path in paths:
        path.write_bytes(path.name.encode())
    captured = capture_source_references(
        [
            _reference(paths[0].name),
            _reference(paths[1].name),
            _reference(paths[2].name, TEMPORAL),
        ],
        tmp_path,
    )
    paths[0].unlink()
    paths[1].write_bytes(b"replacement")

    # Act
    verified = verify_source_references(captured, tmp_path, hash_cache={})

    # Assert
    assert verified == [
        {**original, "status": status}
        for original, status in zip(
            captured, ("missing", "mismatch", "verified"), strict=True
        )
    ]


@pytest.mark.parametrize(
    "path",
    [
        "",
        "/absolute.png",
        "a/../file",
        "./file",
        "a//file",
        "dir/",
        "C:/file",
        "a\\file",
        "NUL.png",
        "foo./bar",
    ],
)
def test_normalize_rejects_nonportable_artifact_paths(path):
    # Arrange
    reference = _reference(path, digest="0" * 64)
    # Act
    # Assert
    with pytest.raises(ValueError, match="portable project-relative"):
        normalize_source_reference(reference)


@pytest.mark.parametrize("digest", ["0" * 32, "z" * 64, "0" * 65, "0" * 64 + "\n"])
def test_normalize_rejects_truncated_or_malformed_digests(digest):
    # Arrange
    reference = _reference("sample.pdf", digest=digest)
    # Act
    # Assert
    with pytest.raises(ValueError, match="64-character"):
        normalize_source_reference(reference)


@pytest.mark.parametrize(
    "selector",
    [
        {**SPATIAL, "bbox": [1, 0, 1, 2]},
        {**SPATIAL, "bbox": [0, True, 1, 2]},
        {**SPATIAL, "bbox": [0, 0, float("nan"), 2]},
        {**SPATIAL, "bbox": [0, 0, 1]},
        {**SPATIAL, "bbox": [-1, 0, 1, 2]},
        {**SPATIAL, "origin": "center"},
        {**SPATIAL, "unit": "percent"},
        {**SPATIAL, "page": 0},
        {**SPATIAL, "page": True},
        {**SPATIAL, "page": 1.0},
        {**TEMPORAL, "end": float("inf")},
        {**TEMPORAL, "start": -0.1},
        {**TEMPORAL, "start": 2.5},
        {**TEMPORAL, "start": "0.1"},
        {**TEMPORAL, "unit": "millisecond"},
        {**TEMPORAL, "page": 1},
        {"kind": "unknown"},
    ],
)
def test_normalize_rejects_invalid_spatial_and_temporal_selectors(selector):
    # Arrange
    reference = _reference("sample.pdf", selector, "0" * 64)
    # Act
    # Assert
    with pytest.raises(ValueError):
        normalize_source_reference(reference)


@pytest.mark.parametrize(
    "action", [capture_source_references, verify_source_references]
)
def test_source_reference_rejects_symlinks_that_escape_the_root(tmp_path, action):
    # Arrange
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "file.png").write_bytes(b"outside the project")
    project = tmp_path / "project"
    project.mkdir()
    (project / "link").symlink_to(outside, target_is_directory=True)

    # Act
    # Assert
    with pytest.raises(ValueError, match="outside the project root"):
        action([_reference("link/file.png", digest="0" * 64)], project)


def test_verify_refuses_a_missing_stored_hash(tmp_path):
    # Arrange
    reference = _reference("sample.pdf")
    # Act
    # Assert
    with pytest.raises(ValueError, match="source artifact"):
        verify_source_references([reference], tmp_path)


def test_capture_rejects_a_directory_as_an_artifact(tmp_path):
    # Arrange
    (tmp_path / "folder").mkdir()

    # Act
    # Assert
    with pytest.raises(ValueError, match="regular file"):
        capture_source_references([_reference("folder")], tmp_path)
