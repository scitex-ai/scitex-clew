#!/usr/bin/env python3
"""export_live_paper_bundle carries the compile's claim positions (pdf-anchors.json).

scitex-writer writes ``manuscript.pdf-anchors.json`` beside the compiled PDF;
scitex-live-paper reads the bundle's ``pdf-anchors.json`` to make each
``\\vclaim`` number clickable. Only positions written for exactly the bundled
PDF are carried. Real files; no mocks.
"""

from __future__ import annotations

import hashlib
import json

from click.testing import CliRunner

import scitex_clew as clew
from scitex_clew._cli._main import main


def _project(tmp_path, pdf_bytes=b"%PDF-1.4\n% compiled\n"):
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    (root / "paper").mkdir()
    pdf = root / "paper" / "manuscript.pdf"
    pdf.write_bytes(pdf_bytes)
    return root, pdf


def _anchors(pdf, sha=None):
    sidecar = pdf.with_name(f"{pdf.name}-anchors.json")
    payload = {
        "schema": "scitex-writer.pdf-anchors/v1",
        "pdf": pdf.name,
        "pdf_sha256": sha or hashlib.sha256(pdf.read_bytes()).hexdigest(),
        "anchors": {"max_response": {"page": 1, "bbox": [1, 2, 3, 4]}},
    }
    sidecar.write_text(json.dumps(payload))
    return sidecar


def test_bundle_carries_the_anchors_of_its_pdf(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    sidecar = _anchors(pdf)
    # Act
    clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root, claims=False
    )
    # Assert
    assert (tmp_path / "b" / "pdf-anchors.json").read_bytes() == sidecar.read_bytes()


def test_bundle_reports_that_it_carries_anchors(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _anchors(pdf)
    # Act
    result = clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root, claims=False
    )
    # Assert
    assert result["pdf_anchors"] is True


def test_anchors_of_another_compile_are_left_out(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _anchors(pdf, sha="0" * 64)
    # Act
    clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root, claims=False
    )
    # Assert
    assert not (tmp_path / "b" / "pdf-anchors.json").exists()


def test_symlinked_anchors_are_left_out(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    real = _anchors(pdf)
    moved = tmp_path / "elsewhere.json"
    real.rename(moved)
    real.symlink_to(moved)
    # Act
    clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root, claims=False
    )
    # Assert
    assert not (tmp_path / "b" / "pdf-anchors.json").exists()


def test_bundle_without_anchors_reports_none(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    # Act
    result = clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root, claims=False
    )
    # Assert
    assert result["pdf_anchors"] is False


def test_the_result_names_positions_left_out(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _anchors(pdf, sha="0" * 64)
    # Act
    result = clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root, claims=False
    )
    # Assert
    assert result["sidecars_ignored"] == ["manuscript.pdf-anchors.json"]


def test_nothing_is_named_when_the_positions_fit(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _anchors(pdf)
    # Act
    result = clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root, claims=False
    )
    # Assert
    assert result["sidecars_ignored"] == []


def _cli(root, pdf, out, *flags):
    args = ["export-live-paper", "--manuscript", str(pdf), "--out", str(out)]
    args += ["--project-root", str(root), "--no-claims", *flags]
    return CliRunner().invoke(main, args)


def test_the_command_warns_about_positions_left_out(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _anchors(pdf, sha="0" * 64)
    # Act
    result = _cli(root, pdf, tmp_path / "b")
    # Assert
    assert "[WARN] left out, not written for this PDF: manuscript.pdf-anchors.json" in result.output


def test_strict_fails_on_positions_left_out(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _anchors(pdf, sha="0" * 64)
    # Act
    result = _cli(root, pdf, tmp_path / "b", "--strict")
    # Assert
    assert result.exit_code == 1


# EOF
