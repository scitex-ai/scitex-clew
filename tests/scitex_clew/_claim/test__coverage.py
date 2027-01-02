#!/usr/bin/env python3
"""What a claim says beyond its checked value (:mod:`scitex_clew._claim._coverage`).

The source holds 10.9 and nothing else. An invented 99 must not pass ``--strict``
in any wording, and an honest sentence must. Real store, real runs; no mocks.
"""

from __future__ import annotations

import json
import os
import warnings

import pytest
import scitex_clew as clew
from scitex_clew._tracker import SessionTracker

AT = {".": "/v"}


@pytest.fixture(autouse=True)
def _no_claims_export():
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    yield
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _verify(tmp_path, text, kind="value", source=None, strict=True, **kw):
    script = tmp_path / "make.py"
    script.write_text("# make\n")
    out = tmp_path / "r.json"
    out.write_text(json.dumps(source or {"v": 10.9}))
    tracker = SessionTracker("S1", script_path=str(script))
    tracker.record_output(out)
    tracker.finalize()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            str(tmp_path / "paper.tex"), kind, None, text,
            source_file=str(out), claim_id="c", **kw,
        )  # fmt: skip
    return clew.verify_all_claims(strict=strict)


@pytest.mark.parametrize(
    "text, kind, kw",
    [
        ("10.9 (99 upland)", "value", {"value": 10.9, "source_keys": AT}),
        ("99, later 10.9", "value", {"source_keys": AT}),
        ("10.9 ± 99", "value", {"value": 10.9, "source_keys": AT}),
        ("10.9 ± 99", "value", {}),
        ("10.9、上流は９９", "value", {"value": 10.9, "source_keys": AT}),
        ("ninety-nine", "value", {"value": 10.9, "source_keys": AT}),
        ("九十九", "value", {"value": 10.9, "source_keys": AT}),
        ("ninety-nine", "value", {}),
        (
            "10.9 in the Low group",
            "value",
            {"value": {"a": 10.9, "group": "Low"}, "source_keys": {"a": "/v"}},
        ),
        (
            "10.9 and 99",
            "value",
            {"value": {"a": 10.9, "b": 99}, "source_keys": {"a": "/v"}},
        ),
        (
            "99",
            "value",
            {"value": 99, "source_keys": AT, "tolerance": {"abs_tol": 1000}},
        ),
        (
            "99",
            "value",
            {"value": 99, "source_keys": {".": {"pointer": "/v", "abs_tol": 1000}}},
        ),
        ("it is 99", "text", {}),
        ("Figure 3: it is 99", "figure", {}),
        ("10.9, then 99", "table", {"value": 10.9, "source_keys": AT}),
    ],
)
def test_an_invented_number_is_unchecked_in_every_wording(tmp_path, text, kind, kw):
    # Arrange
    expected = ("VALUE_UNCHECKED", 24)
    # Act
    result = _verify(tmp_path, text, kind, **kw)
    # Assert
    assert (result.exit_name, result.exit_code) == expected


@pytest.mark.parametrize(
    "text, kind, kw",
    [
        ("10.9", "value", {"value": 10.9, "source_keys": AT}),
        ("10.9", "value", {}),
        ("上流は１０．９", "value", {"value": 10.9, "source_keys": AT}),
        ("10.9 in Figure 3, 表2", "value", {"value": 10.9, "source_keys": AT}),
        ("10.9 (95% CI)", "value", {"value": 10.9, "source_keys": AT}),
        ("CO2 rose by 10.9", "value", {"value": 10.9, "source_keys": AT}),
        ("10.9, again 10.9", "value", {"value": 10.9, "source_keys": AT}),
        ("Figure 3: the map", "figure", {}),
        ("the two groups differ", "text", {}),
        (None, "statistic", {}),  # states nothing
        (
            "10.9",
            "value",
            {"value": {"a": 10.9, "template": "{a}"}, "source_keys": {"a": "/v"}},
        ),
    ],
)
def test_an_honest_wording_passes_strict(tmp_path, text, kind, kw):
    # Arrange
    expected = "OK"
    # Act
    result = _verify(tmp_path, text, kind, **kw)
    # Assert
    assert result.exit_name == expected, result.claims[0].details


@pytest.mark.parametrize(
    "text, kw",
    [
        ("55.5", {"source_keys": AT}),
        ("55.5", {}),
        ("55.5", {"value": 10.9, "source_keys": AT}),
        ("55.5", {"value": 55.5, "source_keys": AT}),
    ],
)
def test_a_wide_tolerance_does_not_carry_a_number(tmp_path, text, kw):
    # Arrange
    tolerance = {"abs_tol": 50}
    # Act
    result = _verify(tmp_path, text, tolerance=tolerance, **kw)
    # Assert
    assert result.exit_name == "VALUE_UNCHECKED"


def test_a_tolerance_within_one_percent_is_used(tmp_path):
    # Arrange
    kw = {"value": 10.95, "source_keys": AT, "tolerance": {"rel_tol": 0.005}}
    # Act
    result = _verify(tmp_path, "10.95", **kw)
    # Assert
    assert result.exit_name == "OK"


@pytest.mark.parametrize(
    "text, expected",
    [("55.5", "VALUE_UNCHECKED"), ("The effect is real.", "OK")],
)
def test_a_number_that_only_rests_on_another_claim_is_unchecked(
    tmp_path, text, expected
):
    # Arrange
    _verify(tmp_path, "10.9", value=10.9, source_keys=AT)
    clew.add_claim(
        str(tmp_path / "paper.tex"), "text", None, text, claim_id="d", supports=["c"]
    )
    # Act
    result = clew.verify_all_claims(strict=True)
    # Assert
    assert result.exit_name == expected


@pytest.mark.parametrize("name", ["group B", "1 of 2"])
def test_a_text_equal_to_the_source_is_checked_as_a_whole(tmp_path, name):
    # Arrange
    source = {"v": name}
    # Act
    result = _verify(tmp_path, name, source=source, source_keys=AT)
    # Assert
    assert result.exit_name == "OK"


def test_both_numbers_around_plus_minus_can_be_registered(tmp_path):
    # Arrange
    source = {"auc": 0.91, "sd": 0.02}
    keys = {"auc": "/auc", "sd": "/sd"}
    # Act
    result = _verify(
        tmp_path, "AUC = 0.91 ± 0.02", source=source, value=source, source_keys=keys
    )
    # Assert
    assert result.exit_name == "OK"


def test_an_unchecked_number_is_a_warning_by_default(tmp_path):
    # Arrange
    kw = {"value": 10.9, "source_keys": AT}
    # Act
    result = _verify(tmp_path, "10.9 (99 upland)", strict=False, **kw)
    # Assert
    assert (result.exit_code, result.warnings) == (0, ["VALUE_UNCHECKED"])


# EOF
