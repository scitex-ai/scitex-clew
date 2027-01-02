#!/usr/bin/env python3
"""Unit tests for the fail-loud exit-code core
(:mod:`scitex_clew._cli._exit_codes`).

Covers the pure severity reducer (``worst_code``), the severity-aware
reduction (``classify_exit``), and the layered severity resolver
(``resolve_severity`` — defaults, ``--strict`` promotion, fail-loud on
malformed project config).

Per PA-307 §3: AAA marker comments + one observable assertion per test.
Per PA-306 §3 (no mocks): the severity resolver tests touch real config
files on disk + real ``$SCITEX_DIR`` mutation with explicit undo.
"""

from __future__ import annotations

import os

import pytest
from scitex_clew._cli import _exit_codes as codes

# ---------------------------------------------------------------------------
# Pure severity reducer
# ---------------------------------------------------------------------------


class TestWorstCode:
    def test_empty_is_ok(self):
        # Arrange
        empty = []
        # Act
        worst = codes.worst_code(empty)
        # Assert
        assert worst == codes.OK

    def test_hash_mismatch_outranks_unverified(self):
        # Arrange — both a fabrication and a tamper present.
        mixed = [codes.UNVERIFIED, codes.HASH_MISMATCH]
        # Act
        worst = codes.worst_code(mixed)
        # Assert — the harder integrity failure must win.
        assert worst == codes.HASH_MISMATCH

    def test_unverified_outranks_no_lineage(self):
        # Arrange
        mixed = [codes.NO_LINEAGE, codes.UNVERIFIED]
        # Act
        worst = codes.worst_code(mixed)
        # Assert
        assert worst == codes.UNVERIFIED

    def test_any_failure_outranks_ok(self):
        # Arrange
        mixed = [codes.OK, codes.NO_LINEAGE, codes.OK]
        # Act
        worst = codes.worst_code(mixed)
        # Assert
        assert worst == codes.NO_LINEAGE

    def test_codes_are_distinct(self):
        # Arrange
        all_codes = [
            codes.OK,
            codes.UNVERIFIED,
            codes.SOURCE_MISSING,
            codes.HASH_MISMATCH,
            codes.NO_LINEAGE,
            codes.NO_CLAIMS,
        ]
        # Act — the contract relies on each outcome being unique.
        unique = set(all_codes)
        # Assert
        assert len(unique) == len(all_codes)


# ---------------------------------------------------------------------------
# classify_exit — severity-aware reduction (pure, the linter-for-provenance core)
# ---------------------------------------------------------------------------


class TestClassifyExit:
    def test_warning_only_is_ok_and_listed(self):
        # Arrange — NO_CLAIMS downgraded to a tolerated warning.
        sev = dict(codes.DEFAULT_SEVERITY)
        sev[codes.NO_CLAIMS] = codes.Severity.WARNING
        # Act
        decision = codes.classify_exit([codes.NO_CLAIMS], sev)
        # Assert — exit OK, surfaced as a warning, no errors.
        assert decision == (codes.OK, [], ["NO_CLAIMS"])

    def test_error_pattern_sets_exit_code(self):
        # Arrange
        sev = dict(codes.DEFAULT_SEVERITY)
        # Act
        exit_code, errors, _ = codes.classify_exit([codes.UNVERIFIED], sev)
        # Assert
        assert (exit_code, errors) == (codes.UNVERIFIED, ["UNVERIFIED"])

    def test_worst_error_wins(self):
        # Arrange — both error-severity; the integrity failure must win.
        sev = dict(codes.DEFAULT_SEVERITY)
        # Act
        exit_code, _, _ = codes.classify_exit(
            [codes.UNVERIFIED, codes.HASH_MISMATCH], sev
        )
        # Assert
        assert exit_code == codes.HASH_MISMATCH

    def test_ignore_severity_is_dropped(self):
        # Arrange
        sev = dict(codes.DEFAULT_SEVERITY)
        sev[codes.UNVERIFIED] = codes.Severity.IGNORE
        # Act
        decision = codes.classify_exit([codes.UNVERIFIED], sev)
        # Assert
        assert decision == (codes.OK, [], [])


# ---------------------------------------------------------------------------
# resolve_severity — defaults, --strict promotion, fail-loud config
# ---------------------------------------------------------------------------


@pytest.fixture
def clean_scopes(tmp_path):
    # Pin user scope to an empty dir + provide a clean git-root project scope,
    # so resolved severities are deterministic (real env mutation, undone).
    prev = os.environ.get("SCITEX_DIR")
    os.environ["SCITEX_DIR"] = str(tmp_path / "empty_user")
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True, exist_ok=True)
    yield root
    if prev is None:
        os.environ.pop("SCITEX_DIR", None)
    else:
        os.environ["SCITEX_DIR"] = prev


def _project_severity(root, body):
    d = root / ".scitex" / "clew"
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.yaml").write_text(body)


class TestResolveSeverity:
    def test_default_no_lineage_is_warning(self, clean_scopes):
        # Arrange — no config files present.
        # Act
        sev = codes.resolve_severity(start=clean_scopes)
        # Assert
        assert sev[codes.NO_LINEAGE] == codes.Severity.WARNING

    def test_strict_promotes_no_lineage_to_error(self, clean_scopes):
        # Arrange — no config files present.
        # Act
        sev = codes.resolve_severity(start=clean_scopes, strict=True)
        # Assert
        assert sev[codes.NO_LINEAGE] == codes.Severity.ERROR

    def test_default_value_unchecked_is_warning(self, clean_scopes):
        # Arrange — no config files present.
        # Act
        sev = codes.resolve_severity(start=clean_scopes)
        # Assert
        assert sev[codes.VALUE_UNCHECKED] == codes.Severity.WARNING

    def test_strict_promotes_value_unchecked_to_error(self, clean_scopes):
        # Arrange — no config files present.
        # Act
        sev = codes.resolve_severity(start=clean_scopes, strict=True)
        # Assert
        assert (codes.VALUE_UNCHECKED, sev[codes.VALUE_UNCHECKED]) == (
            24,
            codes.Severity.ERROR,
        )

    def test_project_config_downgrades_pattern(self, clean_scopes):
        # Arrange — downgrade the fabrication pattern via project config.
        _project_severity(
            clean_scopes, "verify:\n  severity:\n    unverified: warning\n"
        )
        # Act
        sev = codes.resolve_severity(start=clean_scopes)
        # Assert
        assert sev[codes.UNVERIFIED] == codes.Severity.WARNING

    def test_invalid_severity_value_raises(self, clean_scopes):
        # Arrange
        _project_severity(clean_scopes, "verify:\n  severity:\n    unverified: bogus\n")
        # Act — resolving with an invalid severity value is the action.
        # Assert — fail loud, no silent fallback.
        with pytest.raises(ValueError):
            codes.resolve_severity(start=clean_scopes)

    def test_unknown_pattern_key_raises(self, clean_scopes):
        # Arrange
        _project_severity(
            clean_scopes, "verify:\n  severity:\n    not_a_pattern: error\n"
        )
        # Act — resolving with an unknown pattern key is the action.
        # Assert
        with pytest.raises(ValueError):
            codes.resolve_severity(start=clean_scopes)


class TestEnvNotReproducibleSeverity:
    def test_default_is_warning(self, clean_scopes):
        # Arrange — no config files present.
        # Act
        sev = codes.resolve_severity(start=clean_scopes)
        # Assert
        assert sev[codes.ENV_NOT_REPRODUCIBLE] == codes.Severity.WARNING

    def test_strict_promotes_to_error(self, clean_scopes):
        # Arrange — no config files present.
        # Act
        sev = codes.resolve_severity(start=clean_scopes, strict=True)
        # Assert
        assert sev[codes.ENV_NOT_REPRODUCIBLE] == codes.Severity.ERROR

    def test_explicit_project_severity_survives_strict(self, clean_scopes):
        # Arrange — the project accepts local builds as policy.
        _project_severity(
            clean_scopes, "verify:\n  severity:\n    env_not_reproducible: warning\n"
        )
        # Act
        sev = codes.resolve_severity(start=clean_scopes, strict=True)
        # Assert
        assert sev[codes.ENV_NOT_REPRODUCIBLE] == codes.Severity.WARNING

    def test_code_is_23(self):
        # Arrange
        expected = 23
        # Act
        code = codes.ENV_NOT_REPRODUCIBLE
        # Assert
        assert code == expected

    def test_every_lineage_failure_outranks_it(self):
        # Arrange
        mixed = [codes.ENV_NOT_REPRODUCIBLE, codes.STALE_LINEAGE, codes.UNSOURCED]
        # Act
        worst = codes.worst_code(mixed)
        # Assert
        assert worst == codes.STALE_LINEAGE


class TestStrictKeepsErrors:
    """An AI that had to pass a wrong number wrote `value_mismatch: ignore`."""

    def test_a_project_setting_lowers_it_without_strict(self, clean_scopes):
        # Arrange
        _project_severity(
            clean_scopes, "verify:\n  severity:\n    value_mismatch: ignore\n"
        )
        # Act
        sev = codes.resolve_severity(start=clean_scopes)
        # Assert
        assert sev[codes.VALUE_MISMATCH] == codes.Severity.IGNORE

    def test_a_project_setting_does_not_lower_it_under_strict(self, clean_scopes):
        # Arrange
        _project_severity(
            clean_scopes, "verify:\n  severity:\n    value_mismatch: ignore\n"
        )
        # Act
        sev = codes.resolve_severity(start=clean_scopes, strict=True)
        # Assert
        assert sev[codes.VALUE_MISMATCH] == codes.Severity.ERROR

    def test_no_default_error_can_be_lowered_under_strict(self, clean_scopes):
        # Arrange
        errors = [
            code
            for code, level in codes.DEFAULT_SEVERITY.items()
            if level == codes.Severity.ERROR
        ]
        lines = "".join(f"    {codes.KEY_BY_CODE[c]}: ignore\n" for c in errors)
        _project_severity(clean_scopes, "verify:\n  severity:\n" + lines)
        # Act
        sev = codes.resolve_severity(start=clean_scopes, strict=True)
        # Assert
        assert [c for c in errors if sev[c] != codes.Severity.ERROR] == []


class TestChildProcessUnrecordedSeverity:
    def test_default_is_warning(self, clean_scopes):
        # Arrange — no config files present.
        # Act
        sev = codes.resolve_severity(start=clean_scopes)
        # Assert
        assert sev[codes.CHILD_PROCESS_UNRECORDED] == codes.Severity.WARNING

    def test_strict_promotes_to_error(self, clean_scopes):
        # Arrange — no config files present.
        # Act
        sev = codes.resolve_severity(start=clean_scopes, strict=True)
        # Assert
        assert sev[codes.CHILD_PROCESS_UNRECORDED] == codes.Severity.ERROR

    def test_code_is_31(self):
        # Arrange
        expected = 31
        # Act
        code = codes.CHILD_PROCESS_UNRECORDED
        # Assert
        assert code == expected

    def test_it_outranks_the_environment(self):
        # Arrange — unrecorded evidence matters more than a replay caveat.
        mixed = [codes.ENV_NOT_REPRODUCIBLE, codes.CHILD_PROCESS_UNRECORDED]
        # Act
        worst = codes.worst_code(mixed)
        # Assert
        assert worst == codes.CHILD_PROCESS_UNRECORDED

    def test_a_stale_lineage_outranks_it(self):
        # Arrange
        mixed = [codes.CHILD_PROCESS_UNRECORDED, codes.STALE_LINEAGE]
        # Act
        worst = codes.worst_code(mixed)
        # Assert
        assert worst == codes.STALE_LINEAGE

    def test_severity_ranks_are_distinct(self):
        # Arrange
        ranks = list(codes.SEVERITY.values())
        # Act
        distinct = set(ranks)
        # Assert
        assert len(distinct) == len(ranks)

    def test_every_named_code_has_a_rank(self):
        # Arrange
        named = set(codes.NAMES)
        # Act
        ranked = set(codes.SEVERITY)
        # Assert
        assert named == ranked
