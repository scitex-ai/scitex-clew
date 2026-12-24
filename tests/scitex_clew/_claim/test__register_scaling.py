#!/usr/bin/env python3
"""Registering a claim costs about the same with 100 or 1000 claims stored.

Benchmark on a synthetic store of 1000 claims (real store, real files; no
mocks). Before claims.json was updated incrementally, every add_claim
re-enriched EVERY stored claim, so the per-claim time grew linearly with the
store and registering a manuscript's claims was quadratic. The bound is
loose on purpose (2x between a store of 100 and one of 1000), while the old
behaviour (about 10x) still fails it.

The two stores are filled first and then timed in turn, one call each, so that
both see the same load. Timing claim 100 and later claim 1000 of one store
failed twice on a runner that became busy in between. Each point is the fastest
call of its window: load only ever adds time.
"""

from __future__ import annotations

import time
import warnings

import pytest
import scitex_clew as clew

#: Calls timed per store, alternating between the two.
WINDOW = 50


def _project(tmp_path, name):
    root = tmp_path / name
    (root / ".git").mkdir(parents=True)
    (root / "results.json").write_text('{"a": 1}')
    return root


def _row(i):
    return {
        "file_path": "paper.tex",
        "claim_type": "value",
        "line_number": i + 1,
        "claim_value": f"{i}.5",
        "source_file": "results.json",
        "claim_id": f"c{i:05d}",
    }


def _fastest_calls(small, large):
    """Fastest add_claim in the store of 100 and in the store of 1000 claims."""
    times = {small: [], large: []}
    for i in range(WINDOW):
        for root, stored in ((small, 100), (large, 1000)):
            began = time.perf_counter()
            clew.add_claim(**_row(stored + i), project_root=root)
            times[root].append(time.perf_counter() - began)
    return min(times[small]), min(times[large])


@pytest.fixture
def stores(tmp_path):
    """A project with 100 registered claims and one with 1000."""
    small, large = _project(tmp_path, "small"), _project(tmp_path, "large")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claims([_row(i) for i in range(100)], project_root=small)
        clew.add_claims([_row(i) for i in range(1000)], project_root=large)
        yield small, large


@pytest.mark.timeout(1800)
def test_a_single_add_claim_costs_the_same_with_100_and_1000_claims(stores):
    # Arrange
    small, large = stores
    # Act
    few, many = _fastest_calls(small, large)
    # Assert
    assert many < 2 * few, f"100 claims: {few:.3f} s, 1000 claims: {many:.3f} s"


@pytest.mark.timeout(1800)
def test_a_batched_add_claim_costs_the_same_with_100_and_1000_claims(stores):
    # Arrange
    small, large = stores
    # Act
    with clew.claims_batch():
        few, many = _fastest_calls(small, large)
    # Assert
    assert many < 2 * few, f"100 claims: {few:.4f} s, 1000 claims: {many:.4f} s"


# EOF
