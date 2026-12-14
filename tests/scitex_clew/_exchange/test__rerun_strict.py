"""``clew bundle rerun --strict``: an ABSENT cited reference fails the rerun.

Real in-process resolvers (``_citation_support``) and a real JSON snapshot
resolver for the CLI, no network, no mocks. ``absent`` fails only under
``--strict``; ``unavailable`` (resolver unreachable), ``exception`` and
``no_doi`` never fail. AAA markers, one assertion per test.
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from scitex_clew._cli._exit_codes import CITATION_ABSENT, OK
from scitex_clew._exchange import rerun_bundle, schema_errors

from ._citation_support import (
    CITATIONS,
    GOOD,
    Unreachable,
    registry_after_changes,
    write_project,
)

#: Citations that carry no DOI: a declared exception and a bare entry.
NO_LOOKUP = [c for c in CITATIONS if not c["doi"]]


def _bundle(root):
    return root / ".scitex" / "clew" / "evidence-bundle.json"


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    write_project(root, citations=CITATIONS)
    return root


@pytest.fixture
def after():
    return registry_after_changes()


# -- Python API ----------------------------------------------------------------


def test_absent_with_strict_fails_citation_absent(project, after):
    # Arrange
    bundle = _bundle(project)
    # Act
    report = rerun_bundle(bundle, project, resolver=after, strict=True)
    # Assert
    assert (report["exit_code"], report["exit_name"]) == (
        CITATION_ABSENT,
        "CITATION_ABSENT",
    )


def test_absent_without_strict_is_ok(project, after):
    # Arrange
    bundle = _bundle(project)
    # Act
    report = rerun_bundle(bundle, project, resolver=after)
    # Assert
    assert (report["strict"], report["exit_code"], report["exit_name"]) == (
        False, OK, "OK")  # fmt: skip


def test_unavailable_with_strict_is_ok(project):
    # Arrange
    bundle = _bundle(project)
    # Act
    report = rerun_bundle(bundle, project, resolver=Unreachable(), strict=True)
    # Assert
    assert (report["citation_summary"]["unavailable"], report["exit_code"]) == (4, OK)


def test_exception_and_no_doi_with_strict_are_ok(tmp_path, after):
    # Arrange
    root = tmp_path / "proj"
    bundle = write_project(root, citations=NO_LOOKUP)
    # Act
    report = rerun_bundle(bundle, root, resolver=after, strict=True)
    # Assert
    assert (report["citation_summary"]["exception"],
            report["citation_summary"]["no_doi"], report["exit_code"]) == (1, 1, OK)  # fmt: skip


def test_strict_never_changes_executable(project, after):
    # Arrange
    bundle = _bundle(project)
    # Act
    report = rerun_bundle(bundle, project, resolver=after, strict=True)
    # Assert
    assert report["executable"] is True


def test_project_config_can_lower_citation_absent(project, after):
    # Arrange
    (project / ".scitex" / "clew" / "config.yaml").write_text(
        "verify:\n  severity:\n    citation_absent: warning\n", encoding="utf-8"
    )
    # Act
    report = rerun_bundle(_bundle(project), project, resolver=after, strict=True)
    # Assert
    assert report["exit_code"] == OK


def test_strict_report_validates_against_its_schema(project, after):
    # Arrange
    report = rerun_bundle(_bundle(project), project, resolver=after, strict=True)
    # Act
    errors = schema_errors(report, "rerun-report")
    # Assert
    assert errors == []


# -- CLI -----------------------------------------------------------------------


def _snapshot(tmp_path):
    """A real snapshot resolver file holding only the still-present record."""
    path = tmp_path / "dois.json"
    path.write_text(json.dumps({GOOD["doi"]: GOOD}), encoding="utf-8")
    return str(path)


def _cli(project, *extra):
    from scitex_clew._cli._main import main

    return CliRunner().invoke(
        main,
        ["bundle", "rerun", str(_bundle(project)), "--project-root", str(project),
         "--json", *extra],
    )  # fmt: skip


def _report(result):
    return json.loads(result.stdout[result.stdout.index("{") :])


def test_cli_absent_with_strict_exits_citation_absent(project, tmp_path):
    # Arrange
    snapshot = _snapshot(tmp_path)
    # Act
    result = _cli(project, "--resolver", snapshot, "--strict")
    # Assert
    assert (result.exit_code, _report(result)["exit_name"]) == (
        CITATION_ABSENT, "CITATION_ABSENT")  # fmt: skip


def test_cli_absent_without_strict_exits_zero(project, tmp_path):
    # Arrange
    snapshot = _snapshot(tmp_path)
    # Act
    result = _cli(project, "--resolver", snapshot)
    # Assert
    assert (result.exit_code, _report(result)["strict"]) == (0, False)


def test_cli_unavailable_with_strict_exits_zero(project):
    # Arrange
    resolver = "off"
    # Act
    result = _cli(project, "--resolver", resolver, "--strict")
    # Assert
    assert (result.exit_code, _report(result)["strict"]) == (0, True)


def test_cli_help_says_unavailable_never_fails():
    # Arrange
    from scitex_clew._cli._main import main

    # Act
    result = CliRunner().invoke(main, ["bundle", "rerun", "--help"])
    # Assert
    assert "not evidence of absence" in " ".join(result.output.split())


# EOF
