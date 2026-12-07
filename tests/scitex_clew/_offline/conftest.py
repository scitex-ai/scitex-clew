#!/usr/bin/env python3
"""Fixtures for offline-run tests: a synthetic project and a cluster-shaped manifest.

raw data -> offline step (manifest) -> local session -> claim. Real store,
real files, synthetic data.
"""

from __future__ import annotations

import hashlib
import json
import os
import warnings
from dataclasses import dataclass
from pathlib import Path

import pytest
import scitex_clew as clew
from scitex_clew._tracker import SessionTracker

#: Where the project lived on the (pretend) cluster.
REMOTE_ROOT = "/remote/cluster/project"


@pytest.fixture
def project(tmp_path):
    """A project directory as Clew's project root; env restored afterwards."""
    prev_env = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    (tmp_path / ".git").mkdir()
    try:
        with clew.project_root(tmp_path):
            yield tmp_path
    finally:
        if prev_env is None:
            os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
        else:
            os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev_env


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_file(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


@dataclass
class Scenario:
    root: Path
    manifest: Path
    raw: Path
    script: Path
    output: Path


def make_manifest(
    root: Path,
    *,
    raw_hash: bool = True,
    rows_extra: tuple[str, ...] = (),
    n_outputs: int | None = None,
    header_edits: dict[str, str] | None = None,
) -> Scenario:
    """Write the files and a manifest the way a cluster job writes it by hand.

    The output path is ABSOLUTE under the remote project root (made relative
    on ingest); the raw input's sha256 may be left empty (size only).
    """
    raw = write_file(root / "data/raw/p01.h5", "raw-signal-0123456789")
    script = write_file(root / "scripts/calc_pac.py", "# compute PAC on GPU\n")
    cfg = write_file(root / "config/PAC.yaml", "bands: [theta, gamma]\n")
    out = write_file(
        root / "data/pac/summary.json", json.dumps({"pac": {"mean": 0.42}})
    )
    rows = [
        "role,kind,path,size,mtime,sha256",
        f"raw_ecog_h5,input,data/raw/p01.h5,{raw.stat().st_size},1764547200.0,"
        + (sha256_of(raw) if raw_hash else ""),
        f"pac_db,output,{REMOTE_ROOT}/data/pac/summary.json,{out.stat().st_size},"
        f"2025-12-01T09:00:00+00:00,{sha256_of(out)}",
        *rows_extra,
    ]
    mdir = root / "run_manifest"
    mdir.mkdir(exist_ok=True)
    (mdir / "files.csv").write_text("\n".join(rows) + "\n")
    if n_outputs is None:
        n_outputs = 1 + sum(",output," in r for r in rows_extra)
    text = f"""step: calc_pac_around_seizures
strictness: exception
reason: GPU PAC on the cluster; sessions there cannot reach any store
project_root: {REMOTE_ROOT}
host: login-1
job: "4242"
code:
  script: scripts/calc_pac.py
  script_sha256: {sha256_of(script)}
  script_last_commit: abc1234
  repo_head: def5678
  script_dirty: false
config:
  - path: config/PAC.yaml
    sha256: {sha256_of(cfg)}
n_inputs: 1
n_outputs: {n_outputs}
files_csv: files.csv
status: completed
"""
    for old, new in (header_edits or {}).items():
        text = text.replace(old, new)
    (mdir / "manifest.yaml").write_text(text)
    return Scenario(root, mdir / "manifest.yaml", raw, script, out)


def run_downstream(
    root: Path, consumed: Path, sid: str = "2026Y-12M-07D-10h00m00s_LOCL"
) -> Path:
    """A local tracked session that reads the offline output and writes a result."""
    script = write_file(root / "scripts/stats.py", "# local stats\n")
    result = root / "results/final.json"
    result.parent.mkdir(parents=True, exist_ok=True)
    tracker = SessionTracker(sid, script_path=str(script))
    tracker.record_input(consumed)
    result.write_text(json.dumps({"effect": {"d": 0.81}}))
    tracker.record_output(result)
    tracker.finalize()
    return result


def register_claim(root: Path, source: Path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return clew.add_claim(
            str(root / "paper.tex"),
            "value",
            1,
            "0.81",
            source_file=str(source),
            source_keys={".": "/effect/d"},
        )


@pytest.fixture
def scenario(project) -> Scenario:
    return make_manifest(project)


@pytest.fixture
def ingested(scenario) -> dict:
    """The scenario ingested, with a downstream session and a claim on its result."""
    summary = clew.ingest_offline_run(scenario.manifest, project_root=scenario.root)
    register_claim(scenario.root, run_downstream(scenario.root, scenario.output))
    return summary


# EOF
