#!/usr/bin/env python3
"""export_live_paper_bundle: a compiled manuscript + the store -> a Live Paper bundle.

Real store, real files; no mocks.
"""

from __future__ import annotations

import json
import warnings

import pytest
from click.testing import CliRunner

import scitex_clew as clew
from scitex_clew._cli._main import main as cli_main


def _project(tmp_path):
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    (root / "paper").mkdir()
    pdf = root / "paper" / "manuscript.pdf"
    pdf.write_bytes(b"%PDF-1.4\n% test manuscript\n")
    return root, pdf


def _register_value(root):
    data = root / "data" / "sample.csv"
    data.parent.mkdir(parents=True, exist_ok=True)
    data.write_text("dose_mg,response\n0,0.8\n7,7.9\n")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            "paper/abstract.tex",
            "value",
            1,
            "7.9",
            claim_id="max_response",
            source_file="data/sample.csv",
            project_root=root,
        )


def _register_figure(root, metadata=None):
    figure = root / "figures" / "sample_plot.png"
    figure.parent.mkdir(parents=True, exist_ok=True)
    figure.write_bytes(b"\x89PNG\r\n\x1a\n")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            "paper/results.tex",
            "figure",
            claim_id="sample_plot",
            source_file="figures/sample_plot.png",
            metadata=metadata,
            project_root=root,
        )


def test_bundle_carries_a_copy_of_the_manuscript(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    # Act
    clew.export_live_paper_bundle(tmp_path / "b", manuscript=pdf, project_root=root)
    # Assert
    assert (tmp_path / "b" / "manuscript.pdf").read_bytes() == pdf.read_bytes()


def test_bundle_claims_json_lists_the_registered_claim(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _register_value(root)
    # Act
    clew.export_live_paper_bundle(tmp_path / "b", manuscript=pdf, project_root=root)
    # Assert
    claims = json.loads((tmp_path / "b" / "claims.json").read_text())["claims"]
    assert [c["claim_id"] for c in claims] == ["max_response"]


def test_bundle_claim_source_is_project_relative(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _register_value(root)
    # Act
    clew.export_live_paper_bundle(tmp_path / "b", manuscript=pdf, project_root=root)
    # Assert
    (claim,) = json.loads((tmp_path / "b" / "claims.json").read_text())["claims"]
    assert claim["source_file"] == "data/sample.csv"


def test_bundle_evidence_report_covers_each_claim(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _register_value(root)
    # Act
    clew.export_live_paper_bundle(tmp_path / "b", manuscript=pdf, project_root=root)
    # Assert
    report = json.loads((tmp_path / "b" / "evidence-report.json").read_text())
    assert [c["claim_id"] for c in report["claims"]] == ["max_response"]


def _change_reference_artifact(artifact, change):
    if change == "replace":
        artifact.write_bytes(b"changed fixture")
        return
    artifact.unlink()
    if change == "directory":
        artifact.mkdir()


@pytest.mark.parametrize(
    ("change", "outcome"),
    [
        ("remove", "SOURCE_MISSING"),
        ("replace", "HASH_MISMATCH"),
        ("directory", "VERIFY_ERROR"),
    ],
)
def test_bundle_reports_reference_failures_without_private_metadata(
    tmp_path, change, outcome
):
    # Arrange
    root, pdf = _project(tmp_path)
    artifact = root / "private-recording.wav"
    artifact.write_bytes(b"synthetic fixture")
    claim = clew.add_claim(
        "paper/abstract.tex",
        "text",
        claim_id="transcript",
        project_root=root,
        source_references=[
            {
                "artifact": {"path": artifact.name},
                "selector": {
                    "kind": "temporal",
                    "start": 37.625,
                    "end": 38.75,
                    "unit": "second",
                },
            }
        ],
    )
    digest = claim.source_references[0]["artifact"]["sha256"]
    _change_reference_artifact(artifact, change)
    target = tmp_path / "b"
    # Act
    clew.export_live_paper_bundle(target, manuscript=pdf, project_root=root)
    # Assert
    claims_json = (target / "claims.json").read_text(encoding="utf-8")
    evidence_json = (target / "evidence-report.json").read_text(encoding="utf-8")
    combined_json = claims_json + evidence_json
    status = json.loads(evidence_json)["claims"][0]["provider_status"]["name"]
    private_values = ("source_references", artifact.name, digest, "37.625")
    assert (status, [value for value in private_values if value in combined_json]) == (
        outcome,
        [],
    )


def test_bundle_places_figure_claim_source_under_figz(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _register_figure(root)
    # Act
    result = clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root
    )
    # Assert
    assert result["figures"] == ["sample_plot.png"]


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("figures/plot.recipe.yaml", "figures/plot.recipe.yaml"),
        ("figures/shortcut.recipe.yaml", None),
        ("../external.recipe.yaml", None),
        ("figures/missing.recipe.yaml", None),
    ],
)
def test_bundle_exports_only_in_project_working_figure_recipes(
    tmp_path, location, expected
):
    # Arrange
    root, pdf = _project(tmp_path)
    _register_figure(root, metadata={"recipe_path": location})
    (root / "figures/plot.recipe.yaml").write_text("figrecipe: '1.0'\n")
    external = tmp_path / "external.recipe.yaml"
    external.write_text("figrecipe: '1.0'\n")
    (root / "figures/shortcut.recipe.yaml").symlink_to(external)
    target = tmp_path / "bundle"
    # Act
    clew.export_live_paper_bundle(target, manuscript=pdf, project_root=root)
    # Assert
    (claim,) = json.loads((target / "claims.json").read_text())["claims"]
    assert claim.get("recipe_path") == expected


def _register_figure_with_media_copy(root):
    """A figure saved by its script, plus the manuscript's renamed copy.

    The way scitex-writer lays a project out: the script writes
    ``scripts/plot_out/fig_concept.png`` (the file the claim is registered
    against), and the manuscript embeds a copy under another name,
    ``paper/figures/01_concept.png``.
    """
    figure = root / "scripts" / "plot_out" / "fig_concept.png"
    figure.parent.mkdir(parents=True, exist_ok=True)
    figure.write_bytes(b"\x89PNG\r\n\x1a\n source figure")
    media = root / "paper" / "figures" / "01_concept.png"
    media.parent.mkdir(parents=True, exist_ok=True)
    media.write_bytes(figure.read_bytes())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            "paper/results.tex",
            "figure",
            claim_id="fig_01_concept",
            source_file="scripts/plot_out/fig_concept.png",
            project_root=root,
        )
    return figure


def test_claims_json_figure_id_is_the_source_file_stem(tmp_path):
    # Arrange: the source and the manuscript copy have different file names
    root, pdf = _project(tmp_path)
    _register_figure_with_media_copy(root)
    # Act
    clew.export_live_paper_bundle(tmp_path / "b", manuscript=pdf, project_root=root)
    # Assert
    claims = json.loads((tmp_path / "b" / "claims.json").read_text())["claims"]
    assert [c["figure_id"] for c in claims if c.get("figure_id")] == ["fig_concept"]


def test_every_figure_id_in_claims_json_has_a_figz_blob(tmp_path):
    # Arrange: the source and the manuscript copy have different file names
    root, pdf = _project(tmp_path)
    _register_figure_with_media_copy(root)
    # Act
    clew.export_live_paper_bundle(tmp_path / "b", manuscript=pdf, project_root=root)
    # Assert
    claims = json.loads((tmp_path / "b" / "claims.json").read_text())["claims"]
    blobs = {p.stem for p in (tmp_path / "b" / "figz").iterdir()}
    assert {c["figure_id"] for c in claims if c.get("figure_id")} <= blobs


def test_figz_blob_holds_the_bytes_of_the_file_the_claim_verifies(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    source = _register_figure_with_media_copy(root)
    # Act
    clew.export_live_paper_bundle(tmp_path / "b", manuscript=pdf, project_root=root)
    # Assert
    blob = tmp_path / "b" / "figz" / "fig_concept.png"
    assert blob.read_bytes() == source.read_bytes()


def test_figz_never_carries_the_manuscript_media_copy_name(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _register_figure_with_media_copy(root)
    # Act
    result = clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root
    )
    # Assert
    assert result["figures"] == ["fig_concept.png"]


def test_bundle_reports_a_figure_claim_left_without_a_blob(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _register_figure_with_media_copy(root).unlink()
    # Act
    result = clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root
    )
    # Assert
    assert result["figures_missing"] == ["fig_01_concept"]


def test_bundle_with_every_figure_placed_reports_none_missing(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _register_figure_with_media_copy(root)
    # Act
    result = clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root
    )
    # Assert
    assert result["figures_missing"] == []


def test_bundle_skips_a_symlinked_figure_source(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _register_figure(root)
    figure = root / "figures" / "sample_plot.png"
    outside = tmp_path / "outside.png"
    outside.write_bytes(figure.read_bytes())
    figure.unlink()
    figure.symlink_to(outside)
    # Act
    result = clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root
    )
    # Assert
    assert result["figures"] == []


def _register_jpeg_figure_with_media_copy(root, suffix=".jpg"):
    """A composed figure saved as JPEG, plus the manuscript's renamed copy."""
    figure = root / "scripts" / "plot_out" / f"fig_running_example{suffix}"
    figure.parent.mkdir(parents=True, exist_ok=True)
    figure.write_bytes(b"\xff\xd8\xff\xe0 source figure")
    media = root / "paper" / "jpg_for_compilation" / f"01_running_example{suffix}"
    media.parent.mkdir(parents=True, exist_ok=True)
    media.write_bytes(figure.read_bytes())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            "paper/results.tex",
            "figure",
            claim_id="01_running_example",
            source_file=figure.relative_to(root).as_posix(),
            project_root=root,
        )
    return figure


@pytest.mark.parametrize("suffix", [".jpg", ".jpeg"])
def test_jpeg_figure_claim_gets_its_source_bytes_as_its_blob(tmp_path, suffix):
    # Arrange: source and manuscript copy differ in name; the figure is a JPEG
    root, pdf = _project(tmp_path)
    source = _register_jpeg_figure_with_media_copy(root, suffix)
    # Act
    clew.export_live_paper_bundle(tmp_path / "b", manuscript=pdf, project_root=root)
    # Assert
    claims = json.loads((tmp_path / "b" / "claims.json").read_text())["claims"]
    (figure_id,) = [c["figure_id"] for c in claims if c.get("figure_id")]
    blob = tmp_path / "b" / "figz" / f"{figure_id}{suffix}"
    assert blob.read_bytes() == source.read_bytes()


def test_jpeg_figure_claim_is_not_reported_missing(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _register_jpeg_figure_with_media_copy(root)
    # Act
    result = clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root
    )
    # Assert
    assert result["figures_missing"] == []


def test_figure_in_a_format_no_reader_shows_is_reported_missing(tmp_path):
    # Arrange: a TIFF source; a reader would show "Figure unavailable"
    root, pdf = _project(tmp_path)
    _register_jpeg_figure_with_media_copy(root, ".tif")
    # Act
    result = clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root
    )
    # Assert
    assert (result["figures"], result["figures_missing"]) == (
        [],
        ["01_running_example"],
    )


def test_bundle_with_no_claims_reports_zero(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    # Act
    result = clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root
    )
    # Assert
    assert (result["claims"], result["claims_store"]) == (0, "available")


def test_no_store_bundle_says_the_store_is_unavailable(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _register_value(root)  # in the store, but claims=False must not read it
    # Act
    clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root, claims=False
    )
    # Assert
    payload = json.loads((tmp_path / "b" / "claims.json").read_text())
    assert (payload["claims"], payload["claims_store"]) == ([], "unavailable")


def test_no_store_bundle_writes_no_evidence_report(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    # Act
    clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=pdf, project_root=root, claims=False
    )
    # Assert
    assert not (tmp_path / "b" / "evidence-report.json").exists()


def test_rebuild_replaces_the_previous_bundle_whole(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    out = tmp_path / "b"
    clew.export_live_paper_bundle(out, manuscript=pdf, project_root=root)
    (out / "stale.txt").write_text("old")
    # Act
    clew.export_live_paper_bundle(out, manuscript=pdf, project_root=root)
    # Assert
    assert not (out / "stale.txt").exists()


def test_rebuild_leaves_no_staging_directories(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    out = tmp_path / "bundles" / "b"
    clew.export_live_paper_bundle(out, manuscript=pdf, project_root=root)
    # Act
    clew.export_live_paper_bundle(out, manuscript=pdf, project_root=root)
    # Assert
    assert [p.name for p in out.parent.iterdir()] == ["b"]


def test_tex_manuscript_is_carried_as_manuscript_tex(tmp_path):
    # Arrange
    root, _ = _project(tmp_path)
    tex = root / "paper" / "main.tex"
    tex.write_text("\\documentclass{article}\n")
    # Act
    result = clew.export_live_paper_bundle(
        tmp_path / "b", manuscript=tex, project_root=root, claims=False
    )
    # Assert
    assert result["manuscript"] == "manuscript.tex"


def _refusal(out, manuscript, root):
    """The exception export_live_paper_bundle raised, or None."""
    try:
        clew.export_live_paper_bundle(out, manuscript=manuscript, project_root=root)
    except (ValueError, FileNotFoundError) as exc:
        return exc
    return None


def test_unsupported_manuscript_format_is_refused(tmp_path):
    # Arrange
    root, _ = _project(tmp_path)
    docx = root / "paper" / "main.docx"
    docx.write_bytes(b"PK")
    # Act
    refusal = _refusal(tmp_path / "b", docx, root)
    # Assert
    assert "manuscript must be one of" in str(refusal)


def test_missing_manuscript_is_refused(tmp_path):
    # Arrange
    root, _ = _project(tmp_path)
    absent = root / "paper" / "absent.pdf"
    # Act
    refusal = _refusal(tmp_path / "b", absent, root)
    # Assert
    assert isinstance(refusal, FileNotFoundError)


def test_symlinked_bundle_directory_is_refused(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "b").symlink_to(real)
    # Act
    refusal = _refusal(tmp_path / "b", pdf, root)
    # Assert
    assert "symbolic link" in str(refusal)


def test_cli_writes_the_bundle_and_reports_json(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _register_value(root)
    args = [
        "export-live-paper",
        "--manuscript", str(pdf),
        "--out", str(tmp_path / "b"),
        "--project-root", str(root),
        "--json",
    ]  # fmt: skip
    # Act
    result = CliRunner().invoke(cli_main, args)
    # Assert
    assert json.loads(result.output)["claims"] == 1, result.output


def _strict_args(tmp_path, pdf, root):
    return [
        "export-live-paper",
        "--manuscript", str(pdf),
        "--out", str(tmp_path / "b"),
        "--project-root", str(root),
        "--strict",
    ]  # fmt: skip


def test_cli_strict_fails_when_a_figure_claim_has_no_blob(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _register_figure_with_media_copy(root).unlink()
    # Act
    result = CliRunner().invoke(cli_main, _strict_args(tmp_path, pdf, root))
    # Assert
    assert result.exit_code == 1, result.output


def test_cli_strict_passes_when_every_figure_claim_has_its_blob(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    _register_figure_with_media_copy(root)
    # Act
    result = CliRunner().invoke(cli_main, _strict_args(tmp_path, pdf, root))
    # Assert
    assert result.exit_code == 0, result.output


def test_cli_dry_run_writes_nothing(tmp_path):
    # Arrange
    root, pdf = _project(tmp_path)
    args = [
        "export-live-paper",
        "--manuscript", str(pdf),
        "--out", str(tmp_path / "b"),
        "--project-root", str(root),
        "--dry-run",
    ]  # fmt: skip
    # Act
    CliRunner().invoke(cli_main, args)
    # Assert
    assert not (tmp_path / "b").exists()


# EOF
