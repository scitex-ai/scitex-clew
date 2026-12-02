#!/usr/bin/env python3
"""The default runtime export marks its directory as never-committed state.

Real store, real files; no mocks.
"""

from __future__ import annotations

import json
import warnings

import scitex_clew as clew
from scitex_clew._claim._export import figure_identity


def _register(root):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim("paper.tex", "value", 1, "1", claim_id="x", project_root=root)


def test_default_export_writes_a_star_gitignore_in_runtime(tmp_path):
    # Arrange
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    _register(root)
    # Act
    with clew.project_root(root):
        out = clew.export_claims_json()
    # Assert
    ignore = out.parent / ".gitignore"
    assert (out.parent.name, ignore.read_text()) == ("runtime", "*\n")


def test_existing_runtime_gitignore_is_left_alone(tmp_path):
    # Arrange
    root = tmp_path / "proj"
    runtime = root / ".scitex" / "clew" / "runtime"
    runtime.mkdir(parents=True)
    (root / ".git").mkdir()
    (runtime / ".gitignore").write_text("claims.json\n")
    _register(root)
    # Act
    with clew.project_root(root):
        clew.export_claims_json()
    # Assert
    assert (runtime / ".gitignore").read_text() == "claims.json\n"


def test_explicit_export_path_gets_no_gitignore(tmp_path):
    # Arrange: a caller-chosen location is the caller's to manage
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    _register(root)
    target = tmp_path / "out" / "claims.json"
    # Act
    with clew.project_root(root):
        clew.export_claims_json(path=target)
    # Assert
    assert not (target.parent / ".gitignore").exists()


# ---------------------------------------------------------------------------
# Schema 1.6: a figure claim names its figure file (figure_id / figure_path)
# ---------------------------------------------------------------------------


def _export_one(tmp_path, claim_type, source_name, claim_id="c1"):
    """Register one claim of ``claim_type`` against ``source_name``; export it."""
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    if source_name is not None:
        source = root / source_name
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(b"\x89PNG\r\n\x1a\n" if source.suffix == ".png" else b"{}")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            "paper.tex",
            claim_type,
            claim_id=claim_id,
            source_file=source_name,
            project_root=root,
        )
    with clew.project_root(root):
        out = clew.export_claims_json(path=tmp_path / "claims.json", read_only=False)
    (claim,) = json.loads(out.read_text())["claims"]
    return claim


def test_figure_claim_exports_figure_id_as_the_file_stem(tmp_path):
    # Arrange
    claim_type, source = "figure", "data/figures/fig1_mnist.png"
    # Act
    claim = _export_one(tmp_path, claim_type, source)
    # Assert
    assert claim["figure_id"] == "fig1_mnist"


def test_figure_claim_exports_figure_path_project_relative(tmp_path):
    # Arrange
    claim_type, source = "figure", "data/figures/fig1_mnist.png"
    # Act
    claim = _export_one(tmp_path, claim_type, source)
    # Assert
    assert claim["figure_path"] == "data/figures/fig1_mnist.png"


def test_figure_path_equals_the_exported_source_file(tmp_path):
    # Arrange
    claim_type, source = "figure", "results/panel_b.svg"
    # Act
    claim = _export_one(tmp_path, claim_type, source)
    # Assert
    assert claim["figure_path"] == claim["source_file"]


def test_value_claim_carries_no_figure_fields(tmp_path):
    # Arrange
    claim_type, source = "value", "results/metrics.json"
    # Act
    claim = _export_one(tmp_path, claim_type, source)
    # Assert
    assert {"figure_id", "figure_path"}.isdisjoint(claim)


def test_figure_claim_without_source_file_carries_no_figure_fields(tmp_path):
    # Arrange
    claim_type, source = "figure", None
    # Act
    claim = _export_one(tmp_path, claim_type, source)
    # Assert
    assert {"figure_id", "figure_path"}.isdisjoint(claim)


def test_export_schema_version_is_1_6(tmp_path):
    # Arrange
    _export_one(tmp_path, "figure", "fig.png")
    # Act
    version = json.loads((tmp_path / "claims.json").read_text())["schema_version"]
    # Assert
    assert version == "1.6"


def test_figure_identity_ignores_non_figure_types():
    # Arrange
    claim_type, source = "value", "data/figures/fig1.png"
    # Act
    fields = figure_identity(claim_type, source)
    # Assert
    assert fields == {}


def test_figure_identity_handles_windows_separators():
    # Arrange
    claim_type, source = "figure", "C:\\paper\\figs\\fig2_roc.pdf"
    # Act
    fields = figure_identity(claim_type, source)
    # Assert
    assert fields["figure_id"] == "fig2_roc"


# EOF
