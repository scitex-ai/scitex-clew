#!/usr/bin/env python3
"""Times: local without a zone in a column, a moment everywhere else."""

from __future__ import annotations

import ast
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import scitex_clew
from scitex_clew._core import _times

SRC = Path(scitex_clew.__file__).resolve().parent


@pytest.fixture
def zone():
    """Set this process's time zone for real; put it back afterwards."""
    before = os.environ.get("TZ")

    def _set(name: str) -> None:
        os.environ["TZ"] = name
        time.tzset()

    yield _set
    if before is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = before
    time.tzset()


def _clock_readings_without_a_zone(path: Path) -> list[str]:
    """Calls that read the clock (or an epoch time) as local time without a zone."""
    found = []
    tree = ast.parse(path.read_text(encoding="utf-8"))
    named = {  # ``datetime.now().astimezone()`` names the zone at once
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and node.attr == "astimezone"
    }
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        name, n_args = node.func.attr, len(node.args) + len(node.keywords)
        naive = (
            name in ("utcnow", "utcfromtimestamp", "today")
            or (name == "now" and n_args == 0)
            or (name == "fromtimestamp" and n_args == 1)
        )
        if naive and id(node) not in named:
            found.append(f"{path.relative_to(SRC)}:{node.lineno} {name}()")
    return found


def test_no_code_of_the_package_takes_a_time_without_a_zone():
    # Arrange
    files = [p for p in SRC.rglob("*.py") if "_sphinx_html" not in p.parts]
    # Act
    found = [line for p in files for line in _clock_readings_without_a_zone(p)]
    # Assert
    assert found == []


def test_a_stamp_is_the_same_text_order_as_time_order_in_any_zone(zone):
    # Arrange
    zone("Asia/Tokyo")
    first = _times.now_iso()
    zone("America/Los_Angeles")
    # Act
    second = _times.now_iso()
    # Assert
    assert first < second


def test_a_stamp_writes_its_offset_out(zone):
    # Arrange
    zone("Asia/Tokyo")
    # Act
    moment = datetime.fromisoformat(_times.now_iso())
    # Assert
    assert moment.utcoffset() == timedelta(0)


def test_a_time_column_gets_the_local_clock_face(zone):
    # Arrange
    zone("Asia/Tokyo")
    # Act
    text = _times.stamp_of("2026-12-25T09:03:11+00:00")
    # Assert
    assert text == "2026-12-25T18:03:11"


def test_a_stamp_knows_its_moment_in_the_hour_that_repeats(zone):
    # Arrange: 02:10 on this day happens twice in Berlin
    zone("Europe/Berlin")
    second = _times.stamp_of("2026-10-25T02:10:00+01:00")
    # Act
    moment = _times.epoch_us(second)
    # Assert
    assert moment == _times.epoch_us("2026-10-25T01:10:00+00:00")


def test_a_run_states_the_offsets_its_clock_had(zone):
    # Arrange
    zone("Europe/Berlin")
    first = _times.stamp_of("2026-10-25T02:50:00+02:00")
    last = _times.stamp_of("2026-10-25T02:10:00+01:00")
    # Act
    clock = _times.clock_record(first, last)
    # Assert
    assert clock == {
        "started_at": "2026-10-25T00:50:00.000000+00:00",
        "utc_offsets": [7200, 3600],
    }


def test_the_time_of_a_file_is_its_moment(zone, tmp_path):
    # Arrange
    zone("Europe/Berlin")
    target = tmp_path / "x"
    target.write_text("x")
    os.utime(target, (1_792_889_400, 1_792_889_400))
    # Act
    text = _times.iso_of_epoch(target.stat().st_mtime)
    # Assert
    assert _times.epoch_us(text) == 1_792_889_400_000_000


@pytest.mark.parametrize(
    "given",
    [
        "2026-12-25T18:03:00",
        "2026-12-25T09:03:00Z",
        "2026-12-25T04:03:00-05:00",
        1_798_189_380,
        "1798189380.0",
        datetime(2026, 12, 25, 9, 3, tzinfo=timezone.utc),
    ],
)
def test_every_way_to_give_a_time_names_the_same_moment(zone, given):
    # Arrange
    zone("Asia/Tokyo")
    # Act
    text = _times.to_utc_iso(given)
    # Assert
    assert text == "2026-12-25T09:03:00.000000+00:00"


def test_what_is_not_a_time_is_refused():
    # Arrange
    given = "yesterday"
    # Act
    # Assert
    with pytest.raises(ValueError, match="yesterday"):
        _times.to_utc_iso(given)


@pytest.mark.parametrize("given", [None, "", "  "])
def test_no_time_stays_no_time(given):
    # Arrange
    # Act
    text = _times.to_utc_iso(given)
    # Assert
    assert text is None


@pytest.mark.parametrize(
    ("recorded", "seen"),
    [
        ("2026-12-25T09:03:11.5+00:00", "2026-12-25 18:03:11 JST"),
        ("2026-12-25T09:03:11", "2026-12-25 09:03:11 (zone not recorded)"),
        ("not a time", "not a time"),
        (None, ""),
    ],
)
def test_a_person_reads_local_time_with_its_zone(zone, recorded, seen):
    # Arrange
    zone("Asia/Tokyo")
    # Act
    text = _times.shown(recorded)
    # Assert
    assert text == seen


# EOF
