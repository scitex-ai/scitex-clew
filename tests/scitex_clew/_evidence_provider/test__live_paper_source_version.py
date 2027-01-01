#!/usr/bin/env python3
"""A Live Paper bundle names the commit its sources were at (real git, no mocks)."""

from __future__ import annotations

import json
import warnings

import pytest

import scitex_clew as clew
from tests.scitex_clew._git._repo import commit, configure_origin, git, make_repo, plain_project


def _paper(root):
    pdf = root / "paper" / "manuscript.pdf"
    pdf.parent.mkdir(exist_ok=True)
    pdf.write_bytes(b"%PDF-1.4\n% test manuscript\n")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            "paper/abstract.tex",
            "value",
            1,
            "2",
            claim_id="y",
            source_file="data/input.csv",
            project_root=root,
        )
    return pdf


@pytest.fixture
def bundled(tmp_path):
    """(bundle result, source-version.json as written, HEAD)."""
    root = make_repo(tmp_path)
    pdf = _paper(root)
    head = git(root, "rev-parse", "HEAD")
    configure_origin(root, "git@hub.example.org:yw/proj.git", public=True, fetched=head)
    out = tmp_path / "bundle"
    result = clew.export_live_paper_bundle(out, manuscript=pdf, project_root=root)
    written = json.loads((out / "source-version.json").read_text(encoding="utf-8"))
    return result, written, head


def test_bundle_result_returns_the_written_source_version(bundled):
    # Arrange
    result, written, _ = bundled
    # Act
    returned = result["source_version"]
    # Assert
    assert returned == written


def test_source_version_names_the_commit(bundled):
    # Arrange
    _, written, head = bundled
    # Act
    got = (written["schema"], written["commit"], written["short"])
    # Assert
    assert got == ("scitex-clew.source-version", head, head[:7])


def test_source_version_links_the_gitea_history(bundled):
    # Arrange
    _, written, head = bundled
    # Act
    url = written["history_url"]
    # Assert
    assert url == f"https://hub.example.org/yw/proj/commits/commit/{head}"


def test_source_version_summary_reads_in_japanese(bundled):
    # Arrange
    _, written, head = bundled
    date = written["committed_at"][:10]
    # Act
    summary = written["summary"]["ja"]
    # Assert
    assert summary.startswith(f"この記事は {date} 版（コミット {head[:7]}、") and summary.endswith(
        "の資料から作成"
    )


def test_source_version_carries_no_host_path(bundled):
    # Arrange
    _, written, _ = bundled
    # Act
    keys = set(written)
    # Assert
    assert "root" not in keys


def test_uncommitted_source_is_named_with_explicit_url(tmp_path):
    # Arrange
    root = make_repo(tmp_path)
    pdf = _paper(root)
    (root / "data" / "input.csv").write_text("x,y\n1,3\n")
    # Act
    version = clew.export_live_paper_bundle(
        tmp_path / "bundle",
        manuscript=pdf,
        project_root=root,
        repository_url="https://hub.example.org/yw/proj",
    )["source_version"]
    # Assert
    assert (
        version["uncommitted_sources"],
        version["summary"]["ja"].endswith("（未コミットの変更を含む）"),
    ) == (["data/input.csv"], True)


def test_a_change_outside_the_claim_sources_is_not_put_on_them(tmp_path):
    # Arrange
    root = make_repo(tmp_path)
    pdf = _paper(root)
    commit(root, "built paper", "paper/manuscript.pdf")
    pdf.write_bytes(b"%PDF-1.4\n% compiled again\n")
    # Act
    version = clew.export_live_paper_bundle(
        tmp_path / "bundle", manuscript=pdf, project_root=root
    )["source_version"]
    # Assert
    assert (
        version["dirty"],
        version["uncommitted_sources"],
        "数値の元資料はコミットのまま" in version["summary"]["ja"],
    ) == (True, [], True)


def test_claims_json_carries_claim_git_without_root(tmp_path):
    # Arrange
    root = make_repo(tmp_path)
    (root / "paper").mkdir()
    (root / "paper" / "abstract.tex").write_text("y = 2\n")
    commit(root, "paper", "paper/abstract.tex")
    pdf = _paper(root)
    out = tmp_path / "bundle"
    # Act
    clew.export_live_paper_bundle(out, manuscript=pdf, project_root=root)
    claims = json.loads((out / "claims.json").read_text(encoding="utf-8"))["claims"]
    entry = next(c for c in claims if c["claim_id"] == "y")
    # Assert
    assert (entry["git"]["files"]["data/input.csv"]["state"], "root" in entry["git"]) == (
        "clean",
        False,
    )


def test_project_outside_git_gets_no_source_version(tmp_path):
    # Arrange
    root = plain_project(tmp_path)
    pdf = root / "paper" / "manuscript.pdf"
    pdf.parent.mkdir()
    pdf.write_bytes(b"%PDF-1.4\n")
    out = tmp_path / "bundle"
    # Act
    result = clew.export_live_paper_bundle(out, manuscript=pdf, project_root=root, claims=False)
    # Assert
    assert (result["source_version"], (out / "source-version.json").exists()) == (None, False)
