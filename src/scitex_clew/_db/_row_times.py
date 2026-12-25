#!/usr/bin/env python3
"""Rows of the store in the order they were recorded (:class:`RowTimesMixin`).

The rule is in :mod:`._order`. This part fetches what the rule needs: the run
of each row, whose clock says which moment a time column means.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import replace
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
    westmost_text,
)
from ._relocate import relocated
from ._schema import resolve_node_id

__all__ = ["RowTimesMixin"]

#: More runs than this are asked for in one query, fewer one by one: a run is
#: found by its key at once, a search reads the whole table.
_ONE_BY_ONE = 20


#: What a copy of a run has in common with its original. ``combined_hash`` is
#: the digest over path and hash of every input and output, made at its end.
_SAME_IN_A_COPY = ("started_at", "finished_at", "script_hash", "combined_hash")


#: The metadata of a run is long, and only this one text of it is needed.
_PROJECT_ROOT = re.compile(r'"project_root": ("(?:[^"\\]|\\.)*")')


def _root_of(run: dict) -> str:
    found = _PROJECT_ROOT.search(run.get("metadata") or "")
    return json.loads(found.group(1)) if found else ""


def _is_the_same_run(copy: dict, original: dict) -> bool:
    """Whether two rows of one session id are one run, recorded in two projects.

    The name alone proves nothing. Start, end, script and the contents of all
    files must be the same, and the script at the same place in its checkout.
    """
    if not copy.get("combined_hash"):
        return False
    if any(copy.get(name) != original.get(name) for name in _SAME_IN_A_COPY):
        return False
    here, there = _root_of(copy), _root_of(original)
    script = copy.get("script_path")
    return bool(script and here and there) and script == relocated(
        original.get("script_path"), there, here
    )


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
        found = self._clocks_from(rows)
        return {sid: found.get(sid, self._clocks.get(sid)) for sid in wanted}

    def _clocks_from(self, rows) -> dict[str, RunClock]:
        """``{session: its clock}`` of run rows that were read already."""
        found: dict[str, RunClock] = {}
        silent: dict[str, Any] = {}
        for row in rows:
            sid, started = row.values["session_id"], row.values.get("started_at")
            clock = self._clocks.get(sid)
            if clock is None:
                clock = clock_of_run(row)
                if not clock.offsets and is_naive(started):
                    silent[sid] = row
            found[sid] = clock
        for sid, offsets in self._offsets_of_originals(silent).items():
            found[sid] = replace(found[sid], offsets=offsets)
        # a closed run stays as it is
        self._clocks.update({s: c for s, c in found.items() if not c.running})
        return found

    def _offsets_of_originals(self, silent: dict[str, Any]) -> dict[str, tuple]:
        """The offsets of copied runs, from the runs they were copied from.

        A run adopted from a worktree has the write moments of the copying. Its
        original is still in the store under the worktree's own project, with
        its own moments. Only the run itself counts (:func:`_is_the_same_run`),
        and nothing but the offset of its clock is taken from there.
        """
        if not silent:
            return {}
        from scitex_dev.store import Query, is_in

        query = Query().where(
            # this column has an index
            is_in("started_at", sorted({r.values["started_at"] for r in silent.values()})),
            is_in("session_id", sorted(silent)),
        )
        out: dict[str, tuple] = {}
        for row in self._runs.search_other_projects(query.with_hidden()):
            sid = row.values["session_id"]
            offsets = clock_of_run(row).offsets
            if offsets and _is_the_same_run(silent[sid].values, row.values):
                out.setdefault(sid, offsets)
        return out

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

    def run_times(self, rows, name: str) -> list[RecordedAt | None]:
        """``started_at`` / ``finished_at`` of RUN rows, with their place in the order."""
        clocks = self._clocks_from(rows)
        return [
            None
            if (text := r.values.get(name)) is None
            else RecordedAt(text, time_of_row(r, name, clocks[r.values["session_id"]]))
            for r in rows
        ]

    def run_time(self, row, name: str) -> RecordedAt | None:
        return self.run_times([row], name)[0]

    def newest_runs_first(self, rows) -> list:
        """Run rows, the one started last first."""
        pairs = list(zip(rows, self.run_times(rows, "started_at")))
        return [r for r, _ in newest_first(pairs, when=lambda pair: time_of(pair[1]))]

    def _runs_page(self, query, limit: int, offset: int) -> list:
        """The run rows ``offset .. offset + limit``, newest first.

        SQL can only order the texts. A run with an older text than the first
        ``n`` belongs to the page only when it started after one of them: its
        clock was further west. The westmost zone says how old its text can be,
        and only the rows up to there are read. A run without a readable start
        stands last; its text has no place in the order, so then all are read.
        """
        from scitex_dev.store import gte, lte

        n = limit + offset
        by_text = query.ordered_by("started_at", descending=True)
        rows = self._runs.search(by_text.limited(n))
        texts = [r.values.get("started_at") for r in rows]
        if n and len(rows) == n and not all(map(parse, texts)):
            rows = self._runs.search(by_text)
        elif n and len(rows) == n:
            last = texts[-1]
            since = westmost_text(
                min(t.when.lo for t in self.run_times(rows, "started_at"))
            )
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
