#!/usr/bin/env python3
"""The newest run is the one that ran last, whatever zone its clock was in.

Issue #464: record times were local times without a zone, compared as texts.
A pipeline run on Tokyo time and later again on UTC kept its OLD run as the
newest: STALE_LINEAGE, "run the script again", and running it again did not
help. No clock is patched: runs are processes with their own ``TZ`` (also one
whose summer time ends within the hour); for a clock that is set back the store
gets a real clock object with that time.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

import pytest
from click.testing import CliRunner
from _zone_lab import Lab, summer_time_ends

import scitex_clew as clew
from scitex_clew import verify_chain
from scitex_clew._chain._routes import parents_of, resolve_lineage, resolve_producer
from scitex_clew._cli._main import main as clew_cli
from scitex_clew._db import get_db, reset_db
from scitex_clew._estimate import _duration_seconds
from scitex_clew._estimate_queries import _query_runs_by_path

TOKYO, UTC, NEW_YORK = "Asia/Tokyo", "UTC", "America/New_York"


@pytest.fixture
def lab(tmp_path):
    before = os.environ.get("SCITEX_CLEW_PROJECT")
    os.environ["SCITEX_CLEW_PROJECT"] = "zone-lab"
    reset_db()
    yield Lab(tmp_path / "project")
    reset_db()
    if before is None:
        os.environ.pop("SCITEX_CLEW_PROJECT", None)
    else:
        os.environ["SCITEX_CLEW_PROJECT"] = before


def _all_steps(lab, tz, **how) -> tuple[str, str]:
    return lab.run("make", tz, **how), lab.run("plot", tz, **how)


class TestZoneChangesBetweenRuns:
    def test_running_again_on_utc_clears_the_stale_lineage(self, lab):
        # Arrange: the script changes, its output bytes do not
        _all_steps(lab, TOKYO)
        lab.edit("make")
        _all_steps(lab, UTC)
        # Act
        chain = verify_chain(lab.path("b.json"), minimal=True)
        # Assert
        assert chain.is_verified

    def test_the_last_run_is_the_producer(self, lab):
        # Arrange
        lab.run("make", TOKYO)
        last = lab.run("make", UTC)
        # Act
        producer = resolve_producer(get_db(), lab.path("a.json"))
        # Assert
        assert producer == last

    def test_a_reader_on_utc_gets_the_parent_that_ran_on_tokyo_time(self, lab):
        # Arrange: to UTC readers the Tokyo run looked nine hours in the future
        lab.run("make", UTC)
        parent = lab.run("make", TOKYO)
        child = lab.run("plot", UTC)
        # Act
        parents = parents_of(get_db(), child)
        # Assert
        assert parents == [parent]

    def test_a_container_on_utc_clears_the_stale_lineage_of_a_tokyo_host(self, lab):
        # Arrange
        _all_steps(lab, UTC)
        lab.edit("make")
        lab.run("make", TOKYO)
        lab.run("plot", UTC)
        # Act
        chain = verify_chain(lab.path("b.json"), minimal=True)
        # Assert
        assert chain.is_verified

    def test_a_reader_is_not_given_a_run_that_came_after_it(self, lab):
        # Arrange: read on Tokyo time, then the same bytes written again on UTC
        parent = lab.run("make", TOKYO)
        child = lab.run("plot", TOKYO)
        lab.run("make", UTC)
        # Act
        parents = parents_of(get_db(), child)
        # Assert
        assert parents == [parent]

    def test_two_machines_in_different_zones_share_one_order(self, lab):
        # Arrange
        lab.run("make", TOKYO, host="tokyo-1")
        last = lab.run("make", NEW_YORK, host="ny-1")
        # Act
        producer = resolve_producer(get_db(), lab.path("a.json"))
        # Assert
        assert producer == last


class TestOldRecordsWithoutAZone:
    @pytest.mark.parametrize("tz", [TOKYO, UTC, NEW_YORK])
    def test_one_new_run_settles_a_store_with_old_records_of_two_zones(self, lab, tz):
        # Arrange
        _all_steps(lab, TOKYO, old=True)
        _all_steps(lab, UTC, old=True)
        lab.edit("make")
        _all_steps(lab, tz)
        # Act
        chain = verify_chain(lab.path("b.json"), minimal=True)
        # Assert
        assert (chain.is_verified, chain.order_notes) == (True, [])

    @pytest.mark.parametrize("tz", [TOKYO, UTC])
    def test_strict_verification_passes_after_one_new_run(self, lab, tz):
        # Arrange
        _all_steps(lab, TOKYO, old=True)
        _all_steps(lab, UTC, old=True)
        lab.edit("make")
        _all_steps(lab, tz)
        with clew.project_root(lab.root):
            clew.add_claim(
                lab.path("paper.tex"), "value", 1, "8",
                source_file=lab.path("b.json"), source_keys={".": "/n"},
            )  # fmt: skip
            # Act
            result = clew.verify_all_claims(strict=True)
        # Assert
        assert (result.exit_name, result.verified) == ("OK", 1)

    @pytest.mark.parametrize("order", [(TOKYO, UTC), (UTC, NEW_YORK)])
    def test_the_store_knows_the_order_of_two_old_runs(self, lab, order):
        # Arrange
        lab.run("make", order[0], old=True)
        last = lab.run("make", order[1], old=True)
        # Act
        chain = verify_chain(lab.path("a.json"), minimal=True)
        # Assert
        assert ([r.session_id for r in chain.runs], chain.order_notes) == ([last], [])

    def test_the_text_of_an_old_record_is_left_alone(self, lab):
        # Arrange
        sid = lab.run("make", TOKYO, old=True)
        # Act
        stored = get_db().get_run(sid)["started_at"]
        # Assert
        assert datetime.fromisoformat(stored).tzinfo is None

    def test_runs_are_listed_newest_first_page_by_page(self, lab):
        # Arrange
        zones = (TOKYO, NEW_YORK, UTC, TOKYO)
        ran = [lab.run("make", tz, old=i < 2) for i, tz in enumerate(zones)]
        # Act
        pages = [get_db().list_runs(limit=1, offset=i) for i in range(4)]
        # Assert
        assert [page[0]["session_id"] for page in pages] == ran[::-1]


def _imported_run(db, sid: str, path: str, at: str) -> None:
    """A run whose rows were copied from another store: every field in one write."""
    from scitex_dev.store import ANY_REVISION

    db._runs.put(
        {"session_id": sid, "script_path": "/x.py", "started_at": at,
         "finished_at": at, "status": "success"},
        expected_revision=ANY_REVISION,
    )  # fmt: skip
    db._file_hashes.put(
        {"session_id": sid, "file_path": path, "role": "output", "hash": "h1",
         "recorded_at": at},
        expected_revision=ANY_REVISION,
    )  # fmt: skip


class TestRunsWithoutAUsableStart:
    """Such a run stands last in the list, and hides no other run."""

    #: the last two are placeholders: no date in every zone
    STARTS = ("", "not a time", "0001-01-01T00:00:00", "9999-12-31T23:59:59")

    def _pages(self, size: int, total: int) -> list[str]:
        pages = [
            get_db().list_runs(limit=size, offset=i) for i in range(0, total, size)
        ]
        return [r["session_id"] for page in pages for r in page]

    @pytest.mark.parametrize("size", [1, 2, 10])
    def test_a_run_that_was_only_finished_is_listed_last(self, lab, size):
        # Arrange: the record of its start never reached the store
        ran = [lab.run("make", tz) for tz in (UTC, TOKYO)]
        get_db().finish_run("only-finished")
        # Act
        listed = self._pages(size, 3)
        # Assert
        assert listed == [*ran[::-1], "only-finished"]

    @pytest.mark.parametrize("size", [1, 2, 10])
    def test_an_unreadable_start_is_listed_last(self, lab, size):
        # Arrange: as a text it is greater than every date
        ran = [lab.run("make", tz) for tz in (UTC, TOKYO)]
        _imported_run(get_db(), "unreadable", lab.path("z.json"), "not a time")
        # Act
        listed = self._pages(size, 3)
        # Assert
        assert listed == [*ran[::-1], "unreadable"]

    @pytest.mark.parametrize("size", [1, 2, 10])
    def test_every_run_is_listed_once_whatever_the_starts_are(self, lab, size):
        # Arrange
        db, sids = get_db(), {"only-finished", lab.run("make", UTC)}
        db.finish_run("only-finished")
        for i, start in enumerate(self.STARTS):
            _imported_run(db, f"start-{i}", lab.path("z.json"), start)
            sids.add(f"start-{i}")
        # Act
        listed = self._pages(size, len(sids))
        # Assert
        assert sorted(listed) == sorted(sids)


class TestAnOrderNobodyKnows:
    def test_the_check_says_that_the_order_is_not_certain(self, lab):
        # Arrange: two copied old records, three hours apart, zones unknown
        db, path = get_db(), lab.path("a.json")
        _imported_run(db, "one", path, "2026-12-01T10:00:00")
        _imported_run(db, "two", path, "2026-12-01T13:00:00")
        # Act
        chain = verify_chain(path)
        # Assert
        assert "not certain" in "".join(chain.order_notes)

    def test_the_lineage_names_the_input_in_doubt(self, lab):
        # Arrange
        db, path = get_db(), lab.path("a.json")
        _imported_run(db, "one", path, "2026-12-01T10:00:00")
        _imported_run(db, "two", path, "2026-12-01T13:00:00")
        db.add_run("reader", script_path="/y.py")
        db.add_file_hash("reader", path, "h1", "input")
        # Act
        lineage = resolve_lineage(["reader"], db=db)
        # Assert
        assert lineage.uncertain_order == [("reader", path)]

    def _two_claims(self, lab, doubtful: str, claims=("a", "b")) -> None:
        """Claims on ``a.json`` and ``b.json``; the runs of one are in doubt."""
        db = get_db()
        for name in ("a", "b"):
            (lab.root / f"{name}.json").write_text("1")
            for hour in ("10", "13") if name == doubtful else ("10",):
                at = f"2026-12-01T{hour}:00:00"
                _imported_run(db, f"{name}{hour}", lab.path(f"{name}.json"), at)
        for cid in claims:
            source = lab.path(f"{cid[0]}.json")
            clew.add_claim("p.tex", "text", 1, "v", source, claim_id=cid)

    @pytest.mark.parametrize("doubtful", ["a", "b"])
    def test_a_check_of_all_claims_tells_only_the_claim_in_doubt(self, lab, doubtful):
        # Arrange
        self._two_claims(lab, doubtful)
        # Act
        result = clew.verify_all_claims()
        # Assert
        assert [c.claim_id for c in result.claims if c.order_not_certain] == [doubtful]

    def test_the_text_of_a_check_names_a_file_once(self, lab, caplog):
        # Arrange: three claims rest on the file in doubt
        self._two_claims(lab, "a", claims=("a1", "a2", "a3", "b"))
        caplog.clear()
        # Act
        shown = CliRunner().invoke(clew_cli, ["verify"]).output
        # Assert
        assert ((shown + caplog.text).count("is not certain"), "3 claims" in shown) == (
            1,
            True,
        )

    def test_a_second_check_in_the_same_process_says_it_again(self, lab):
        # Arrange
        db, path = get_db(), lab.path("a.json")
        _imported_run(db, "one", path, "2026-12-01T10:00:00")
        _imported_run(db, "two", path, "2026-12-01T13:00:00")
        first = verify_chain(path)
        # Act
        second = verify_chain(path)
        # Assert
        assert second.order_notes == first.order_notes != []

    def test_records_more_than_a_day_apart_are_in_a_known_order(self, lab):
        # Arrange
        db, path = get_db(), lab.path("a.json")
        _imported_run(db, "two", path, "2026-12-03T13:00:00")
        _imported_run(db, "one", path, "2026-12-01T10:00:00")
        # Act
        chain = verify_chain(path)
        # Assert
        assert ([r.session_id for r in chain.runs], chain.order_notes) == (["two"], [])


def _recorded(db, sid: str, path: str, role: str, at: str) -> None:
    db.add_run(sid, script_path=f"/{sid}.py")
    db.add_file_hash(sid, path, "h1", role, recorded_at=at)


class TestSummerTimeEnds:
    """One hour happens twice: the clock shows it at +02:00, then at +01:00."""

    def test_the_run_after_the_change_is_the_newer_one(self, lab):
        # Arrange
        lab.run("make", summer_time_ends(30))
        last = lab.run("make", summer_time_ends(-1))
        # Act
        producer = resolve_producer(get_db(), lab.path("a.json"))
        # Assert
        assert producer == last

    def test_a_reader_after_the_change_keeps_its_parent(self, lab):
        # Arrange
        parent = lab.run("make", summer_time_ends(30))
        child = lab.run("plot", summer_time_ends(-1))
        # Act
        parents = parents_of(get_db(), child)
        # Assert
        assert parents == [parent]

    def test_a_run_that_lives_through_the_change_states_both_offsets(self, lab):
        # Arrange
        from scitex_clew._core._times import Stamp

        db = get_db()
        db.add_run("s", script_path="/x.py")
        zone = timezone(db._opened["s"].moment.utcoffset() + timedelta(hours=1))
        db._opened["s"] = Stamp(datetime.now(timezone.utc), zone)
        # Act
        db.finish_run("s")
        # Assert
        assert (
            len(json.loads(db.get_run("s")["metadata"])["clew_clock"]["utc_offsets"])
            == 2
        )


class TestOlderVersionsShareTheStore:
    """Clew <= 0.75.1 compares these texts with its own, which name no zone."""

    def test_every_time_column_stays_local_time_without_a_zone(self, lab):
        # Arrange
        from scitex_clew._core._times import is_naive

        lab.run("make", TOKYO)
        child = lab.run("plot", UTC)
        db = get_db()
        db.record_verification(child, "L1", "verified")
        rows = {
            "started_at": db._runs.rows(),
            "finished_at": db._runs.rows(),
            "recorded_at": [*db._file_hashes.rows(), *db._session_parents.rows()],
            "verified_at": db._verifications.rows(),
        }
        # Act
        naive = {name: {is_naive(r.values[name]) for r in rows[name]} for name in rows}
        # Assert
        assert naive == dict.fromkeys(rows, {True})

    def test_the_clock_of_a_run_is_in_its_metadata(self, lab):
        # Arrange
        sid = lab.run("make", TOKYO)
        # Act
        clock = json.loads(get_db().get_run(sid)["metadata"])["clew_clock"]
        # Assert
        assert (clock["utc_offsets"], clock["started_at"][-6:]) == ([32400], "+00:00")


def _set_clock(db, at: datetime) -> None:
    """Give the store's writer a real clock that shows ``at``."""
    from scitex_dev.store import HybridLogicalClock

    for store in (db._runs._store, db._file_hashes._store):
        store.clock = HybridLogicalClock(store.node, time_source=at.timestamp)


class TestClockIsSetBack:
    """One machine, one zone, the clock corrected by half an hour."""

    BEFORE = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    AFTER = BEFORE - timedelta(minutes=30)

    def _record(self, db, sid, path, role, at) -> None:
        from scitex_dev.store import ANY_REVISION

        from scitex_clew._core._times import clock_record, stamp_of

        _set_clock(db, at)
        stamp = stamp_of(at - timedelta(seconds=1))
        db._runs.put(
            {"session_id": sid, "script_path": f"/{sid}.py", "started_at": str(stamp),
             "status": "success", "metadata": json.dumps({"clew_clock": clock_record(stamp)})},
            expected_revision=ANY_REVISION,
        )  # fmt: skip
        db.add_file_hash(sid, path, "h1", role, recorded_at=stamp)

    def test_the_run_written_later_is_the_newer_one(self, lab):
        # Arrange
        db, path = get_db(), lab.path("a.json")
        self._record(db, "first", path, "output", self.BEFORE)
        self._record(db, "second", path, "output", self.AFTER)
        # Act
        chain = verify_chain(path)
        # Assert
        assert ([r.session_id for r in chain.runs], chain.order_notes) == (
            ["second"],
            [],
        )

    def test_a_reader_after_the_correction_keeps_its_parent(self, lab):
        # Arrange
        db, path = get_db(), lab.path("a.json")
        self._record(db, "maker", path, "output", self.BEFORE)
        self._record(db, "reader", path, "input", self.AFTER)
        # Act
        parents = parents_of(db, "reader")
        # Assert
        assert parents == ["maker"]


class TestTwoRunsAtTheSameTime:
    def test_a_row_written_late_does_not_become_the_newer_record(self, lab):
        # Arrange: "early" recorded first, but its queue was written last
        db, path = get_db(), lab.path("a.json")
        now = datetime.now(timezone.utc)
        ago = [(now - timedelta(seconds=s)).isoformat() for s in (20, 10)]
        _recorded(db, "late", path, "output", ago[1])
        _recorded(db, "early", path, "output", ago[0])
        # Act
        producer = resolve_producer(db, path)
        # Assert
        assert producer == "late"


class TestDurations:
    def test_a_change_of_zone_during_a_run_is_no_time(self, lab):
        # Arrange: Clew 0.75.1 wrote these texts; the run took two minutes
        from scitex_dev.store import ANY_REVISION

        db, start = get_db(), datetime(2026, 12, 25, 9, 0, tzinfo=timezone.utc)
        end = start + timedelta(minutes=2)
        _set_clock(db, start)
        db._runs.put(
            {"session_id": "s", "script_path": "/x.py", "status": "running",
             "started_at": "2026-12-25T18:00:00"},
            expected_revision=ANY_REVISION,
        )  # fmt: skip
        _set_clock(db, end)
        db._runs.put(
            {
                "session_id": "s",
                "status": "success",
                "finished_at": "2026-12-25T09:02:00",
            },
            expected_revision=ANY_REVISION,
        )
        (run,) = _query_runs_by_path(db, "/x.py")
        # Act
        seconds = _duration_seconds(run["started_at"], run["finished_at"])
        # Assert
        assert seconds == 120

    def test_a_run_over_the_end_of_summer_time_has_its_true_length(self):
        # Arrange
        start, end = "2026-10-25T02:50:00+02:00", "2026-10-25T02:10:00+01:00"
        # Act
        seconds = _duration_seconds(start, end)
        # Assert
        assert seconds == 20 * 60


class TestWhatReadersOutsideGet:
    def test_an_old_time_goes_out_with_its_offset(self, lab):
        # Arrange
        from scitex_clew._db._order import moment_text

        sid = lab.run("make", TOKYO, old=True)
        before = datetime.now(timezone.utc)
        # Act
        text = moment_text(get_db().get_run(sid)["started_at"])
        # Assert
        assert abs(before - datetime.fromisoformat(text)) < timedelta(minutes=5)


# EOF
