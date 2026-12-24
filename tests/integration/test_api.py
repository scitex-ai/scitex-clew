#!/usr/bin/env python3
"""Tests for the minimized clew public API surface."""

import types

import scitex_clew as clew


class TestPublicAPI:
    """Verify __all__ contains the expected public names."""

    def test_all_count_len_clew_all_is_75(self):
        # 26 public names + canonical __version__ string (per PA201).
        # +1 over the previous 26 for ``estimate`` (the Phase 1 pre-flight
        # compute estimate, 2026-06-27). ``EstimateResult`` is intentionally
        # lazy-only (not in __all__), matching the other result dataclasses.
        # +2 for ``remove_claim`` and ``supersede_claim`` (2026-06-30).
        # +4 for the citation gate: ``add_citation`` / ``list_citations`` /
        # ``verify_citations`` / ``verify_all_citations`` (2026-07-01).
        # +1 for ``export_manuscript_claims`` (unified render bridge, 2026-07-02).
        # +7 for the registered-source gate: ``register_source`` /
        # ``unregister_source`` / ``list_sources`` / ``is_grounded`` /
        # ``load_sources_manifest`` / ``resolve_sources_path`` /
        # ``SourcesManifest`` (2026-07-03).
        # +1 for ``export_manuscript_hints`` (manuscript-hints producer,
        # 2026-07-14).
        # +1 for ``is_claim_grounded`` (per-claim grounding verdict for a
        # live inline editor, 2026-07-14). ``GROUNDING_REASONS`` is
        # intentionally lazy-only (not in __all__), matching
        # ``HEAVY_THRESHOLD_SECONDS`` and the other plain-constant exports.
        # +1 for ``recover_journals`` (replay journals of killed runs,
        # 2026-11-18).
        # +2 for ``project_root`` / ``project_root_info`` (chdir-free project
        # scope for tools working inside a project, 2026-11-19).
        # +2 for ``project_store`` / ``store_target`` (an explicit store and
        # scope for a block, for hosts serving many projects, 2026-12-04).
        # +1 for ``export_live_paper_bundle`` (a compiled manuscript and its
        # claims as a Live Paper bundle, 2026-12-06).
        # +2 for ``rebase_store`` / ``recorded_roots`` (recorded lineage that
        # follows a moved project directory, 2026-12-07).
        # +1 for ``export_manuscript_tex`` (Clew writes the manuscript's
        # provenance marks, 2026-12-07).
        # +3 for ``ingest_offline_run`` / ``read_offline_manifest`` /
        # ``write_offline_manifest`` (steps computed where no store was
        # reachable, as exception nodes, 2026-12-07).
        # +1 for ``declare_exception`` (a recorded run declared a step that
        # is not re-run, with a reason, 2026-12-07).
        # +1 for ``declare_withheld`` (an input whose real content stays
        # private, a redacted stand-in published, 2026-12-07).
        # +2 for ``register_citations`` / ``check_citations`` (citations as
        # their own kind of claim, checked against the cited work, 2026-12-07).
        # +2 for ``add_claims`` / ``claims_batch`` (many claims registered
        # with one claims.json rebuild, 2026-12-12).
        # +2 for ``title_similarity`` / ``normalize_title`` (the one
        # citation-title normaliser, shared with scitex-writer, 2026-12-15).
        # +1 for ``adopt_worktree`` (a merged worktree's records adopted
        # into the main checkout's scope, 2026-12-15).
        # +2 for ``git_state`` / ``verify_git`` (git version facts of runs,
        # claims and stamps, 2026-12-17).
        # +2 for ``verify_levels`` / ``claim_level_history`` (verification
        # levels and honest verdicts, 2026-12-17).
        # +2 for ``verdict_of`` / ``write_source_version`` (apps that build
        # their own Live Paper bundles write per-claim verdicts and the
        # source version through the public API, 2026-12-17).
        # +2 for ``confirm_source`` / ``claim_diff`` (a value that comes from
        # another script than before: accept it, or see what differs,
        # 2026-12-24).
        # +1 for ``origin`` (where a number in the text comes from, or "not
        # known", 2026-12-24).
        # +2 for ``sync_claims`` / ``ClaimSpec`` (one registrar's current
        # claim set; claims that left it are withdrawn, 2026-12-24).
        # +1 for ``lint_project`` (the linter over the project, next to the
        # claims, 2026-12-24).
        # Arrange
        # Act
        # Assert
        assert len(clew.__all__) == 79

    def test_all_names_set_clew_all_expected(self):
        # Arrange
        # Act
        expected = {
            "__version__",
            "status",
            "run",
            "chain",
            "prune",
            "dag",
            "rerun",
            "rerun_dag",
            "rerun_claims",
            "list_runs",
            "stats",
            "estimate",
            "add_claim",
            "add_claims",
            "claim_diff",
            "origin",
            "lint_project",
            "confirm_source",
            "claims_batch",
            "list_claims",
            "verify_claim",
            "verify_all_claims",
            "capture_source_references",
            "verify_source_references",
            "export_claims_json",
            "export_manuscript_claims",
            "export_manuscript_tex",
            "export_manuscript_hints",
            "export_live_paper_bundle",
            "register_intermediate",
            "remove_claim",
            "supersede_claim",
            "sync_claims",
            "ClaimSpec",
            "add_citation",
            "list_citations",
            "verify_citations",
            "verify_all_citations",
            "register_source",
            "unregister_source",
            "list_sources",
            "is_grounded",
            "is_claim_grounded",
            "load_sources_manifest",
            "resolve_sources_path",
            "SourcesManifest",
            "stamp",
            "list_stamps",
            "check_stamp",
            "hash_file",
            "hash_directory",
            "mermaid",
            "groupers",
            "init_examples",
            "on_session_start",
            "on_session_close",
            "recover_journals",
            "project_root",
            "project_root_info",
            "rebase_store",
            "recorded_roots",
            "adopt_worktree",
            "register_citations",
            "check_citations",
            "title_similarity",
            "normalize_title",
            "project_store",
            "store_target",
            "declare_exception",
            "declare_withheld",
            "ingest_offline_run",
            "read_offline_manifest",
            "write_offline_manifest",
            "git_state",
            "verify_git",
            "verify_levels",
            "claim_level_history",
            "verdict_of",
            "write_source_version",
        }
        # Assert
        assert set(clew.__all__) == expected

    def test_version_in_all_is_a_string(self):
        # __version__ is the lone non-callable in __all__ — it must be a string.
        # Arrange
        # Act
        version = getattr(clew, "__version__", None)
        # Assert
        assert isinstance(version, str)

    def test_all_non_version_names_are_callable_or_module(self):
        # Modules in __all__ are namespace exports; everything else (besides
        # __version__) must be callable.
        # Arrange
        names = [n for n in clew.__all__ if n != "__version__"]
        # Act
        bad = [
            name
            for name in names
            if not (
                callable(getattr(clew, name))
                or isinstance(getattr(clew, name), types.ModuleType)
            )
        ]
        # Assert
        assert bad == []


class TestBackwardCompat:
    """Old names still accessible as attributes (not in __all__)."""

    def test_verify_run_callable_clew_verify_run(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.verify_run)

    def test_verify_chain_callable_clew_verify_chain(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.verify_chain)

    def test_verify_dag_callable_clew_verify_dag(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.verify_dag)

    def test_verify_by_rerun(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.verify_by_rerun)

    def test_verify_run_from_scratch(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.verify_run_from_scratch)

    def test_get_db_callable_clew_get_db(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.get_db)

    def test_reset_db_callable_clew_reset_db(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.reset_db)

    def test_get_status_callable_clew_get_status(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.get_status)

    def test_get_tracker_callable_clew_get_tracker(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.get_tracker)

    def test_format_status_callable_clew_format_status(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.format_status)

    def test_generate_mermaid_dag(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.generate_mermaid_dag)

    def test_render_dag_callable_clew_render_dag(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.render_dag)

    def test_verification_status_enum(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert hasattr(clew.VerificationStatus, "VERIFIED")

    def test_verification_level_enum_hasattr_clew_verificationlevel_cache(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert hasattr(clew.VerificationLevel, "CACHE")

    def test_verification_level_enum_hasattr_clew_verificationlevel_rerun(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert hasattr(clew.VerificationLevel, "RERUN")

    def test_classes_accessible_clew_verificationdb_is_not_none(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert clew.VerificationDB is not None

    def test_classes_accessible_clew_sessiontracker_is_not_none(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert clew.SessionTracker is not None

    def test_classes_accessible_clew_clewregistry_is_not_none(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert clew.ClewRegistry is not None

    def test_classes_accessible_clew_runverification_is_not_none(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert clew.RunVerification is not None

    def test_classes_accessible_clew_chainverification_is_not_none(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert clew.ChainVerification is not None

    def test_classes_accessible_clew_dagverification_is_not_none(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert clew.DAGVerification is not None

    def test_classes_accessible_clew_fileverification_is_not_none(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert clew.FileVerification is not None

    def test_classes_accessible_clew_claim_is_not_none(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert clew.Claim is not None

    def test_classes_accessible_clew_stamp_is_not_none(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert clew.Stamp is not None

    OLD_NAMES = [
        "verify_run",
        "verify_chain",
        "verify_dag",
        "verify_by_rerun",
        "get_db",
        "reset_db",
        "get_status",
        "get_tracker",
        "format_status",
        "generate_mermaid_dag",
        "render_dag",
        "VerificationDB",
        "SessionTracker",
        "VerificationStatus",
    ]

    def test_old_names_excluded_from_all(self):
        """Old names must not appear in clew.__all__."""
        # Arrange
        leaked = [n for n in self.OLD_NAMES if n in clew.__all__]
        # Act
        # Assert
        assert leaked == []

    def test_old_names_still_accessible(self):
        """Old names must remain accessible as attributes for backward compat."""
        # Arrange
        missing = [n for n in self.OLD_NAMES if not hasattr(clew, n)]
        # Act
        # Assert
        assert missing == []


class TestConvenienceFunctions:
    """Convenience functions delegate to internal implementations."""

    def test_rerun_is_callable(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.rerun)

    def test_mermaid_is_callable(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.mermaid)

    def test_rerun_dag_is_callable(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.rerun_dag)

    def test_rerun_claims_is_callable(self):
        # Arrange
        # Act
        # Assert
        # Arrange
        # Act
        # Assert
        assert callable(clew.rerun_claims)


# EOF
