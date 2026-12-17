#!/usr/bin/env python3
"""Registering a claim costs about the same with 100 or 1000 claims stored.

Benchmark on a synthetic store of 1000 claims (real store, real files; no
mocks). Before claims.json was updated incrementally, every add_claim
re-enriched EVERY stored claim, so the per-claim time grew linearly with the
store and registering a manuscript's claims was quadratic. The bound is
loose on purpose (2x between claim 100 and claim 1000) so a busy CI runner
does not fail it, while the old behaviour (about 10x) still does. Each point
is the fastest call of its window, not the median: load on a shared runner
only ever adds time, so the minimum is the call's own cost, while a median
taken during a burst of load compared a loaded window with an idle one.
"""

from __future__ import annotations

import statistics
import time
import warnings

import pytest
import scitex_clew as clew

#: Claims timed at each point of the comparison.
WINDOW = 50


def _project(tmp_path):
    root = tmp_path / "proj"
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


def _timed_adds(root, start):
    """Fastest seconds of WINDOW single add_claim calls from claim ``start``."""
    times = []
    for i in range(start, start + WINDOW):
        began = time.perf_counter()
        clew.add_claim(**_row(i), project_root=root)
        times.append(time.perf_counter() - began)
    return min(times)


@pytest.mark.timeout(1800)
def test_single_add_claim_time_stays_flat_from_100_to_1000_claims(tmp_path):
    # Arrange: the store is filled in bulk; only the timed windows use add_claim
    root = _project(tmp_path)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claims([_row(i) for i in range(100)], project_root=root)
        # Act
        early = _timed_adds(root, 100)
        clew.add_claims(
            [_row(i) for i in range(100 + WINDOW, 1000 - WINDOW)], project_root=root
        )
        late = _timed_adds(root, 1000 - WINDOW)
    # Assert
    assert late < 2 * early, f"claim 100: {early:.3f} s, claim 1000: {late:.3f} s"


@pytest.mark.timeout(1800)
def test_batched_add_claim_time_stays_flat_from_100_to_1000_claims(tmp_path):
    # Arrange
    root = _project(tmp_path)
    times = []
    # Act
    with warnings.catch_warnings(), clew.claims_batch():
        warnings.simplefilter("ignore", RuntimeWarning)
        for i in range(1000):
            began = time.perf_counter()
            clew.add_claim(**_row(i), project_root=root)
            times.append(time.perf_counter() - began)
    early = statistics.median(times[100 : 100 + WINDOW])
    late = statistics.median(times[-WINDOW:])
    # Assert
    assert late < 2 * early, f"claim 100: {early:.3f} s, claim 1000: {late:.3f} s"


# EOF
