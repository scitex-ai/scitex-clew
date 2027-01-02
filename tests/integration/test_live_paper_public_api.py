#!/usr/bin/env python3
"""``verdict_of`` and ``write_source_version`` work from the top-level package.

An app that builds its own Live Paper bundle uses only ``scitex_clew.*``:
the per-claim honest verdict and the bundle's ``source-version.json``.
Real git repositories, no mocks.
"""

from __future__ import annotations

import json

import pytest
import scitex_clew as clew

from tests.scitex_clew._git._repo import configure_origin, git, make_repo, plain_project


class _ClaimWithLocator:
    """The one attribute ``verdict_of`` reads: a claim registered with a locator."""

    def __init__(self) -> None:
        self.source_keys = {".": {"pointer": "/auc"}}


# ---------------------------------------------------------------------------
# verdict_of
# ---------------------------------------------------------------------------


def test_verdict_of_is_exported_at_top_level():
    # Arrange
    # Act
    from scitex_clew import verdict_of
    from scitex_clew._levels._verify import verdict_of as internal

    # Assert
    assert verdict_of is internal


def test_verdict_of_changed_source_is_unverifiable():
    # Arrange
    outcome = "HASH_MISMATCH"
    # Act
    verdict = clew.verdict_of(None, outcome)["verdict"]
    # Assert
    assert verdict == "unverifiable"


def test_verdict_of_unverifiable_reaches_no_level():
    # Arrange
    outcome = "SOURCE_MISSING"
    # Act
    level = clew.verdict_of(None, outcome)["achieved_level"]
    # Assert
    assert level == 0


def test_verdict_of_unverifiable_label_does_not_call_the_result_wrong():
    # Arrange
    outcome = "NO_LINEAGE"
    # Act
    label = clew.verdict_of(None, outcome)["label"]["en"]
    # Assert
    assert label.endswith("the result may still be right")


def test_verdict_of_unknown_outcome_is_never_verified():
    # Arrange
    outcome = "SOMETHING_NEW"
    # Act
    verdict = clew.verdict_of(None, outcome)["verdict"]
    # Assert
    assert verdict == "unverifiable"


def test_verdict_of_value_mismatch_is_contradicted():
    # Arrange
    outcome = "VALUE_MISMATCH"
    # Act
    verdict = clew.verdict_of(None, outcome)["verdict"]
    # Assert
    assert verdict == "contradicted"


def test_verdict_of_ok_without_locator_is_level_1():
    # Arrange
    outcome = "OK"
    # Act
    got = clew.verdict_of(None, outcome)
    # Assert
    assert (got["verdict"], got["achieved_level"]) == ("verified", 1)


def test_verdict_of_ok_with_locator_is_level_2():
    # Arrange
    claim = _ClaimWithLocator()
    # Act
    got = clew.verdict_of(claim, "OK")
    # Assert
    assert (got["verdict"], got["achieved_level"]) == ("verified", 2)


def test_verdict_of_returns_the_documented_keys():
    # Arrange
    outcome = "OK"
    # Act
    keys = set(clew.verdict_of(None, outcome))
    # Assert
    assert keys == {"verdict", "achieved_level", "reason", "label"}


# ---------------------------------------------------------------------------
# write_source_version
# ---------------------------------------------------------------------------


@pytest.fixture
def written(tmp_path):
    """(returned record, source-version.json as written, HEAD) for a git project."""
    root = make_repo(tmp_path)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    entries = [{"claim_id": "y", "source_file": "data/input.csv"}]
    returned = clew.write_source_version(bundle, root, entries)
    on_disk = json.loads((bundle / "source-version.json").read_text(encoding="utf-8"))
    return returned, on_disk, git(root, "rev-parse", "HEAD")


def test_write_source_version_is_exported_at_top_level():
    # Arrange
    # Act
    from scitex_clew import write_source_version
    from scitex_clew._evidence_provider._live_paper_source_version import (
        write_source_version as internal,
    )

    # Assert
    assert write_source_version is internal


def test_write_source_version_returns_what_it_wrote(written):
    # Arrange
    returned, on_disk, _ = written
    # Act
    same = returned == on_disk
    # Assert
    assert same


def test_write_source_version_names_the_head_commit(written):
    # Arrange
    _, on_disk, head = written
    # Act
    commit = on_disk["commit"]
    # Assert
    assert commit == head


def test_write_source_version_committed_source_is_not_listed(written):
    # Arrange
    _, on_disk, _ = written
    # Act
    uncommitted = on_disk["uncommitted_sources"]
    # Assert
    assert uncommitted == []


def test_write_source_version_lists_an_edited_source(tmp_path):
    # Arrange
    root = make_repo(tmp_path)
    (root / "data" / "input.csv").write_text("x,y\n1,3\n")
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    entries = [{"claim_id": "y", "source_file": "data/input.csv"}]
    # Act
    version = clew.write_source_version(bundle, root, entries)
    # Assert
    assert version["uncommitted_sources"] == ["data/input.csv"]


@pytest.mark.parametrize(
    "matches_origin", [True, False], ids=["same-origin", "other-repository"]
)
def test_write_source_version_checks_the_given_repository_url(tmp_path, matches_origin):
    # Arrange
    root = make_repo(tmp_path)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    head = git(root, "rev-parse", "HEAD")
    url = "https://github.com/example/proj"
    configure_origin(root, "git@github.com:example/proj.git", public=True, fetched=head)
    requested_url = url if matches_origin else "https://github.com/example/another-repo"
    expected = f"{url}/commit/{head}" if matches_origin else None
    # Act
    version = clew.write_source_version(bundle, root, [], repository_url=requested_url)
    # Assert
    assert (version["commit"], version["commit_url"]) == (head, expected)


def test_write_source_version_outside_git_returns_none(tmp_path):
    # Arrange
    root = plain_project(tmp_path)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    # Act
    version = clew.write_source_version(bundle, root, [])
    # Assert
    assert version is None


def test_write_source_version_outside_git_writes_no_file(tmp_path):
    # Arrange
    root = plain_project(tmp_path)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    # Act
    clew.write_source_version(bundle, root, [])
    # Assert
    assert not (bundle / "source-version.json").exists()


# EOF
