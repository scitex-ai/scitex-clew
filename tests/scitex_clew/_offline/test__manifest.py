#!/usr/bin/env python3
"""Offline-run manifests: reading and checking manifest.yaml + files.csv (no store).

Real store, real files, synthetic data, no mocks. Scenario builders live in
``tests/scitex_clew/_offline/conftest.py``.
"""

from __future__ import annotations

import pytest
from scitex_clew._offline import OfflineManifestError, read_offline_manifest

from .conftest import make_manifest



class TestReadManifest:
    def test_cluster_shaped_manifest_counts_config_as_input(self, scenario):
        # Arrange
        manifest = scenario.manifest
        # Act
        run = read_offline_manifest(manifest)
        # Assert
        assert run.counts()["input"] == 2

    def test_session_id_is_derived_from_the_step(self, scenario):
        # Arrange
        manifest = scenario.manifest
        # Act
        run = read_offline_manifest(manifest)
        # Assert
        assert run.session_id.startswith("offline-calc_pac_around_seizures-")

    def test_directory_argument_finds_the_manifest(self, scenario):
        # Arrange
        expected = read_offline_manifest(scenario.manifest).digest
        # Act
        digest = read_offline_manifest(scenario.manifest.parent).digest
        # Assert
        assert digest == expected

    def test_stated_count_mismatch_is_refused(self, project):
        # Arrange
        s = make_manifest(project, n_outputs=17648)
        # Act
        # Assert
        with pytest.raises(OfflineManifestError, match="n_outputs=17648"):
            read_offline_manifest(s.manifest)

    def test_missing_reason_is_refused(self, project):
        # Arrange
        s = make_manifest(project, header_edits={"reason:": "why:"})
        # Act
        # Assert
        with pytest.raises(OfflineManifestError, match="'reason' is required"):
            read_offline_manifest(s.manifest)

    def test_strictness_other_than_exception_is_refused(self, project):
        # Arrange
        edits = {"strictness: exception": "strictness: verified"}
        s = make_manifest(project, header_edits=edits)
        # Act
        # Assert
        with pytest.raises(OfflineManifestError, match="strictness"):
            read_offline_manifest(s.manifest)

    def test_malformed_sha256_is_refused(self, project):
        # Arrange
        s = make_manifest(project, rows_extra=("x,output,data/x.bin,3,,nothex",))
        # Act
        # Assert
        with pytest.raises(OfflineManifestError, match="64 hex"):
            read_offline_manifest(s.manifest)

    def test_dirty_script_is_stated_in_the_reason(self, project):
        # Arrange
        edits = {"script_dirty: false": "script_dirty: true"}
        s = make_manifest(project, header_edits=edits)
        # Act
        reason = read_offline_manifest(s.manifest).exception_reason()
        # Assert
        assert "uncommitted changes" in reason

    def test_size_only_input_is_stated_in_the_reason(self, project):
        # Arrange
        s = make_manifest(project, raw_hash=False)
        # Act
        reason = read_offline_manifest(s.manifest).exception_reason()
        # Assert
        assert "1 input(s) identified by size only" in reason

    def test_unhashed_output_warns_it_cannot_link(self, project):
        # Arrange
        s = make_manifest(project, rows_extra=("pac_db,output,data/pac/x.db,10,,",))
        # Act
        warnings = read_offline_manifest(s.manifest).warnings
        # Assert
        assert any("cannot be linked" in w for w in warnings)


# EOF
