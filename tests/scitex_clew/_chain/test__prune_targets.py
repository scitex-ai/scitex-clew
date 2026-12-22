#!/usr/bin/env python3
"""Pruning to sentences and to a whole paper — real store, no mocks.

Toy paper: value ``a`` from run A, value ``b`` from run B, a sentence that
rests on both, and a sentence that rests on nothing.
"""

from __future__ import annotations

import json
import os
import warnings

import pytest
import scitex_clew as clew
from click.testing import CliRunner
from scitex_clew._chain._prune import build_pruned_graph
from scitex_clew._chain._prune_targets import (
    all_claim_targets,
    expand_prune_targets,
    select_claim_targets,
)
from scitex_clew._cli._verification_dag import prune_cmd
from scitex_clew._tracker import SessionTracker


@pytest.fixture(autouse=True)
def _no_claims_export():
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    yield
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _add(root, claim_id, claim_type="value", **kw):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(str(root / "paper.tex"), claim_type, claim_id=claim_id, **kw)


def _value(root, claim_id):
    script = root / f"make_{claim_id}.py"
    script.write_text("# make\n")
    source = root / f"{claim_id}.json"
    source.write_text(json.dumps({"name": claim_id}))
    tracker = SessionTracker(f"run_{claim_id}", script_path=str(script))
    tracker.record_output(source)
    tracker.finalize()
    _add(root, claim_id, source_file=str(source))
    return str(source)


@pytest.fixture
def paper(tmp_path):
    sources = {c: _value(tmp_path, c) for c in ("a", "b")}
    _add(tmp_path, "sentence", "text", supports=["a", "b", "cite:Someone2020"])
    _add(tmp_path, "opinion", "text")
    return sources


def test_a_sentence_is_pruned_to_the_runs_of_the_claims_it_rests_on(paper):
    # Arrange
    target = "sentence"
    # Act
    graph = build_pruned_graph([target])
    # Assert
    assert sorted(graph.runs) == ["run_a", "run_b"]


def test_several_claims_with_a_shared_source_count_it_once(paper):
    # Arrange
    targets = ["a", "sentence"]
    # Act
    seeds = expand_prune_targets(targets)
    # Assert
    assert [path for path, _ in seeds] == [paper["a"], paper["b"]]


def test_a_claim_that_rests_on_nothing_is_refused_by_name(paper):
    # Arrange
    target = "opinion"
    # Act
    call = lambda: build_pruned_graph([target])
    # Assert
    with pytest.raises(ValueError, match="opinion has no source_file"):
        call()


def test_all_claim_targets_separates_what_cannot_be_traced(paper):
    # Arrange
    expected = (["a", "b", "sentence"], ["opinion"])
    # Act
    usable, untraceable = all_claim_targets()
    # Assert
    assert (sorted(usable), untraceable) == expected


def test_prune_all_claims_gives_one_graph_for_the_paper(paper):
    # Arrange
    args = ["--all-claims", "--json"]
    # Act
    result = CliRunner().invoke(prune_cmd, args)
    # Assert
    assert sorted(json.loads(result.stdout)["scripts"]) == ["run_a", "run_b"]


def test_prune_all_claims_names_the_claims_it_left_out(paper):
    # Arrange
    args = ["--all-claims"]
    # Act
    result = CliRunner().invoke(prune_cmd, args)
    # Assert
    assert "3 targets; 1 left out" in result.stderr and "opinion" in result.stderr


@pytest.mark.parametrize("args", [[], ["a", "--all-claims"]])
def test_prune_wants_targets_or_all_claims(paper, args):
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(prune_cmd, args)
    # Assert
    assert result.exit_code == 2


def test_a_pattern_selects_claims_by_id(paper):
    # Arrange
    pattern = "[ab]"
    # Act
    chosen, _ = select_claim_targets([pattern])
    # Assert
    assert sorted(chosen) == ["a", "b"]


def test_star_is_every_claim(paper):
    # Arrange
    star = "*"
    # Act
    got = select_claim_targets([star])
    # Assert
    assert got == all_claim_targets()


def test_an_excluded_claim_is_left_out(paper):
    # Arrange
    exclude = ["b", "s*"]
    # Act
    chosen, _ = select_claim_targets(["*"], exclude)
    # Assert
    assert chosen == ["a"]


@pytest.mark.parametrize("targets, exclude", [(["zz*"], []), (["*"], ["zz*"])])
def test_a_pattern_that_matches_nothing_is_an_error(paper, targets, exclude):
    # Arrange
    message = "matches 'zz"
    # Act
    # Assert
    with pytest.raises(ValueError, match=message):
        select_claim_targets(targets, exclude)


def test_the_command_takes_patterns_and_exclusions(paper):
    # Arrange
    args = ["*", "--exclude", "sentence", "--exclude", "b", "--json"]
    # Act
    out = CliRunner().invoke(prune_cmd, args)
    # Assert
    assert json.loads(out.stdout)["counts"]["runs"] == 1


# EOF
