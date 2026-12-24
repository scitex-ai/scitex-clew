#!/usr/bin/env python3
"""The supplementary PDF of a Live Paper bundle.

scitex-live-paper (0.5.48 and later) reads an OPTIONAL supplement from the
bundle, under scitex-writer's own file names:

* ``supplementary.pdf`` -- the compiled supplementary material (the reader
  then shows a Main / Supplementary switch and scans both for coverage);
* ``supplementary.pdf-anchors.json`` -- where each claim is printed in it
  (a claim's place there becomes its ``supplementary_anchor``);
* ``supplementary.pdf-citation-verification.json`` -- the verdict of each
  reference it cites.

Each sidecar is bound to the supplement's bytes by ``pdf_sha256``, so only
one written for exactly the bundled PDF is carried. The claims themselves are
the project's registered claims in ``claims.json`` (one list for both PDFs);
the sidecars only say where they are printed.

A scitex-writer project keeps the compiled supplement at
``<writer>/02_supplementary/supplementary.pdf`` beside
``<writer>/01_manuscript/manuscript.pdf`` (:func:`find_supplementary`).
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

__all__ = [
    "SUPPLEMENTARY_FILE",
    "find_supplementary",
    "place_supplementary",
    "resolve_supplementary",
    "write_supplementary_citations",
]

#: The supplement's file name in a bundle (scitex-writer's name, read by
#: scitex-live-paper as ``bundle.SUPPLEMENTARY_FILENAME``).
SUPPLEMENTARY_FILE = "supplementary.pdf"
#: scitex-writer's sidecar suffix -> the mapping it must carry.
_SIDECARS = {"-anchors.json": "anchors", "-citation-verification.json": "citations"}
#: scitex-writer's layout: compiled document directories under the project.
_WRITER_MANUSCRIPT_DIR = "01_manuscript"
_WRITER_SUPPLEMENTARY = Path("02_supplementary") / SUPPLEMENTARY_FILE


def find_supplementary(manuscript: Path) -> Path | None:
    """The compiled supplement of a scitex-writer project, else ``None``.

    ``<writer>/01_manuscript/<name>.pdf`` -> ``<writer>/02_supplementary/
    supplementary.pdf`` when that is a regular file. A manuscript outside
    that layout (or a ``.tex`` one) has no supplement found for it.
    """
    if manuscript.suffix.lower() != ".pdf":
        return None
    if manuscript.parent.name != _WRITER_MANUSCRIPT_DIR:
        return None
    candidate = manuscript.parent.parent / _WRITER_SUPPLEMENTARY
    if candidate.is_file():
        return candidate
    return None


def resolve_supplementary(
    supplementary: str | Path | bool | None, manuscript: Path
) -> Path | None:
    """The supplement to bundle: given, found beside the manuscript, or none.

    ``None`` (the default) finds a scitex-writer project's supplement;
    ``False`` bundles none; a path names one (it must be an existing
    ``.pdf``). A ``.tex`` manuscript never gets a supplement: the reader
    shows the supplement beside a PDF manuscript only.
    """
    if supplementary is False:
        return None
    if supplementary is None or supplementary is True:
        return find_supplementary(manuscript)
    path = Path(supplementary)
    if path.suffix.lower() != ".pdf":
        raise ValueError(f"supplementary must be a .pdf: {path.name}")
    if not path.is_file():
        raise FileNotFoundError(f"supplementary not found: {path}")
    if manuscript.suffix.lower() != ".pdf":
        return None
    return path


def place_supplementary(staging: Path, source: Path) -> dict:
    """Copy the supplement and the sidecars written for exactly its bytes."""
    target = staging / SUPPLEMENTARY_FILE
    shutil.copyfile(source, target)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    placed = {
        suffix: _place_sidecar(staging, source, suffix, digest) for suffix in _SIDECARS
    }
    return {
        "supplementary": SUPPLEMENTARY_FILE,
        "supplementary_anchors": placed["-anchors.json"],
        "supplementary_citation_verification": placed["-citation-verification.json"],
    }


def _place_sidecar(staging: Path, source: Path, suffix: str, digest: str) -> bool:
    sidecar = source.with_name(f"{source.name}{suffix}")
    if sidecar.is_symlink() or not sidecar.is_file():
        return False
    try:
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(payload, dict) or not isinstance(
        payload.get(_SIDECARS[suffix]), dict
    ):
        return False
    if payload.get("pdf_sha256") != digest:
        return False
    shutil.copyfile(sidecar, staging / f"{SUPPLEMENTARY_FILE}{suffix}")
    return True


def write_supplementary_citations(staging: Path, citations: list) -> bool:
    """Rewrite the supplement's verdicts from the bundle's citation claims.

    The compile's sidecar names the references the supplement cites; each of
    them that has a citation claim takes the claim's verdict, so the
    Citations tab and the supplement's marks agree (as the manuscript's do,
    see :mod:`._live_paper_citations`). References without a claim keep the
    compile's verdict; references the supplement does not cite are not added.
    Returns False when there is no carried sidecar or no matching claim.
    """
    from ._live_paper_citations import citation_verification

    path = staging / f"{SUPPLEMENTARY_FILE}-citation-verification.json"
    if not path.is_file() or not citations:
        return False
    payload = json.loads(path.read_text(encoding="utf-8"))
    cited = payload.get("citations") or {}
    derived = citation_verification(citations, payload.get("pdf_sha256", ""))
    matched = {
        key: derived["citations"][key] for key in cited if key in derived["citations"]
    }
    if not matched:
        return False
    rewritten = {
        **derived,
        "pdf": SUPPLEMENTARY_FILE,
        "citations": dict(sorted({**cited, **matched}.items())),
    }
    path.write_text(
        json.dumps(rewritten, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return True


# EOF
