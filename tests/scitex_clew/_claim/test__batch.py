#!/usr/bin/env python3
"""claims_batch / add_claims: one claims.json rebuild for many registrations.

Real store, real files; no mocks.
"""

from __future__ import annotations

import json
import logging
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

# EOF
