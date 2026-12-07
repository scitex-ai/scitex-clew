#!/usr/bin/env python3
"""The remote-side manifest writer, round-tripped through ingest and verify.

Real store, real files, synthetic data, no mocks. Scenario builders live in
``tests/scitex_clew/_offline/conftest.py``.
"""

from __future__ import annotations

import json

import pytest
import scitex_clew as clew
from scitex_clew._offline import read_offline_manifest, write_offline_manifest

from .conftest import register_claim, write_file



class TestWriteThenIngest:
    @pytest.fixture
    def written(self, project):
        write_file(project / "data/raw/s1.bin", "abc")
        script = write_file(project / "scripts/job.py", "# job\n")
        out = write_file(
            project / "data/out/agg.json", json.dumps({"effect": {"d": 0.81}})
        )
        manifest = write_offline_manifest(
            project / "run_manifest",
            step="aggregate",
            reason="computed on another host",
            inputs={"raw": [project / "data/raw"]},
            outputs={"agg": [out]},
            script=script,
            project_root=project,
            hash_inputs=False,
        )
        return manifest, out

    def test_writer_stores_project_relative_paths(self, written):
        # Arrange
        manifest, _ = written
        # Act
        run = read_offline_manifest(manifest)
        # Assert
        assert [f.path for f in run.files] == ["data/raw/s1.bin", "data/out/agg.json"]

    def test_writer_without_input_hashing_records_size_only(self, written):
        # Arrange
        manifest, _ = written
        # Act
        run = read_offline_manifest(manifest)
        # Assert
        assert (run.inputs[0].weak, run.outputs[0].weak) == (True, False)

    def test_written_manifest_ingests_into_an_exception_claim(self, project, written):
        # Arrange
        manifest, out = written
        clew.ingest_offline_run(manifest, project_root=project)
        register_claim(project, out)
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert result.claims[0].status == "exception"


# EOF
