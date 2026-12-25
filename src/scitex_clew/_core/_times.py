#!/usr/bin/env python3
"""The one place where a time is written into a record, and read back.

A time column of the store holds LOCAL TIME WITHOUT ITS ZONE, and it stays so:
several versions of Clew share one store, and Clew up to 0.75.1 stops with a
TypeError when it compares such a text with one that names an offset.

But that text alone does not name a moment: after a change of the machine's
zone, or in the hour that repeats when summer time ends, a later run carries an
"older" text. So a run also records the moment it started and the offset(s) its
clock had, in its metadata (:func:`clock_record`); :mod:`scitex_clew._db._order`
turns every time of that run into a moment with it.

* Writing into a record: :func:`local_stamp` (now), :func:`stamp_of` (a file's
  time, a time given by a person). A :class:`Stamp` is the text for the column
  and knows its moment while the process lives. Nothing else in the package may
  stamp a record; ``test__times.py`` refuses a ``datetime.now()`` without a zone.
* Writing into a file for readers outside: :func:`now_iso`, :func:`to_utc_iso`,
  UTC with the offset written out.
* Reading: :func:`epoch_us`, :func:`is_naive`. Never compare the texts. Which
  of two RECORDS is the newer one is a question for the store
  (:mod:`scitex_clew._db._order`), not for two texts alone.
* Showing: :func:`shown`, in the reader's own zone, which is named.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

__all__ = [
    "CLOCK_KEY",
    "Stamp",
    "clock_record",
    "epoch_us",
    "is_naive",
    "iso_of_epoch",
    "local_stamp",
    "naive_us",
    "now_iso",
    "parse",
    "shown",
    "stamp_of",
    "to_utc_iso",
]

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_MICROSECOND = timedelta(microseconds=1)

#: ``runs.metadata`` key of :func:`clock_record`.
CLOCK_KEY = "clew_clock"


def _utc_text(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def now_iso() -> str:
    """This moment for a reader outside: UTC, offset written out."""
    return _utc_text(datetime.now(timezone.utc))


def iso_of_epoch(seconds: float) -> str:
    """An epoch time (``st_mtime``) for a reader outside: UTC, offset written out."""
    return _utc_text(datetime.fromtimestamp(seconds, timezone.utc))


class Stamp(str):
    """The text for a time column (local, no zone) that knows its ``moment``."""

    moment: datetime

    def __new__(cls, moment: datetime, zone: timezone | None = None) -> Stamp:
        local = moment.astimezone(zone)
        out = super().__new__(cls, local.replace(tzinfo=None).isoformat())
        out.moment = local
        return out

    def __reduce__(self):  # a pickled or copied one is the plain text
        return str, (str(self),)

    @property
    def offset_s(self) -> int:
        """Seconds east of UTC of the clock that shows this text."""
        return int(self.moment.utcoffset().total_seconds())


def local_stamp() -> Stamp:
    """This moment, for a time column."""
    return Stamp(datetime.now(timezone.utc))


def stamp_of(value: Any, *, offset_s: int | None = None) -> Stamp | None:
    """A given time (see :func:`to_utc_iso`), for a time column.

    ``offset_s``: the clock of the run it belongs to (default: this machine's).
    """
    if isinstance(value, Stamp):
        return value
    text = to_utc_iso(value)
    if text is None:
        return None
    zone = None if offset_s is None else timezone(timedelta(seconds=offset_s))
    return Stamp(parse(text), zone)


def clock_record(started_at: Stamp, *others: Stamp | None) -> dict[str, Any]:
    """What a run's metadata says about its clock (:data:`CLOCK_KEY`).

    ``started_at`` in UTC with its offset, and ``utc_offsets``: the seconds east
    of UTC of the clock behind the run's time columns, that of ``started_at``
    first; more than one when it changed during the run.
    """
    offsets = [s.offset_s for s in (started_at, *others) if s is not None]
    return {
        "started_at": _utc_text(started_at.moment),
        "utc_offsets": list(dict.fromkeys(offsets)),
    }


def parse(text: Any) -> datetime | None:
    """``text`` as a datetime (with its zone, when it names one), or None.

    None too in the years 1 and 9999: such a date is a placeholder, and in
    another zone it may be no date at all.
    """
    if isinstance(text, datetime):
        return text
    if not isinstance(text, str) or not text.strip():
        return None
    text = str(text).strip()
    if text.endswith(("Z", "z")):  # read by Python itself only since 3.11
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return None if moment.year in (1, 9999) else moment


def is_naive(text: Any) -> bool:
    """True for a readable time that names no zone (a record of Clew <= 0.75.1)."""
    moment = parse(text)
    return moment is not None and moment.tzinfo is None


def naive_us(text: Any) -> int | None:
    """Microseconds since 1970 of the clock face alone, whatever the zone was."""
    moment = parse(text)
    if moment is None:
        return None
    return (moment.replace(tzinfo=timezone.utc) - _EPOCH) // _MICROSECOND


def epoch_us(text: Any) -> int | None:
    """Microseconds since 1970 (UTC); a time without a zone is taken as local here."""
    moment = text.moment if isinstance(text, Stamp) else parse(text)
    if moment is None:
        return None
    return (moment.astimezone(timezone.utc) - _EPOCH) // _MICROSECOND


def to_utc_iso(value: Any) -> str | None:
    """A time given by a person or a file: UTC, offset written out.

    Epoch seconds, a datetime or ISO 8601. A time without a zone is taken as
    local time of this machine. None or an empty text gives None.

    Raises
    ------
    ValueError
        ``value`` is not a time.
    """
    if value is None:
        return None
    if not isinstance(value, datetime):
        text = str(value).strip()
        if not text:
            return None
        try:
            return iso_of_epoch(float(text))
        except ValueError:
            pass
        value = parse(text)
        if value is None:
            raise ValueError(f"unreadable time {text!r}")
    return _utc_text(value)


def shown(text: Any) -> str:
    """A recorded time for a person: local time, its zone named.

    ``2026-12-25 18:03:11 JST``. An old record that names no zone says so; a
    text that is not a time is shown as it is.
    """
    moment = parse(text)
    if moment is None:
        return str(text or "")
    if moment.tzinfo is None:
        return f"{moment:%Y-%m-%d %H:%M:%S} (zone not recorded)"
    local = moment.astimezone()
    return f"{local:%Y-%m-%d %H:%M:%S} {local.tzname()}"


# EOF
