#!/usr/bin/env python3
"""A Live Paper bundle names the commit its sources were at (real git, no mocks)."""

from __future__ import annotations

import json
import warnings

import scitex_clew as clew

from ._repo import commit, git, make_repo


def _paper(root):
    pdf = root / "paper" / "manuscript.pdf"
    pdf.parent.mkdir()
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


def test_bundle_writes_source_version_with_history_link(tmp_path):
    root = make_repo(tmp_path)
    git(root, "remote", "add", "origin", "git@hub.example.org:yw/proj.git")
    pdf = _paper(root)
    head = git(root, "rev-parse", "HEAD")
    out = tmp_path / "bundle"
    result = clew.export_live_paper_bundle(out, manuscript=pdf, project_root=root)
    version = json.loads((out / "source-version.json").read_text(encoding="utf-8"))
    assert result["source_version"] == version
    assert version["schema"] == "scitex-clew.source-version"
    assert version["commit"] == head and version["short"] == head[:7]
    assert version["history_url"] == f"https://hub.example.org/yw/proj/commits/commit/{head}"
    assert version["uncommitted_sources"] == []
    date = version["committed_at"][:10]
    assert version["summary"]["ja"].startswith(f"この記事は {date} 版（コミット {head[:7]}、")
    assert version["summary"]["ja"].endswith("の資料から作成")
    assert "root" not in version


def test_explicit_repository_url_and_uncommitted_source(tmp_path):
    root = make_repo(tmp_path)
    pdf = _paper(root)
    (root / "data" / "input.csv").write_text("x,y\n1,3\n")
    head = git(root, "rev-parse", "HEAD")
    result = clew.export_live_paper_bundle(
        tmp_path / "bundle",
        manuscript=pdf,
        project_root=root,
        repository_url="https://hub.example.org/yw/proj",
    )
    version = result["source_version"]
    assert version["commit_url"] == f"https://hub.example.org/yw/proj/commit/{head}"
    assert version["dirty"] is True
    assert version["uncommitted_sources"] == ["data/input.csv"]
    assert version["summary"]["ja"].endswith("（未コミットの変更を含む）")


def test_claims_json_carries_claim_git_without_host_paths(tmp_path):
    root = make_repo(tmp_path)
    (root / "paper").mkdir()
    (root / "paper" / "abstract.tex").write_text("y = 2\n")
    commit(root, "paper", "paper/abstract.tex")
    pdf = root / "paper" / "manuscript.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            "paper/abstract.tex", "value", 1, "2", claim_id="y",
            source_file="data/input.csv", project_root=root,
        )
    out = tmp_path / "bundle"
    clew.export_live_paper_bundle(out, manuscript=pdf, project_root=root)
    claims = json.loads((out / "claims.json").read_text(encoding="utf-8"))["claims"]
    entry = next(c for c in claims if c["claim_id"] == "y")
    assert entry["git"]["files"]["data/input.csv"]["state"] == "clean"
    assert "root" not in entry["git"]


def test_no_git_no_source_version(tmp_path):
    root = tmp_path / "plain"
    (root / "paper").mkdir(parents=True)
    (root / "pyproject.toml").write_text("[project]\nname='p'\n")
    pdf = root / "paper" / "manuscript.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    out = tmp_path / "bundle"
    result = clew.export_live_paper_bundle(out, manuscript=pdf, project_root=root, claims=False)
    assert result["source_version"] is None
    assert not (out / "source-version.json").exists()
