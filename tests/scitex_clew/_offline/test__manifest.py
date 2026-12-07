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


SIDECAR = "pac_db,sidecar,data/pac/summary.json-wal,0,1764550000," + "e3" * 32
COUNTS = (
    "files_csv: files.csv\ncounts:\n"
    "  - {role_kind: pac_db/output, n: 1}\n  - {role_kind: pac_db/sidecar, n: 1}\n"
)


class TestClusterShape:
    """The shape a cluster job writes: sidecars, a counts block, missing inputs."""

    def test_sidecar_rows_are_counted_as_non_provenance(self, project):
        # Arrange
        s = make_manifest(project, rows_extra=(SIDECAR,), n_outputs=1)
        # Act
        run = read_offline_manifest(s.manifest)
        # Assert
        assert run.non_provenance == {"pac_db/sidecar": 1}

    def test_sidecar_rows_are_not_recorded_as_outputs(self, project):
        # Arrange
        s = make_manifest(project, rows_extra=(SIDECAR,), n_outputs=1)
        # Act
        run = read_offline_manifest(s.manifest)
        # Assert
        assert len(run.outputs) == 1

    def test_counts_block_matching_the_list_is_accepted(self, project):
        # Arrange
        s = make_manifest(
            project,
            rows_extra=(SIDECAR,),
            n_outputs=1,
            header_edits={"files_csv: files.csv\n": COUNTS},
        )
        # Act
        run = read_offline_manifest(s.manifest)
        # Assert
        assert run.session_id.startswith("offline-")

    def test_counts_block_disagreeing_with_the_list_is_refused(self, project):
        # Arrange
        edits = {
            "files_csv: files.csv\n": COUNTS.replace("sidecar, n: 1", "sidecar, n: 9")
        }
        s = make_manifest(
            project, rows_extra=(SIDECAR,), n_outputs=1, header_edits=edits
        )
        # Act
        # Assert
        with pytest.raises(OfflineManifestError, match="pac_db/sidecar=9"):
            read_offline_manifest(s.manifest)

    def test_legacy_count_is_a_warning_when_a_counts_block_exists(self, project):
        # Arrange
        s = make_manifest(
            project,
            rows_extra=(SIDECAR,),
            n_outputs=7,
            header_edits={"files_csv: files.csv\n": COUNTS},
        )
        # Act
        warnings = read_offline_manifest(s.manifest).warnings
        # Assert
        assert any("legacy field" in w for w in warnings)

    def test_legacy_role_count_includes_sidecars(self, project):
        # Arrange: n_pac_db counts the db files AND their sidecars
        edits = {"files_csv: files.csv\n": "files_csv: files.csv\nn_pac_db: 2\n"}
        s = make_manifest(
            project, rows_extra=(SIDECAR,), n_outputs=1, header_edits=edits
        )
        # Act
        run = read_offline_manifest(s.manifest)
        # Assert
        assert run.counts()["pac_db"] == 1

    def test_missing_inputs_file_is_stated_in_the_reason(self, project):
        # Arrange
        s = make_manifest(project)
        (s.manifest.parent / "missing_inputs.txt").write_text(
            "missing: data/seizures/all.csv\n"
        )
        # Act
        reason = read_offline_manifest(s.manifest).exception_reason()
        # Assert
        assert "absent when recorded: data/seizures/all.csv" in reason

    def test_yaml_timestamps_are_kept_as_text(self, project):
        # Arrange
        edits = {
            "status: completed": "status: completed\ncreated_utc: 2026-12-07T00:45:36Z"
        }
        s = make_manifest(project, header_edits=edits)
        # Act
        header = read_offline_manifest(s.manifest).header
        # Assert
        assert isinstance(header["created_utc"], str)


# EOF
