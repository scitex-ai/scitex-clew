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
    [
        ("55.5", "VALUE_UNCHECKED"),
        ("It is 10.9, above 99.", "VALUE_UNCHECKED"),
        ("It is 10.9.", "OK"),
        ("The effect is real.", "OK"),
    ],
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


# --- found by an independent reader, 3 Jan 2027 ------------------------------
SRC = {"v": 10.9, "beta": -0.52, "p": 0.0002, "big_p": 0.2, "r": 0.3, "n": 1000}


@pytest.mark.parametrize(
    "text, kw",
    [
        ("β = −0.52 (p < 0.001)", {"value": -0.52, "source_keys": {".": "/beta"}}),
        ("10.9 mg/L (p > 0.05)", {"value": 10.9, "source_keys": AT}),
        ("p < 0.05, r = 0.3", {}),
        ("1000 enrolled, 991 completed", {"value": 1000, "source_keys": {".": "/n"}}),
        ("10.9 (99 upland)", {"value": "10.9 (99 upland)", "source_keys": AT}),
        ("10.9 and 99½", {"value": 10.9, "source_keys": AT}),
        ("10.9 and 1e999", {"value": 10.9, "source_keys": AT}),
        ("10.9 in Figure 3, 99 upland", {"value": 10.9, "source_keys": AT}),
        (
            "p < 0.001, q < 0.01",
            {"value": {"p": 0.0002}, "source_keys": {"p": "/p"}},
        ),
    ],
)
def test_a_number_hidden_beside_a_registered_one_is_unchecked(tmp_path, text, kw):
    # Arrange
    source = SRC
    # Act
    result = _verify(tmp_path, text, source=source, **kw)
    # Assert
    assert result.exit_name == "VALUE_UNCHECKED"


BETA_P = {
    "value": {"b": -0.52, "p": 0.0002},
    "source_keys": {"b": "/beta", "p": "/p"},
}


@pytest.mark.parametrize(
    "text, kw",
    [
        ("β = −0.52 (p < 0.001)", BETA_P),
        ("p < 0.001", {"value": 0.0002, "source_keys": {".": "/p"}}),
        ("10.9 in COVID-19 patients", None),
        ("10.9 in type 2 diabetes, phase 3", None),
        ("10.9 m^2 (Figures 3 and 4; Eq. (3))", None),
        ("10.9 kg s^{-1}, CO$_{2}$", None),
        ("図3に示す 10.9", None),
        ("第3群は 10.9", None),
        ("10.9 per 1,000 person-years", None),
        ("10.9 per 10^6 cells", None),
        ("In 2024, it was 10.9.", None),
        ("10.9 as in \\citep{smith-2020} and \\ref{fig:3b}", None),
        ("1{,}000", {"value": 1000, "source_keys": {".": "/n"}}),
        (
            "10.9 mg",
            {"value": {"a": 10.9, "unit": "mg"}, "source_keys": {"a": "/v"}},
        ),
    ],
)
def test_an_honest_sentence_passes(tmp_path, text, kw):
    # Arrange
    kw = kw or {"value": 10.9, "source_keys": AT}
    # Act
    result = _verify(tmp_path, text, source=SRC, **kw)
    # Assert
    assert result.exit_name == "OK"


def test_a_range_shares_one_registered_number(tmp_path):
    # Arrange
    kw = {"value": 0.0002, "source_keys": {".": "/p"}}
    # Act
    result = _verify(tmp_path, "p > 0.0001 and < 0.001", source=SRC, **kw)
    # Assert
    assert result.exit_name == "OK"


def test_a_located_text_claim_is_compared(tmp_path):
    # Arrange
    text = "it rose to 10.9"
    # Act
    result = _verify(tmp_path, text, kind="text", source_keys=AT)
    # Assert
    assert result.exit_name == "OK"


def test_a_number_resting_on_supports_is_stored_as_suspect(tmp_path):
    # Arrange
    _verify(tmp_path, "10.9", value=10.9, source_keys=AT)
    clew.add_claim(
        str(tmp_path / "paper.tex"), "text", None, "it is 99", claim_id="d",
        supports=["c"],
    )  # fmt: skip
    # Act
    clew.verify_all_claims(strict=True)
    # Assert
    assert {c.claim_id: c.status for c in clew.list_claims()}["d"] == "suspect"


@pytest.mark.parametrize(
    "text, source",
    [
        ("COVID-19 mortality was 45%", 19),
        ("Response in type 2 diabetes was 45%", 2),
        ("Figure 3: 45 mice died", 3),
    ],
)
def test_the_number_of_a_name_is_not_the_claimed_value(tmp_path, text, source):
    # Arrange
    kw = {"source": {"v": source}, "source_keys": AT}
    # Act
    result = _verify(tmp_path, text, **kw)
    # Assert
    assert result.exit_name == "VALUE_UNCHECKED"


@pytest.mark.parametrize(
    "text",
    [
        "10.9, as in Figures 3 and 4, 99 patients responded",
        "10.9; Tables 1 and 2, 45% responded",
        "10.9、代表99人",
        "10.9、発表99件",
        "10.9; in the treated group 99 died",
        "10.9, $\\Delta\\approx-99$",
        "10.9, $\\beta\\geq-99$",
        "10.9, up-99",
        "10.9, type 99",
    ],
)
def test_a_result_does_not_hide_as_a_name(tmp_path, text):
    # Arrange
    kw = {"value": 10.9, "source_keys": AT}
    # Act
    result = _verify(tmp_path, text, **kw)
    # Assert
    assert result.exit_name == "VALUE_UNCHECKED"


@pytest.mark.parametrize(
    "text", ["BMI was 10.9 kg/m^2.", "10.9 per 1,000.", "10.9 (Figures 3, 4 and 5b)"]
)
def test_a_full_stop_or_a_list_does_not_matter(tmp_path, text):
    # Arrange
    kw = {"value": 10.9, "source_keys": AT}
    # Act
    result = _verify(tmp_path, text, **kw)
    # Assert
    assert result.exit_name == "OK"


@pytest.mark.parametrize("text", ["It took 19 days", "95 died", "7 died"])
def test_the_number_of_a_name_is_not_lent_to_another_claim(tmp_path, text):
    # Arrange
    _verify(tmp_path, "10.9 in COVID-19 patients (95% CI, Figure 7)", source_keys=AT)
    clew.add_claim(
        str(tmp_path / "paper.tex"), "text", None, text, claim_id="d", supports=["c"]
    )
    # Act
    result = clew.verify_all_claims(strict=True)
    # Assert
    assert result.exit_name == "VALUE_UNCHECKED"


@pytest.mark.parametrize("held", [10.9, 10**401])
@pytest.mark.parametrize("keys", [AT, None])
def test_a_number_beyond_a_float_is_compared_or_refused(tmp_path, held, keys):
    # Arrange
    kw = {"value": 10**400, "source_keys": keys, "source": {"v": held}}
    # Act
    result = _verify(tmp_path, "10.9", **kw)
    # Assert
    assert result.exit_code != 0


@pytest.mark.parametrize(
    "text, expected",
    [
        ("10.9 and ninety-nine", "VALUE_UNCHECKED"),
        ("10.9 and fifty-five point five", "VALUE_UNCHECKED"),
        ("10.9 in twelve mice", "VALUE_UNCHECKED"),
        ("10.9 of one hundred", "VALUE_UNCHECKED"),
        ("10.9、九十九人", "VALUE_UNCHECKED"),
        ("10.9 in two of the three groups", "OK"),
        ("10.9 in hundreds of cells, often", "OK"),
        ("10.9 は十分に高い", "OK"),
        ("10.9、一方で低い", "OK"),
    ],
)
def test_a_number_from_ten_up_is_written_in_digits(tmp_path, text, expected):
    # Arrange
    kw = {"value": 10.9, "source_keys": AT}
    # Act
    result = _verify(tmp_path, text, **kw)
    # Assert
    assert result.exit_name == expected


@pytest.mark.parametrize(
    "text, source",
    [
        ("In 2024, 10.9% responded", {"v": 10.9, "other": 2024}),
        ("10.9 (95% CI)", {"v": 10.9, "other": 95}),
        ("10.9 per 1,000 person-years", {"v": 10.9, "other": 1000}),
    ],
)
def test_a_registered_number_may_be_a_year_a_level_or_a_base(tmp_path, text, source):
    # Arrange
    kw = {"value": source, "source_keys": {"v": "/v", "other": "/other"}}
    # Act
    result = _verify(tmp_path, text, source=source, **kw)
    # Assert
    assert result.exit_name == "OK"


def test_a_year_may_be_the_claimed_value(tmp_path):
    # Arrange
    kw = {"source": {"v": 2021}, "source_keys": AT}
    # Act
    result = _verify(tmp_path, "published in 2021", **kw)
    # Assert
    assert result.exit_name == "OK"


def test_one_percentage_is_lent_as_one_number(tmp_path):
    # Arrange
    _verify(tmp_path, "3.2%", source={"v": 3.2}, source_keys=AT)
    clew.add_claim(
        str(tmp_path / "paper.tex"), "text", None, "3.2% died (p < 0.05)",
        claim_id="d", supports=["c"],
    )  # fmt: skip
    # Act
    result = clew.verify_all_claims(strict=True)
    # Assert
    assert result.exit_name == "VALUE_UNCHECKED"


HONEST = [
    ("患者は3.2万人", 32000),
    ("費用は5億円", 500000000),
    ("割合は約3割", 0.3),
    ("全体の3分の1", 0.3333),
    ("調査は令和8年", 2026),
    ("時間は1時間30分", 90),
    ("about ⅓ of patients", 0.341),
    ("about ¾ of patients", 0.76),
]


@pytest.mark.parametrize("text, number", HONEST)
@pytest.mark.parametrize("strict, code", [(False, 0), (True, 24)])
def test_a_unit_that_is_not_read_is_no_mismatch(tmp_path, text, number, strict, code):
    # Arrange
    _verify(tmp_path, text, value=number, source={"v": number}, source_keys=AT)
    # Act
    result = clew.verify_all_claims(strict=strict)
    # Assert
    assert result.exit_code == code


@pytest.mark.parametrize(
    "text, at",
    [
        ("In 2024, 10.9% responded", 2024),
        ("Phase 3 trial of 45 sites", 3),
        ("10.9 per 1,000 person-years", 1000),
        ("変化は-10.9", 10.9),
        ("患者は3.2万人", 32000),
        ("全体の1,000分の1", 0.001),
    ],
)
@pytest.mark.parametrize("strict, code", [(False, 0), (True, 24)])
def test_a_source_that_holds_the_year_is_no_mismatch(tmp_path, text, at, strict, code):
    # Arrange
    _verify(tmp_path, text, source={"v": at}, source_keys=AT)
    # Act
    result = clew.verify_all_claims(strict=strict)
    # Assert
    assert result.exit_code == code


@pytest.mark.parametrize("text", ["上流は99 mg、下流は 10.9", "99 mg", "10.9 of 99"])
def test_a_contradiction_stays_a_mismatch(tmp_path, text):
    # Arrange
    _verify(tmp_path, text, value=45, source={"v": 45}, source_keys=AT)
    # Act
    result = clew.verify_all_claims(strict=False)
    # Assert
    assert result.exit_name == "VALUE_MISMATCH"


def test_a_fraction_keeps_its_relation(tmp_path):
    # Arrange
    _verify(tmp_path, "p < 10½", source={"v": 0.5}, source_keys=AT)
    # Act
    result = clew.verify_all_claims(strict=True)
    # Assert
    assert result.exit_name == "OK"


def test_a_located_text_without_a_scale_stays_a_mismatch(tmp_path):
    # Arrange
    _verify(tmp_path, "上流は99 mg", source={"v": 45}, source_keys=AT)
    # Act
    result = clew.verify_all_claims(strict=False)
    # Assert
    assert result.exit_name == "VALUE_MISMATCH"


@pytest.mark.parametrize(
    "text, value, code",
    [
        ("20歳-65歳", {"a": 20, "b": 65}, 0),
        ("n = 24、スコア-10.9", {"a": 24, "b": 10.9}, 0),
        ("n = 24、スコア-10.9", {"a": 24, "b": -10.9}, 0),
    ],
)
def test_a_dash_after_a_kanji_is_no_contradiction(tmp_path, text, value, code):
    # Arrange
    keys = {"a": "/a", "b": "/b"}
    _verify(tmp_path, text, value=value, source=value, source_keys=keys)
    # Act
    result = clew.verify_all_claims(strict=False)
    # Assert
    assert result.exit_code == code


# EOF
