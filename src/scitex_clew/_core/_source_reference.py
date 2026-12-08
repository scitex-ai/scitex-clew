"""Capture and verify typed sub-file references without decoding media.

A verified reference has valid selector syntax and matching artifact bytes.
Media bounds and the claim's meaning require separate validation.
"""

from __future__ import annotations

import math
import re
import stat
from pathlib import Path

from .._hash import hash_file

__all__ = [
    "capture_source_references",
    "normalize_source_reference",
    "verify_source_references",
]

_SHA256 = re.compile(r"[0-9a-fA-F]{64}")
_UNPORTABLE_PATH_CHARS = re.compile(r'[<>:"\\|?*\x00-\x1f\ud800-\udfff]')
_WINDOWS_DEVICE_NAMES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{prefix}{number}" for prefix in ("COM", "LPT") for number in "123456789¹²³"
}


def _check_fields(
    value: object, required: set[str], allowed: set[str], name: str
) -> None:
    if not isinstance(value, dict) or not required <= value.keys() <= allowed:
        raise ValueError(f"Invalid fields for {name}.")


def _normalize_path(path: object) -> str:
    message = "Artifact path must be a portable project-relative POSIX path."
    if not isinstance(path, str) or _UNPORTABLE_PATH_CHARS.search(path):
        raise ValueError(message)
    for part in path.split("/"):
        device_name = part.split(".", 1)[0].rstrip().upper()
        if (
            not part
            or part.endswith((".", " "))
            or device_name in _WINDOWS_DEVICE_NAMES
        ):
            raise ValueError(message)
    return path


def _nonnegative(value: object) -> bool:
    if type(value) is int:
        return value >= 0
    return type(value) is float and math.isfinite(value) and value >= 0


def _normalize_selector(selector: object) -> dict:
    if not isinstance(selector, dict):
        raise ValueError("Selector must be a spatial or temporal object.")  # noqa: TRY004

    kind = selector.get("kind")
    if kind == "spatial":
        required = {"kind", "bbox", "unit", "origin"}
        _check_fields(selector, required, required | {"page"}, "spatial selector")
        bbox = selector["bbox"]
        if (
            not isinstance(bbox, list)
            or len(bbox) != 4
            or not all(map(_nonnegative, bbox))
        ):
            raise ValueError(
                "Spatial bbox must have four finite, nonnegative coordinates."
            )
        x0, y0, x1, y1 = bbox
        if x0 >= x1 or y0 >= y1:
            raise ValueError("Spatial bbox must satisfy x0 < x1 and y0 < y1.")
        if selector["unit"] not in ("pixel", "point"):
            raise ValueError("Spatial unit must be 'pixel' or 'point'.")
        if selector["origin"] not in ("top-left", "bottom-left"):
            raise ValueError("Spatial origin must be 'top-left' or 'bottom-left'.")
        if "page" in selector and (
            type(selector["page"]) is not int or selector["page"] < 1
        ):
            raise ValueError("Spatial page must be a positive one-based integer.")
        return {**selector, "bbox": list(bbox)}

    if kind == "temporal":
        fields = {"kind", "start", "end", "unit"}
        _check_fields(selector, fields, fields, "temporal selector")
        start, end = selector["start"], selector["end"]
        if not _nonnegative(start) or not _nonnegative(end) or start >= end:
            raise ValueError("Temporal range must satisfy finite 0 <= start < end.")
        if selector["unit"] != "second":
            raise ValueError("Temporal unit must be 'second'.")
        return dict(selector)

    raise ValueError("Selector kind must be 'spatial' or 'temporal'.")


def normalize_source_reference(reference: dict, *, require_hash: bool = True) -> dict:
    """Return a fresh validated wire-format reference.

    Spatial rectangles use corner pairs and an explicit origin and unit.
    Temporal intervals are half-open, with offsets in seconds. An optional
    spatial page number is one-based. A supplied SHA-256 is always checked for
    full length and normalized to lowercase, even when it is optional.
    """
    fields = {"artifact", "selector"}
    _check_fields(reference, fields, fields, "source reference")
    artifact = reference["artifact"]
    required = {"path", "sha256"} if require_hash else {"path"}
    _check_fields(artifact, required, {"path", "sha256"}, "source artifact")
    normalized_artifact = {"path": _normalize_path(artifact["path"])}
    if "sha256" in artifact:
        digest = artifact["sha256"]
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            raise ValueError(
                "Artifact SHA-256 must be a 64-character hexadecimal digest."
            )
        normalized_artifact["sha256"] = digest.lower()
    return {
        "artifact": normalized_artifact,
        "selector": _normalize_selector(reference["selector"]),
    }


def _resolve_references(
    references: list[dict], root: str | Path, *, require_hash: bool
) -> list[tuple[dict, Path]]:
    if not isinstance(references, list):
        raise ValueError("Source references must be a list.")  # noqa: TRY004
    project = Path(root).resolve(strict=True)
    if not project.is_dir():
        raise ValueError("Source reference root must be a directory.")
    resolved = []
    for item in references:
        reference = normalize_source_reference(item, require_hash=require_hash)
        relative = reference["artifact"]["path"]
        try:
            target = (project / relative).resolve()
        except RuntimeError as exc:
            raise ValueError(
                f"Source artifact symlink cannot be resolved: {relative!r}"
            ) from exc
        if not target.is_relative_to(project):
            raise ValueError(
                f"Source artifact resolves outside the project root: {relative!r}"
            )
        resolved.append((reference, target))
    return resolved


def _artifact_hash(target: Path, hash_cache: dict[str, str] | None) -> str:
    if not stat.S_ISREG(target.stat().st_mode):
        raise ValueError(f"Source artifact must be a regular file: {target.name!r}")
    return hash_file(target, hash_cache=hash_cache)


def capture_source_references(references: list[dict], root: str | Path) -> list[dict]:
    """Hash each referenced file and reject a supplied digest if it differs."""
    captured = []
    hash_cache: dict[str, str] = {}
    for reference, target in _resolve_references(references, root, require_hash=False):
        artifact = reference["artifact"]
        digest = _artifact_hash(target, hash_cache)
        if "sha256" in artifact and artifact["sha256"] != digest:
            raise ValueError(
                f"SHA-256 mismatch for source artifact {artifact['path']!r}."
            )
        artifact["sha256"] = digest
        captured.append(reference)
    return captured


def verify_source_references(
    references: list[dict],
    root: str | Path,
    *,
    hash_cache: dict[str, str] | None = None,
) -> list[dict]:
    """Check stored reference hashes, returning verified, missing, or mismatch.

    Malformed references, paths outside the root, and unsupported file types
    raise. A hash cache, if supplied, is scoped to the current verification pass.
    """
    results = []
    if hash_cache is None:
        hash_cache = {}
    for reference, target in _resolve_references(references, root, require_hash=True):
        try:
            digest = _artifact_hash(target, hash_cache)
        except (FileNotFoundError, NotADirectoryError):
            status = "missing"
        else:
            status = (
                "verified" if digest == reference["artifact"]["sha256"] else "mismatch"
            )
        results.append({**reference, "status": status})
    return results
