#!/usr/bin/env python3
"""Which of two records is the newer one.

THE FAULT THIS REPLACES
-----------------------
The order was the order of the ``recorded_at`` TEXTS: local times without a
zone. After a change of the zone, at the end of summer time, or between two
machines, the older run counted as the newest. The texts stay as they are,
because older versions of Clew share the store (:mod:`scitex_clew._core._times`);
only they no longer decide.

WHAT IS KNOWN ABOUT A ROW
-------------------------
* The clock of its run (``runs.metadata``, written since 0.76): the moment the
  run started and the offset(s) of its clock. Text minus offset is a moment.
* ``_field_hlc[recorded_at]``: the UTC moment (``wall``) at which the store
  wrote this very text, whatever the zone and the version of Clew. The text was
  taken before it.
* ``_origin`` / ``_seq``: the machine that wrote the row and the running
  number of that write there. It comes from the database and owes nothing to a
  clock. It counts as the number of THIS record only while nothing else in the
  row was written later.

HOW THE ORDER IS DECIDED
------------------------
1. One machine whose clock was set back (its running numbers go up, its write
   moments go down): the running number decides.
2. Else the moments decide. A run of an older version says nothing about its
   clock, but its ``started_at`` was written at once: the distance between that
   text and the write moment IS the offset it had (:func:`clock_of_run`).
3. An old run whose row was copied later (an import, an adopted worktree, a
   declared offline run) is looked up where it was copied from, when that is in
   the same store. Else it says only "within about a day". When it overlaps with
   the other record the order is NOT CERTAIN: a guess is used (local time of
   this machine), and Clew says so (:func:`say_uncertain`).

The running number is not used where 2 decides: a run queues its rows and
writes them up to half a minute later, so of two runs at the same time the
later writer is not always the later recorder. Their stamps tell.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from .._core._logging import getLogger
from .._core._times import (
    CLOCK_KEY,
    Stamp,
    epoch_us,
    is_naive,
    iso_of_epoch,
    naive_us,
    parse,
)

logger = getLogger(__name__)

__all__ = [
    "Choice",
    "RecordTime",
    "RecordedAt",
    "RunClock",
    "choose_newest",
    "clock_of_run",
    "moment_text",
    "newest_first",
    "say_uncertain",
    "seconds_between",
    "time_of",
    "time_of_row",
    "westmost_text",
]

_SECOND = 1_000_000
_MINUTE = 60 * _SECOND

#: Every offset in use, in microseconds east of UTC.
_OFFSETS = tuple(
    m * _MINUTE
    for m in (
        *range(-12 * 60, 14 * 60 + 1, 60),
        -570, -210, -150, 210, 270, 330, 345, 390, 525, 570, 630, 765, 825,
    )
)  # fmt: skip
_WESTMOST, _EASTMOST = min(_OFFSETS), max(_OFFSETS)
#: A stamp written to the store within this time was written "at once".
_AT_ONCE = 90 * _SECOND
_LONG_AGO, _NEVER = float("-inf"), float("inf")


@dataclass(frozen=True)
class RecordTime:
    """When a record was made: between ``lo`` and ``hi`` (microseconds, UTC).

    Equal bounds are a known moment; ``best`` is the value to sort by.
    ``origin`` / ``seq`` are the store's running number, None when the store
    has none for this record. ``unstated``: no time was given at all, so the
    caller's own order stands.
    """

    lo: float
    hi: float
    best: float
    wall: float | None = None
    origin: str | None = None
    seq: float | None = None
    unstated: bool = False
    #: The clock of ``origin`` was set back before this record was written.
    after_set_back: bool = False

    @property
    def exact(self) -> bool:
        return self.lo == self.hi

    @property
    def key(self) -> tuple[float, float]:
        return self.best, -1 if self.seq is None else self.seq


class RecordedAt(str):
    """A stored time text that also carries what the store knows (``when``).

    It IS the stored text everywhere: in JSON, compared for equality, in a
    message. Only the functions of this module look at ``when``.
    """

    when: RecordTime

    def __new__(cls, text: str, when: RecordTime) -> RecordedAt:
        out = super().__new__(cls, text)
        out.when = when
        return out

    def __reduce__(self):  # a pickled or copied one is the plain text
        return str, (str(self),)

    @classmethod
    def being_recorded(cls, stamp: Stamp, origin: str) -> RecordedAt:
        """The time of a row this process is writing now.

        It has no running number yet; the one it will get is higher than any
        the store has seen from this machine.
        """
        at, wall = epoch_us(stamp), time.time_ns() // 1_000
        return cls(stamp, RecordTime(at, at, at, wall, origin, _NEVER))


@dataclass(frozen=True)
class RunClock:
    """The offset(s) from UTC the clock of a run had, in microseconds.

    None at all = not known. ``running``: the run has not ended, so its clock
    may have changed since.
    """

    offsets: tuple[int, ...] = ()
    running: bool = False


def _of_text(text: Any, wall: int | None, clock: RunClock | None) -> RecordTime:
    """``clock``: that of the run which took the time; None = no run to ask."""
    if text is None:
        return RecordTime(_LONG_AGO, _NEVER, _LONG_AGO, wall, unstated=True)
    moment = parse(text)
    if moment is None:
        return RecordTime(_LONG_AGO, _NEVER, _LONG_AGO, wall)
    latest = _NEVER if wall is None else wall
    if moment.tzinfo is not None:
        at = min(epoch_us(text), latest)
        return RecordTime(at, at, at, wall)
    face = naive_us(text)
    offsets = () if clock is None else clock.offsets
    own = None if wall is None else _offset(face, wall)
    if own is not None and (clock is None or (len(offsets) > 1 and own in offsets)):
        offsets = (own,)  # summer time began or ended during the run
    elif own is not None and offsets and clock.running and own not in offsets:
        offsets = (*offsets, own)  # written very late, or the clock has changed
    if offsets:
        lo, hi = face - max(offsets), face - min(offsets)
    else:
        lo, hi = face - _EASTMOST, face - _WESTMOST
    hi = min(hi, latest)
    lo = min(lo, hi)
    return RecordTime(lo, hi, min(max(epoch_us(text), lo), hi), wall)


def _offset(face: int, wall: int) -> int | None:
    """The zone offset of a clock face that was written to the store at once."""
    return next((o for o in _OFFSETS if 0 <= wall - (face - o) <= _AT_ONCE), None)


def _stated_clock(values: dict) -> tuple[int, ...]:
    """The offsets a run states itself (``clock_record``), () when it does not.

    They count only while they fit ``started_at``: an older version of Clew may
    have written the row again.
    """
    raw = values.get("metadata")
    if not raw or CLOCK_KEY not in raw:
        return ()
    try:
        stated = json.loads(raw)[CLOCK_KEY]
        offsets = tuple(int(s) * _SECOND for s in stated["utc_offsets"])
        began = naive_us(values.get("started_at")) - epoch_us(stated["started_at"])
    except (ValueError, KeyError, TypeError):
        return ()
    return offsets if offsets and began == offsets[0] else ()


def clock_of_run(row) -> RunClock:
    """The clock of a run, from its row (rules 2 and 3 of the module doc)."""
    values, written = row.values, row.field_hlc
    running = not values.get("finished_at")
    stated = _stated_clock(values)
    if stated:
        return RunClock(stated, running)
    start, finish = written.get("started_at"), written.get("finished_at")
    # A row copied as a whole has both of its times written in one go: that
    # write says nothing about the zone in which they were taken.
    if start is None or (start == finish and not running):
        return RunClock()
    if not is_naive(values.get("started_at")):
        return RunClock()
    first = _offset(naive_us(values["started_at"]), start.wall_us)
    if first is None:
        return RunClock()
    if finish is None or not is_naive(values.get("finished_at")):
        return RunClock((first,), running)
    last = _offset(naive_us(values["finished_at"]), finish.wall_us)
    return RunClock((first,) if last in (None, first) else (first, last))


def time_of_row(row, name: str, clock: RunClock | None) -> RecordTime:
    """The :class:`RecordTime` of the time column ``name`` of a store row."""
    stamp = row.field_hlc.get(name)
    when = _of_text(row.values.get(name), stamp.wall_us if stamp else None, clock)
    if stamp is not None and stamp == row.hlc:
        when = replace(when, origin=row.origin, seq=row.seq)
    return when


def time_of(value: Any) -> RecordTime:
    """The :class:`RecordTime` of a ``recorded_at`` / ``started_at`` value."""
    when = getattr(value, "when", None)
    if when is not None:
        return when
    if isinstance(value, Stamp):
        at = epoch_us(value)
        return RecordTime(at, at, at)
    return _of_text(value, None, RunClock())


def _place(times: Sequence[RecordTime]) -> list[RecordTime]:
    """``times`` with each clock that was set back put right (rule 1)."""
    out = list(times)
    by_origin: dict[str | None, list[int]] = {}
    for i, when in enumerate(out):
        if when.seq is not None and when.wall is not None:
            by_origin.setdefault(when.origin, []).append(i)
    for indices in by_origin.values():
        reached = _LONG_AGO
        for i in sorted(indices, key=lambda i: out[i].seq):
            when = out[i]
            if when.wall < reached and when.wall - when.lo <= _AT_ONCE:
                out[i] = replace(when, hi=reached, best=reached, after_set_back=True)
            reached = max(reached, when.wall)
    return out


def _numbered(a: RecordTime, b: RecordTime) -> bool:
    """Whether the running number, not the clock, orders these two."""
    return (
        a.origin is not None
        and a.origin == b.origin
        and (a.after_set_back or b.after_set_back)
    )


def _surely_ordered(a: RecordTime, b: RecordTime) -> bool:
    """Whether the order of two (placed) times is known, not guessed."""
    if a.unstated or b.unstated or _numbered(a, b):
        return True
    return a.hi < b.lo or b.hi < a.lo


def _after(a: RecordTime, b: RecordTime) -> bool:
    return a.key > b.key if _numbered(a, b) else a.best > b.best


def newest_first(items: Iterable[Any], when: Callable[[Any], RecordTime]) -> list:
    """``items``, the newest first; of equal times the first given stays first."""
    items = list(items)
    placed = _place([when(item) for item in items])
    order = sorted(range(len(items)), key=lambda i: placed[i].key, reverse=True)
    return [items[i] for i in order]


@dataclass(frozen=True)
class Choice:
    """The newest record that qualifies, and whether that is certain.

    ``rivals``: the sessions that may be the right ones instead. ``certain`` is
    False with no rivals when the chosen one may have come too late.
    """

    session_id: str | None
    certain: bool = True
    rivals: tuple[str, ...] = ()


def choose_newest(records: Sequence[dict], *, before: Any = None) -> Choice:
    """The newest of ``records`` (``session_id`` / ``recorded_at``).

    ``before``: only a record made no later than this time qualifies (None: any).
    """
    placed = _place(
        [time_of(r.get("recorded_at")) for r in records] + [time_of(before)]
    )
    limit = placed.pop()
    late, in_doubt, best = set(), set(), None
    for i, when in enumerate(placed):
        if before is not None:
            if when.best != limit.best and not _surely_ordered(when, limit):
                in_doubt.add(i)
            if _after(when, limit):
                late.add(i)
                continue
        if best is None or placed[best].key < when.key:
            best = i
    chosen = None if best is None else records[best].get("session_id")
    rivals: list[str] = []
    for i, when in enumerate(placed):
        sid = records[i].get("session_id")
        if i == best or sid == chosen or sid in rivals:
            continue
        if i in late:
            possible = i in in_doubt
        else:
            possible = not _surely_ordered(when, placed[best])
        if possible:
            rivals.append(sid)
    return Choice(chosen, not rivals and best not in in_doubt, tuple(rivals))


def seconds_between(start: Any, end: Any) -> float | None:
    """Seconds from ``start`` to ``end``, or None when they cannot be told."""
    a, b = time_of(start), time_of(end)
    if a.exact and b.exact:
        return (b.hi - a.hi) / _SECOND
    if is_naive(start) and is_naive(end):  # one run, one clock
        return (naive_us(end) - naive_us(start)) / _SECOND
    return None


def westmost_text(moment: float) -> str:
    """The local time text at ``moment`` (microseconds, UTC) in the westmost zone."""
    since = datetime(1970, 1, 1) + timedelta(microseconds=moment + _WESTMOST)
    return since.isoformat()


def moment_text(value: Any) -> str | None:
    """A recorded time for a reader outside: with its offset, where that is known.

    An old time whose zone the store can tell is given in UTC, so a reader that
    sorts the texts gets the right order too. Else the text is given as stored.
    """
    if value is None:
        return None
    when = time_of(value)
    if is_naive(value) and when.exact:
        return iso_of_epoch(when.hi / _SECOND)
    return str(value)


#: Files already spoken of in the log of this process.
_said: set[str] = set()


def say_uncertain(db, path: str, choice: Choice) -> None:
    """Say that the order behind ``choice`` is not certain (in the log once per file).

    A pass that collects notes (``PassRecords.order_notes``) also gets it, so
    that the result of a check carries it. A pass whose caller shows the notes
    itself (``reports_notes``) logs nothing.
    """
    if choice.certain:
        return
    others = ", ".join(choice.rivals)
    if choice.session_id is None:
        what = f"run {others} wrote it, perhaps after it was read; no run was taken"
    elif not choice.rivals:
        what = (
            f"run {choice.session_id} was taken as its source, but may have "
            "written it only after it was read"
        )
    else:
        what = f"run {choice.session_id} was taken as the newest, it may be {others}"
    note = (
        f"the order of the runs behind {path} is not certain: {what}. Their "
        "record times name no time zone, or are equal. Run the script that "
        "writes this file again to settle it."
    )
    notes = getattr(db, "order_notes", None)
    if isinstance(notes, list) and note not in notes:
        notes.append(note)
    if path not in _said and not getattr(db, "reports_notes", False):
        _said.add(path)
        logger.warning(f"clew: {note}")


# EOF
