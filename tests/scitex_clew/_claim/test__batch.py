#!/usr/bin/env python3
"""claims_batch / add_claims: one claims.json rebuild for many registrations.

Real store, real files; no mocks.
"""

from __future__ import annotations

import json
import logging
import os
import warnings

import scitex_clew as clew
from scitex_clew._claim import _batch


def _project(tmp_path):
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    return root


def _export_path(root):
    return root / ".scitex" / "clew" / "runtime" / "claims.json"


def _add(root, i):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        clew.add_claim(
            "paper.tex", "value", i, str(i), claim_id=f"c{i}", project_root=root
        )


def _exported_ids(root):
    return [c["claim_id"] for c in json.loads(_export_path(root).read_text())["claims"]]


def test_batch_defers_the_export_until_the_block_exits(tmp_path):
    # Arrange
    root = _project(tmp_path)
    # Act
    with clew.claims_batch():
        for i in range(3):
            _add(root, i)
        written_inside = _export_path(root).exists()
    # Assert
    assert (written_inside, _exported_ids(root)) == (False, ["c0", "c1", "c2"])


def test_nested_batches_export_once_at_the_outermost_exit(tmp_path):
    # Arrange
    root = _project(tmp_path)
    # Act
    with clew.claims_batch():
        with clew.claims_batch():
            _add(root, 1)
        written_after_inner = _export_path(root).exists()
        _add(root, 2)
    # Assert
    assert (written_after_inner, _exported_ids(root)) == (False, ["c1", "c2"])


def test_batch_exports_the_stored_claims_when_the_block_raises(tmp_path):
    # Arrange
    root = _project(tmp_path)
    # Act
    try:
        with clew.claims_batch():
            _add(root, 1)
            raise RuntimeError("stop")
    except RuntimeError:
        pass
    # Assert
    assert _exported_ids(root) == ["c1"]


def test_batch_with_export_false_writes_nothing(tmp_path):
    # Arrange
    root = _project(tmp_path)
    # Act
    with clew.claims_batch(export=False):
        _add(root, 1)
    # Assert
    assert not _export_path(root).exists()


def test_batch_exports_every_project_it_touched(tmp_path):
    # Arrange
    first, second = _project(tmp_path / "a"), _project(tmp_path / "b")
    # Act
    with clew.claims_batch():
        _add(first, 1)
        _add(second, 2)
    # Assert
    assert (_exported_ids(first), _exported_ids(second)) == (["c1"], ["c2"])


def test_add_claims_registers_in_input_order_and_exports_once(tmp_path):
    # Arrange
    root = _project(tmp_path)
    rows = [
        {
            "file_path": "paper.tex",
            "claim_type": "value",
            "line_number": i,
            "claim_value": str(i),
            "claim_id": f"c{i}",
        }
        for i in (3, 1, 2)
    ]
    # Act
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        claims = clew.add_claims(rows, project_root=root)
    # Assert
    assert ([c.claim_id for c in claims], _exported_ids(root)) == (
        ["c3", "c1", "c2"],
        ["c1", "c2", "c3"],
    )


class _Collect(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


def test_progress_logs_count_rate_and_eta_every_n_items():
    # Arrange
    handler = _Collect()
    logger = _batch.logger
    previous = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    progress = _batch.Progress("registering claims", total=5, every=2)
    # Act
    try:
        for _ in range(5):
            progress.step()
        progress.finish()
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous)
    # Assert
    assert [m.split(" (")[0] for m in handler.messages] == [
        "clew: registering claims: 2/5",
        "clew: registering claims: 4/5",
        "clew: registering claims: 5 done in 0.0 s",
    ] and all("ETA" in m for m in handler.messages[:2])


def test_progress_is_silent_for_a_short_loop():
    # Arrange
    handler = _Collect()
    logger = _batch.logger
    previous = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    progress = _batch.Progress("registering claims", total=3, every=100)
    # Act
    try:
        for _ in range(3):
            progress.step()
        progress.finish()
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous)
    # Assert
    assert handler.messages == []


def test_an_answer_is_computed_once_per_key_inside_a_batch():
    # Arrange
    asked = []
    # Act
    with clew.claims_batch():
        got = [
            _batch.once_per_batch(key, lambda key=key: asked.append(key) or key)
            for key in ("a", "a", "b")
        ]
    # Assert
    assert (got, asked) == (["a", "a", "b"], ["a", "b"])


def test_outside_a_batch_and_in_the_next_one_it_is_computed_again():
    # Arrange
    asked = []

    def ask():
        return _batch.once_per_batch("a", lambda: asked.append(1))

    # Act
    ask()
    for _ in range(2):
        with clew.claims_batch():
            ask()
    # Assert
    assert len(asked) == 3


def test_an_error_is_not_kept():
    # Arrange
    answers = iter([OSError("busy"), "fine"])

    def compute():
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    # Act
    with clew.claims_batch():
        try:
            _batch.once_per_batch("a", compute)
        except OSError:
            pass
        second = _batch.once_per_batch("a", compute)
    # Assert
    assert second == "fine"


def _two_projects(tmp_path):
    roots = [tmp_path / name for name in ("one", "two")]
    for root in roots:
        (root / ".git").mkdir(parents=True)
    return roots


def test_a_batch_over_two_projects_keeps_their_claims_apart(tmp_path):
    # Arrange
    one, two = _two_projects(tmp_path)
    # Act
    with clew.claims_batch():
        # alternate, so that a store kept for the wrong project would be used
        for i, root in enumerate((one, two, one, two)):
            _add(root, i)
    # Assert
    assert (_exported_ids(one), _exported_ids(two)) == (["c0", "c2"], ["c1", "c3"])


def test_a_batch_opens_one_store_per_project(tmp_path):
    # Arrange
    one, two = _two_projects(tmp_path)
    # Act
    with clew.claims_batch():
        for i, root in enumerate((one, two, one, two)):
            _add(root, i)
        opened = len(_batch._ACTIVE.get().stores)
    # Assert
    assert opened == 2


def test_a_batch_closes_its_stores_also_after_an_error(tmp_path):
    # Arrange
    root = _project(tmp_path)
    # Act
    try:
        with clew.claims_batch():
            _add(root, 1)
            batch = _batch._ACTIVE.get()
            store = next(iter(batch.stores.values()))
            raise RuntimeError("stop")
    except RuntimeError:
        pass
    try:
        store.get({"claim_id": "c1"})
        usable = True
    except Exception:
        usable = False
    # Assert
    assert (batch.stores, usable) == ({}, False)


def _refused_by_the_database(root):
    """A claim whose line number does not fit the column; True when it was refused."""
    try:
        _add(root, 2**70)
    except Exception:
        return True
    return False


def test_after_a_claim_the_database_refused_the_next_one_is_stored(tmp_path):
    # Arrange
    root = _project(tmp_path)
    # Act
    with clew.claims_batch():
        _add(root, 1)
        refused = _refused_by_the_database(root)
        _add(root, 3)
    # Assert
    assert (refused, _exported_ids(root)) == (True, ["c1", "c3"])


def _cut_the_connections_of_the_batch():
    """End them on the server's side, as a restart of the database would."""
    import psycopg

    for store in _batch._ACTIVE.get().stores.values():
        raw = store._store._connection
        pid = raw.execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"]
        own = {"password": raw.info.password, "autocommit": True}  # not in the dsn
        with psycopg.connect(raw.info.dsn, **own) as other:
            other.execute("SELECT pg_terminate_backend(%s, 5000)", (pid,))


def test_after_a_lost_connection_the_next_claim_opens_a_new_one(tmp_path):
    # Arrange
    root = _project(tmp_path)
    # Act
    with clew.claims_batch():
        _add(root, 1)
        _cut_the_connections_of_the_batch()
        try:
            _add(root, 2)
        except Exception:
            pass
        _add(root, 3)
    # Assert
    assert _exported_ids(root)[-1] == "c3"


def _leave_the_batch_in_a_forked_process():
    """Fork; the child leaves the block through an exception. Returns when it has ended."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        pid = os.fork()
    if pid == 0:
        raise _InTheChild
    os.waitpid(pid, 0)


class _InTheChild(Exception):
    pass


def test_a_forked_process_leaves_the_parents_connection_alone(tmp_path):
    # Arrange
    root = _project(tmp_path)
    # Act
    try:
        with clew.claims_batch():
            _add(root, 1)
            store = next(iter(_batch._ACTIVE.get().stores.values()))
            _leave_the_batch_in_a_forked_process()
            still_answers = len(store.rows())
    except _InTheChild:
        os._exit(0)
    # Assert
    assert still_answers == 1


class _Closing:
    """A store that notes its closing, and may fail in it."""

    def __init__(self, closed, name, error=None):
        self._closed, self._name, self._error = closed, name, error

    def close(self):
        self._closed.append(self._name)
        if self._error is not None:
            raise self._error


def _batch_of(*stores):
    batch = _batch._ACTIVE.get()
    for i, store in enumerate(stores):
        _batch.batch_store(("test", i), lambda store=store: store)
    return batch


def test_a_store_that_fails_to_close_does_not_keep_the_others_open():
    # Arrange
    closed = []
    # Act
    try:
        with clew.claims_batch():
            _batch_of(_Closing(closed, "a", OSError("gone")), _Closing(closed, "b"))
    except OSError:
        closed.append("reported")
    # Assert
    assert closed == ["a", "b", "reported"]


def test_a_store_that_fails_to_close_does_not_replace_the_blocks_own_error():
    # Arrange
    raised = None
    # Act
    try:
        with clew.claims_batch():
            _batch_of(_Closing([], "a", OSError("gone")))
            raise RuntimeError("the block's own")
    except Exception as exc:
        raised = exc
    # Assert
    assert str(raised) == "the block's own"


# EOF
