#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for :mod:`scitex_clew._sources._gate` — the chain-walk grounding gate.

Per PA-306 §3 (no mocks): a real isolated DB seeded with real runs/file
hashes, a real on-disk manifest, and the real chain walk. Per PA-307 §3:
AAA markers + one observable assertion per test.
"""

from __future__ import annotations

import os
from functools import partial

import pytest

import scitex_clew._db as _db_module
from scitex_clew._claim._register import add_claim
from scitex_clew._hash import hash_file
from scitex_clew._sources._gate import is_grounded, unsourced_message
from scitex_clew._sources._manifest import full_sha256, load_sources_manifest


@pytest.fixture(autouse=True)
def isolated_db():
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    yield _db_module.get_db()
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _manifest_path(root):
    return root / ".scitex" / "clew" / "sources.json"


def _mk(root, rel, content="x\n"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return p


def _write_manifest(root, files):
    import json

    from scitex_clew._sources._manifest import SOURCES_SCHEMA

    entries = [
        {"path": str(f.relative_to(root)), "sha256": full_sha256(f)} for f in files
    ]
    path = _manifest_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"schema": SOURCES_SCHEMA, "sources": entries, "signature": None})
    )
    return path


class TestIsGrounded:
    def test_grounded_when_claim_source_is_registered(self, isolated_db, tmp_path):
        # Arrange — the claim's own source file IS a registered source.
        src = _mk(tmp_path, "raw.csv")
        _write_manifest(tmp_path, [src])
        manifest = load_sources_manifest(_manifest_path(tmp_path), root=tmp_path)
        paper = _mk(tmp_path, "p.tex", "v\n")
        claim = add_claim(
            file_path=str(paper), claim_type="value", line_number=1,
            claim_value="1", source_file=str(src),
        )
        # Act
        grounded = is_grounded(claim, manifest, isolated_db)
        # Assert
        assert grounded is True

    def test_ungrounded_when_chain_reaches_no_registered_source(
        self, isolated_db, tmp_path
    ):
        # Arrange — the manifest is active via an UNRELATED source; the claim's
        # source is not registered and reaches nothing registered.
        unrelated = _mk(tmp_path, "other.csv")
        _write_manifest(tmp_path, [unrelated])
        manifest = load_sources_manifest(_manifest_path(tmp_path), root=tmp_path)
        src = _mk(tmp_path, "handmade.csv", "0.94\n")
        paper = _mk(tmp_path, "p.tex", "v\n")
        claim = add_claim(
            file_path=str(paper), claim_type="value", line_number=1,
            claim_value="0.94", source_file=str(src),
        )
        # Act
        grounded = is_grounded(claim, manifest, isolated_db)
        # Assert — the biomarker case: link-verified but ungrounded.
        assert grounded is False

    def test_mixed_chain_with_one_registered_root_is_grounded(
        self, isolated_db, tmp_path
    ):
        # Arrange — a session with TWO root inputs (one registered, one not).
        reg = _mk(tmp_path, "reg.csv", "R\n")
        unreg = _mk(tmp_path, "unreg.csv", "U\n")
        out = _mk(tmp_path, "out.csv", "O\n")
        sid = "2026Y-07M-03D-00h00m00s_Mix-main"
        isolated_db.add_run(sid, str(tmp_path / "make.py"))
        isolated_db.add_file_hash(sid, str(reg.resolve()), hash_file(reg), "input")
        isolated_db.add_file_hash(sid, str(unreg.resolve()), hash_file(unreg), "input")
        isolated_db.add_file_hash(sid, str(out.resolve()), hash_file(out), "output")
        isolated_db.finish_run(sid, status="success")
        _write_manifest(tmp_path, [reg])  # only ONE root registered
        manifest = load_sources_manifest(_manifest_path(tmp_path), root=tmp_path)
        paper = _mk(tmp_path, "p.tex", "v\n")
        claim = add_claim(
            file_path=str(paper), claim_type="value", line_number=1,
            claim_value="1", source_file=str(out), source_session=sid,
        )
        # Act
        grounded = is_grounded(claim, manifest, isolated_db)
        # Assert — laundering guard: >=1 registered root grounds the whole chain.
        assert grounded is True

    def test_tampered_anchor_does_not_ground(self, isolated_db, tmp_path):
        # Arrange — manifest active via an unrelated valid source; the claim's
        # source WAS registered but its content changed (tampered => invalid).
        valid_other = _mk(tmp_path, "other.csv")
        src = _mk(tmp_path, "raw.csv", "orig\n")
        _write_manifest(tmp_path, [valid_other, src])
        src.write_text("TAMPERED\n")  # break the pinned hash for src
        manifest = load_sources_manifest(_manifest_path(tmp_path), root=tmp_path)
        paper = _mk(tmp_path, "p.tex", "v\n")
        claim = add_claim(
            file_path=str(paper), claim_type="value", line_number=1,
            claim_value="1", source_file=str(src),
        )
        # Act
        grounded = is_grounded(claim, manifest, isolated_db)
        # Assert — a tampered entry is not a trust anchor.
        assert grounded is False

    def test_no_usable_source_grounds_nothing(self, isolated_db, tmp_path):
        # Arrange — the only registered source changed after registration.
        src = _mk(tmp_path, "raw.csv", "orig\n")
        _write_manifest(tmp_path, [src])
        src.write_text("changed\n")
        manifest = load_sources_manifest(_manifest_path(tmp_path), root=tmp_path)
        paper = _mk(tmp_path, "p.tex", "v\n")
        claim = add_claim(
            file_path=str(paper), claim_type="value", line_number=1,
            claim_value="1", source_file=str(src),
        )
        # Act
        grounded = is_grounded(claim, manifest, isolated_db)
        # Assert
        assert grounded is False


class TestEveryStart:
    """``every_start``: one registered root is not enough."""

    def _claim(self, db, root, inputs, listed):
        """A claim on the output of one run that read ``inputs``."""
        import json

        out = _mk(root, "out.csv", "O\n")
        sid = "2027Y-01M-02D-00h00m00s_Evry-main"
        db.add_run(sid, str(root / "make.py"))
        for path in inputs:
            db.add_file_hash(sid, str(path.resolve()), hash_file(path), "input")
        db.add_file_hash(sid, str(out.resolve()), hash_file(out), "output")
        db.finish_run(sid, status="success")
        listing = _write_manifest(root, listed)
        raw = json.loads(listing.read_text())
        listing.write_text(json.dumps({**raw, "every_start": True}))
        return add_claim(
            file_path=str(_mk(root, "p.tex", "v\n")), claim_type="value",
            line_number=1, claim_value="1", source_file=str(out), source_session=sid,
        )

    def _manifest(self, root):
        return load_sources_manifest(_manifest_path(root), root=root)

    def test_all_starts_registered_is_grounded(self, isolated_db, tmp_path):
        # Arrange
        a, b = _mk(tmp_path, "a.csv", "A\n"), _mk(tmp_path, "b.csv", "B\n")
        claim = self._claim(isolated_db, tmp_path, [a, b], [a, b])
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is True

    def test_a_hand_made_file_beside_the_source_is_refused(self, isolated_db, tmp_path):
        # Arrange
        a, mine = _mk(tmp_path, "a.csv", "A\n"), _mk(tmp_path, "mine.csv", "M\n")
        claim = self._claim(isolated_db, tmp_path, [a, mine], [a])
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is False

    def test_one_changed_source_beside_a_good_one_is_refused(self, isolated_db, tmp_path):
        # Arrange
        a, b = _mk(tmp_path, "a.csv", "A\n"), _mk(tmp_path, "b.csv", "B\n")
        claim = self._claim(isolated_db, tmp_path, [a, b], [a, b])
        b.write_text("shorter\n")
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is False

    def test_run_that_read_other_bytes_than_the_listed_is_refused(
        self, isolated_db, tmp_path
    ):
        # Arrange
        a = _mk(tmp_path, "a.csv", "other\n")
        claim = self._claim(isolated_db, tmp_path, [a], [a])
        a.write_text("A\n")
        import json

        listing = _manifest_path(tmp_path)
        raw = json.loads(listing.read_text())
        raw["sources"][0]["sha256"] = full_sha256(a)
        listing.write_text(json.dumps(raw))
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is False

    def test_settings_below_config_are_not_asked_for(self, isolated_db, tmp_path):
        # Arrange
        a = _mk(tmp_path, "a.csv", "A\n")
        settings = _mk(tmp_path, "config/analysis.yaml", "k: 1\n")
        claim = self._claim(isolated_db, tmp_path, [a, settings], [a])
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is True

    def _run(self, db, root, name, reads, writes):
        """One more recorded run, with the bytes the files have now."""
        sid = f"2027Y-01M-02D-00h00m0{name}s_Step-main"
        db.add_run(sid, str(root / f"step{name}.py"))
        for path in reads:
            db.add_file_hash(sid, str(path.resolve()), hash_file(path), "input")
        for path, text in writes:
            path.write_text(text)
            db.add_file_hash(sid, str(path.resolve()), hash_file(path), "output")
        db.finish_run(sid, status="success")
        return sid

    def _claim_on(self, root, source, session, listed):
        import json

        listing = _write_manifest(root, listed)
        raw = json.loads(listing.read_text())
        listing.write_text(json.dumps({**raw, "every_start": True}))
        return add_claim(
            file_path=str(_mk(root, "p.tex", "v\n")), claim_type="value",
            line_number=1, claim_value="1", source_file=str(source),
            source_session=session,
        )

    def test_a_hand_made_file_saved_back_by_the_run_is_refused(
        self, isolated_db, tmp_path
    ):
        # Arrange
        a, mine = _mk(tmp_path, "a.csv", "A\n"), _mk(tmp_path, "mine.csv", "M\n")
        out = tmp_path / "out.csv"
        sid = self._run(isolated_db, tmp_path, 1, [a, mine], [(out, "O\n"), (mine, "M\n")])
        claim = self._claim_on(tmp_path, out, sid, [a])
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is False

    def test_a_middle_file_edited_by_hand_is_refused(self, isolated_db, tmp_path):
        # Arrange
        a, mid = _mk(tmp_path, "a.csv", "A\n"), tmp_path / "mid.csv"
        other, out = tmp_path / "other.csv", tmp_path / "out.csv"
        self._run(isolated_db, tmp_path, 1, [a], [(mid, "1\n"), (other, "2\n")])
        mid.write_text("by hand\n")
        sid = self._run(isolated_db, tmp_path, 2, [mid, other], [(out, "O\n")])
        claim = self._claim_on(tmp_path, out, sid, [a])
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is False

    def test_an_honest_chain_of_two_runs_is_grounded(self, isolated_db, tmp_path):
        # Arrange
        a, mid = _mk(tmp_path, "a.csv", "A\n"), tmp_path / "mid.csv"
        out = tmp_path / "out.csv"
        self._run(isolated_db, tmp_path, 1, [a], [(mid, "1\n")])
        sid = self._run(isolated_db, tmp_path, 2, [mid], [(out, "O\n")])
        claim = self._claim_on(tmp_path, out, sid, [a])
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is True

    def test_a_listed_file_that_a_run_downloaded_is_a_good_start(
        self, isolated_db, tmp_path
    ):
        # Arrange
        a, out = tmp_path / "a.csv", tmp_path / "out.csv"
        self._run(isolated_db, tmp_path, 1, [], [(a, "A\n")])
        sid = self._run(isolated_db, tmp_path, 2, [a], [(out, "O\n")])
        claim = self._claim_on(tmp_path, out, sid, [a])
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is True

    def test_runs_that_only_feed_each_other_have_no_data(self, isolated_db, tmp_path):
        # Arrange
        a, mine = _mk(tmp_path, "a.csv", "A\n"), tmp_path / "mine.csv"
        x, out = tmp_path / "x.csv", tmp_path / "out.csv"
        first = "2027Y-01M-02D-00h00m01s_Ping-main"
        isolated_db.add_run(first, str(tmp_path / "ping.py"))
        mine.write_text("99\n")
        isolated_db.add_file_hash(first, str(mine), hash_file(mine), "output")
        self._run(isolated_db, tmp_path, 2, [mine], [(x, "99\n")])
        isolated_db.add_file_hash(first, str(x), hash_file(x), "input")
        isolated_db.finish_run(first, status="success")
        sid = self._run(isolated_db, tmp_path, 3, [a, x], [(out, "O\n")])
        claim = self._claim_on(tmp_path, out, sid, [a])
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is False

    def test_a_file_the_named_run_did_not_write_is_refused(self, isolated_db, tmp_path):
        # Arrange
        a, mine = _mk(tmp_path, "a.csv", "A\n"), _mk(tmp_path, "mine.csv", "M\n")
        sid = self._run(isolated_db, tmp_path, 1, [a], [(tmp_path / "out.csv", "O\n")])
        claim = self._claim_on(tmp_path, mine, sid, [a])
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is False

    def test_a_run_that_read_nothing_is_a_start(self, isolated_db, tmp_path):
        # Arrange
        a, typed = _mk(tmp_path, "a.csv", "A\n"), tmp_path / "typed.csv"
        out = tmp_path / "out.csv"
        self._run(isolated_db, tmp_path, 1, [], [(typed, "99\n")])
        sid = self._run(isolated_db, tmp_path, 2, [a, typed], [(out, "O\n")])
        claim = self._claim_on(tmp_path, out, sid, [a])
        # Act
        message = unsourced_message(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert "read no data" in message

    def test_a_data_file_as_only_support_is_refused(self, isolated_db, tmp_path):
        # Arrange
        a, mine = _mk(tmp_path, "a.csv", "A\n"), _mk(tmp_path, "mine.csv", "M\n")
        self._claim_on(tmp_path, a, None, [a])
        claim = add_claim(
            file_path=str(tmp_path / "p.tex"), claim_type="text", line_number=1,
            claim_value="so", supports=[f"file:{mine}"],
        )
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is False

    def test_a_listed_settings_file_grounds(self, isolated_db, tmp_path):
        # Arrange
        settings = _mk(tmp_path, "config/analysis.yaml", "k: 1\n")
        claim = self._claim(isolated_db, tmp_path, [settings], [settings])
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is True

    def test_json_below_config_is_data(self, isolated_db, tmp_path):
        # Arrange
        a = _mk(tmp_path, "a.csv", "A\n")
        table = _mk(tmp_path, "config/mine.json", "[1]\n")
        claim = self._claim(isolated_db, tmp_path, [a, table], [a])
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is False

    def test_unlisted_settings_are_named(self, isolated_db, tmp_path):
        # Arrange
        from scitex_clew._sources._every_start import unlisted_settings

        a = _mk(tmp_path, "a.csv", "A\n")
        settings = _mk(tmp_path, "config/analysis.yaml", "k: 1\n")
        claim = self._claim(isolated_db, tmp_path, [a, settings], [a])
        # Act
        named = unlisted_settings(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert named == [str(settings.resolve())]

    def test_the_gate_stays_on_when_the_last_source_is_taken_out(self, tmp_path):
        # Arrange
        from scitex_clew._sources._writer import register_source, unregister_source

        a, where = _mk(tmp_path, "a.csv", "A\n"), _manifest_path(tmp_path)
        register_source(a, sources_path=where, root=tmp_path, every_start=True)
        # Act
        unregister_source(a, sources_path=where, root=tmp_path)
        # Assert
        assert self._manifest(tmp_path).active is True

    def test_a_rule_that_is_no_true_or_false_is_not_dropped(self, tmp_path):
        # Arrange
        import json

        from scitex_clew._sources._writer import register_source

        a, where = _mk(tmp_path, "a.csv", "A\n"), _write_manifest(tmp_path, [])
        raw = json.loads(where.read_text())
        where.write_text(json.dumps({**raw, "every_start": "true"}))
        # Act
        act = partial(register_source, a, sources_path=where, root=tmp_path)
        # Assert
        with pytest.raises(ValueError, match="every_start"):
            act()

    def test_settings_alone_ground_nothing(self, isolated_db, tmp_path):
        # Arrange
        a = _mk(tmp_path, "a.csv", "A\n")
        settings = _mk(tmp_path, "config/analysis.yaml", "k: 1\n")
        claim = self._claim(isolated_db, tmp_path, [settings], [a])
        # Act
        grounded = is_grounded(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert grounded is False

    def test_message_names_the_file_that_is_not_listed(self, isolated_db, tmp_path):
        # Arrange
        a, mine = _mk(tmp_path, "a.csv", "A\n"), _mk(tmp_path, "mine.csv", "M\n")
        claim = self._claim(isolated_db, tmp_path, [a, mine], [a])
        # Act
        message = unsourced_message(claim, self._manifest(tmp_path), isolated_db)
        # Assert
        assert "mine.csv (not in the list)" in message

    def test_registering_keeps_the_rule(self, tmp_path):
        # Arrange
        from scitex_clew._sources._writer import register_source

        a, b = _mk(tmp_path, "a.csv", "A\n"), _mk(tmp_path, "b.csv", "B\n")
        where = _manifest_path(tmp_path)
        register_source(a, sources_path=where, root=tmp_path, every_start=True)
        # Act
        register_source(b, sources_path=where, root=tmp_path)
        # Assert
        assert self._manifest(tmp_path).every_start is True

# EOF
