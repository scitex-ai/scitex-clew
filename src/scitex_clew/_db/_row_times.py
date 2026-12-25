#!/usr/bin/env python3
"""Rows of the store in the order they were recorded (:class:`RowTimesMixin`).

The rule is in :mod:`._order`. This part fetches what the rule needs: the run
of each row, whose clock says which moment a time column means.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import timedelta
from typing import Any

from .._core._times import Stamp, is_naive, parse
from ._order import (
    RecordedAt,
    RunClock,
    _of_text,
    clock_of_run,
    newest_first,
    time_of,
    time_of_row,
)
from ._schema import resolve_node_id

__all__ = ["RowTimesMixin"]

#: How far the texts of two times can be apart although the moments are equal
#: (from 12 h west to 14 h east of UTC).
_TEXT_SLACK = timedelta(hours=26)


#: More runs than this are asked for in one query, fewer one by one: a run is
#: found by its key at once, a search reads the whole table.
_ONE_BY_ONE = 20


class RowTimesMixin:
    """Requires ``self._runs`` (a Store) and ``self._clocks`` (a dict)."""

    def _clocks_of(self, session_ids: Iterable[str]) -> dict[str, RunClock | None]:
        """``{session: its clock}``; None for a session without a run."""
        from scitex_dev.store import Query, is_in

        wanted = {sid for sid in session_ids if sid}
        missing = sorted(wanted - self._clocks.keys())
        if len(missing) > _ONE_BY_ONE:
            query = Query().where(is_in("session_id", missing)).with_hidden()
            rows = self._runs.search(query)
        else:
            rows = [r for sid in missing if (r := self._runs.get((sid,))) is not None]
        found = {}
        for row in rows:
            sid, clock = row.values["session_id"], clock_of_run(row)
            found[sid] = clock
            if not clock.running:
                self._clocks[sid] = clock  # a closed run stays as it is
        return {sid: found.get(sid, self._clocks.get(sid)) for sid in wanted}

    def clock_of(self, session_id: str) -> RunClock | None:
        """The clock of one run, None when there is no such run."""
        return self._clocks_of([session_id]).get(session_id)

    def times_of(self, rows, name: str = "recorded_at") -> list[RecordedAt | None]:
        """The time ``name`` of each file or parent row, with its place in the order."""
        clocks = self._clocks_of(
            r.values.get("session_id") for r in rows if is_naive(r.values.get(name))
        )
        return [
            None
            if (text := r.values.get(name)) is None
            else RecordedAt(
                text, time_of_row(r, name, clocks.get(r.values.get("session_id")))
            )
            for r in rows
        ]

    def time_being_recorded(self, session_id: str, text: str | None):
        """The time of a row this process is about to write for ``session_id``."""
        if text is None:
            return None
        if isinstance(text, Stamp):
            return RecordedAt.being_recorded(text, resolve_node_id())
        clock = self.clock_of(session_id)  # a run that is recovered from its journal
        return RecordedAt(text, _of_text(text, None, clock or RunClock()))

    def newest_rows_first(self, rows, name: str = "recorded_at") -> list[tuple]:
        """``[(row, its RecordedAt), ...]``, the newest record first."""
        pairs = list(zip(rows, self.times_of(rows, name)))
        return newest_first(pairs, when=lambda pair: time_of(pair[1]))

    @staticmethod
    def run_time(row, name: str) -> RecordedAt | None:
        """``started_at`` / ``finished_at`` of a RUN row, with its place in the order."""
        text = row.values.get(name)
        if text is None:
            return None
        return RecordedAt(text, time_of_row(row, name, clock_of_run(row)))

    def newest_runs_first(self, rows) -> list:
        """Run rows, the one started last first."""
        return newest_first(
            rows, when=lambda r: time_of(self.run_time(r, "started_at"))
        )

    def _runs_page(self, query, limit: int, offset: int) -> list:
        """The run rows ``offset .. offset + limit``, newest first.

        SQL can only order the texts. The first ``n`` texts name a moment that
        every one of the ``n`` newest runs has reached, give or take the zones;
        so those runs are among the rows with a text up to 26 hours older, and
        only these are read.
        """
        from scitex_dev.store import gte, lte

        n = limit + offset
        by_text = query.ordered_by("started_at", descending=True)
        rows = self._runs.search(by_text.limited(n))
        oldest = (
            parse(rows[-1].values.get("started_at")) if len(rows) == n and n else None
        )
        if oldest is not None:
            last = rows[-1].values["started_at"]
            since = (oldest.replace(tzinfo=None) - _TEXT_SLACK).isoformat()
            seen = {r.values["session_id"] for r in rows}
            more = by_text.where(lte("started_at", last), gte("started_at", since))
            rows += [
                r for r in self._runs.search(more) if r.values["session_id"] not in seen
            ]
        return self.newest_runs_first(rows)[offset:n]


def latest_run_of_script(
    db, script_path: str, runs: list[dict[str, Any]]
) -> str | None:
    """The newest of ``runs`` (newest first) that ran ``script_path``, or None.

    Says so when it is not certain which one that is.
    """
    from ._order import choose_newest, say_uncertain

    mine = [
        {"session_id": r["session_id"], "recorded_at": r.get("started_at")}
        for r in runs
        if r.get("script_path") == script_path
    ]
    if not mine:
        return None
    choice = choose_newest(mine)
    say_uncertain(db, script_path, choice)
    return choice.session_id


# EOF
