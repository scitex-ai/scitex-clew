#!/usr/bin/env python3
"""Claim-to-claim supports (:mod:`scitex_clew._claim._supports` / ``._support_pass``).

A sentence (a conclusion) rests on evidence claims rather than on a file of
its own and is verified through them. Real store, real files, no mocks.
"""

from __future__ import annotations

import json
import os
import warnings

import pytest
import scitex_clew as clew
from scitex_clew._claim._store import _open_store
from scitex_clew._cli import _exit_codes as codes
from scitex_clew._tracker import SessionTracker
from scitex_dev.store import ANY_REVISION


@pytest.fixture(autouse=True)
def _no_claims_export():
    prev = os.environ.get("SCITEX_CLEW_AUTO_EXPORT_CLAIMS")
    os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = "0"
    yield
    if prev is None:
        os.environ.pop("SCITEX_CLEW_AUTO_EXPORT_CLAIMS", None)
    else:
        os.environ["SCITEX_CLEW_AUTO_EXPORT_CLAIMS"] = prev


def _produce(tmp_path, name, content, sid):
    script = tmp_path / f"make_{sid}.py"
    script.write_text("# make\n")
    out = tmp_path / name
    out.write_text(content)
    tracker = SessionTracker(sid, script_path=str(script))
    tracker.record_output(out)
    tracker.finalize()
    return out


def _add(tmp_path, claim_id, claim_type="value", **kw):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return clew.add_claim(
            str(tmp_path / "paper.tex"), claim_type, claim_id=claim_id, **kw
        )


def _value(tmp_path, claim_id, sid, **kw):
    src = _produce(tmp_path, f"{claim_id}.json", '{"v": 1}\n', sid)
    _add(tmp_path, claim_id, source_file=str(src), **kw)
    return src


def _refusal(register) -> str:
    """The ValueError message a refused registration raises ("" if none)."""
    try:
        register()
    except ValueError as error:
        return str(error)
    return ""


def _outcomes(**kw):
    result = clew.verify_all_claims(**kw)
    return {c.claim_id: c.outcome for c in result.claims}, result


# -- data model ---------------------------------------------------------------


def test_supports_round_trip_and_caller_metadata_stays_verbatim(tmp_path):
    # Arrange
    _value(tmp_path, "stat_a", "S1")
    # Act
    _add(tmp_path, "concl", "text", supports=["stat_a"], metadata={"k": 1})
    claim = next(c for c in clew.list_claims() if c.claim_id == "concl")
    # Assert
    assert (claim.supports, claim.metadata) == (["stat_a"], {"k": 1})


def test_supports_are_stored_in_the_existing_metadata_column(tmp_path):
    # Arrange
    _value(tmp_path, "stat_a", "S1")
    _add(tmp_path, "concl", "text", supports=["stat_a"])
    # Act
    store = _open_store()
    try:
        raw = json.loads(store.get({"claim_id": "concl"}).values["metadata"])
    finally:
        store.close()
    # Assert
    assert raw == {"clew:supports": ["stat_a"]}


def test_self_support_is_refused(tmp_path):
    # Arrange
    supports = ["x"]
    # Act
    message = _refusal(lambda: _add(tmp_path, "x", supports=supports))
    # Assert
    assert "cannot support itself" in message


def test_cycle_is_refused_at_registration(tmp_path):
    # Arrange: a forward reference, then the closing edge
    _add(tmp_path, "a", supports=["b"])
    # Act
    message = _refusal(lambda: _add(tmp_path, "b", supports=["a"]))
    # Assert
    assert "cycle: b -> a -> b" in message


def test_text_claim_is_refused_as_evidence(tmp_path):
    # Arrange
    _add(tmp_path, "sentence", "text", claim_value="Hence X.")
    # Act
    message = _refusal(lambda: _add(tmp_path, "concl", "text", supports=["sentence"]))
    # Assert
    assert "text claim and cannot be evidence" in message


# -- verification -------------------------------------------------------------


def test_sentence_with_supports_and_no_source_verifies(tmp_path):
    # Arrange
    _value(tmp_path, "stat_a", "S1")
    _value(tmp_path, "fig_b", "S2")
    _add(tmp_path, "concl", "text", supports=["stat_a", "fig_b"])
    # Act
    outcomes, result = _outcomes()
    # Assert
    assert (outcomes["concl"], result.exit_code) == ("OK", codes.OK)


def test_supported_sentence_reads_verified(tmp_path):
    # Arrange
    _value(tmp_path, "stat_a", "S1")
    _add(tmp_path, "concl", "text", supports=["stat_a"])
    # Act
    _, result = _outcomes()
    # Assert
    assert next(c for c in result.claims if c.claim_id == "concl").status == "verified"


def _stored(claim_id):
    """The status the store holds for *claim_id* (what exports read)."""
    return next(c for c in clew.list_claims() if c.claim_id == claim_id).status


def test_suspect_sentence_recovers_when_its_supports_verify_again(tmp_path):
    # Arrange: a pass while the statistic's source is changed leaves "suspect"
    src = _value(tmp_path, "stat_a", "S1")
    _add(tmp_path, "concl", "text", supports=["stat_a"])
    src.write_text('{"v": 2}\n')
    _outcomes()
    before = _stored("concl")
    src.write_text('{"v": 1}\n')
    # Act
    _outcomes()
    # Assert
    assert (before, _stored("concl")) == ("suspect", "verified")


def test_verified_sentence_turns_suspect_when_a_support_fails(tmp_path):
    # Arrange
    src = _value(tmp_path, "stat_a", "S1")
    _add(tmp_path, "concl", "text", supports=["stat_a"])
    _outcomes()
    before = _stored("concl")
    src.write_text('{"v": 2}\n')
    # Act
    _outcomes()
    # Assert
    assert (before, _stored("concl")) == ("verified", "suspect")


def test_suspect_sentence_recovers_when_a_missing_support_is_registered(tmp_path):
    # Arrange: verified before its support exists (e.g. mid-compile)
    _add(tmp_path, "concl", "text", supports=["stat_a"])
    _outcomes()
    before = _stored("concl")
    _value(tmp_path, "stat_a", "S1")
    # Act
    _outcomes()
    # Assert
    assert (before, _stored("concl")) == ("suspect", "verified")


def test_chain_of_supports_recovers_end_to_end(tmp_path):
    # Arrange: concl -> mid -> leaf; the leaf's source changes, then is restored
    src = _value(tmp_path, "leaf", "S1")
    _add(tmp_path, "mid", supports=["leaf"])
    _add(tmp_path, "concl", "text", supports=["mid"])
    src.write_text('{"v": 2}\n')
    _outcomes()
    broken = (_stored("mid"), _stored("concl"))
    src.write_text('{"v": 1}\n')
    # Act
    _outcomes()
    # Assert
    assert (broken, (_stored("mid"), _stored("concl"))) == (
        ("suspect", "suspect"),
        ("verified", "verified"),
    )


def test_single_claim_verify_recovers_a_suspect_sentence(tmp_path):
    # Arrange
    src = _value(tmp_path, "stat_a", "S1")
    _add(tmp_path, "concl", "text", supports=["stat_a"])
    src.write_text('{"v": 2}\n')
    clew.verify_claim("concl")
    src.write_text('{"v": 1}\n')
    # Act
    result = clew.verify_claim("concl")
    # Assert
    assert (result["claim"]["status"], _stored("concl")) == ("verified", "verified")


def test_claim_with_own_source_is_not_promoted_by_its_supports(tmp_path):
    # Arrange: the claim's own source is missing; its support verifies
    _value(tmp_path, "stat_a", "S1")
    own = _value(tmp_path, "tab_x", "S2", supports=["stat_a"])
    own.unlink()
    # Act
    _outcomes()
    # Assert
    assert _stored("tab_x") == "missing"


def test_stale_upstream_fails_the_sentence_naming_it(tmp_path):
    # Arrange: the statistic's source changes after registration
    src = _value(tmp_path, "stat_a", "S1")
    _add(tmp_path, "concl", "text", supports=["stat_a"])
    src.write_text('{"v": 2}\n')
    # Act
    _, result = _outcomes()
    concl = next(c for c in result.claims if c.claim_id == "concl")
    # Assert
    assert (concl.outcome, concl.supports[0]["path"]) == ("SUPPORT_FAILED", ["stat_a"])


def test_failure_propagates_transitively_with_its_path(tmp_path):
    # Arrange: concl -> mid -> leaf, and the leaf's source is deleted
    src = _value(tmp_path, "leaf", "S1")
    _add(tmp_path, "mid", supports=["leaf"])
    _add(tmp_path, "concl", "text", supports=["mid"])
    src.unlink()
    # Act
    _, result = _outcomes()
    concl = next(c for c in result.claims if c.claim_id == "concl")
    # Assert
    assert concl.supports[0]["path"] == ["mid", "leaf"] and any(
        "leaf (SOURCE_MISSING) via concl -> mid -> leaf" in d for d in concl.details
    )


def test_missing_support_is_support_missing(tmp_path):
    # Arrange
    _add(tmp_path, "concl", "text", supports=["never_registered"])
    # Act
    outcomes, result = _outcomes()
    # Assert
    assert (outcomes["concl"], result.exit_code) == (
        "SUPPORT_MISSING",
        codes.SUPPORT_MISSING,
    )


def test_missing_citation_support_is_support_missing(tmp_path):
    # Arrange
    _add(tmp_path, "concl", "text", supports=["cite:Nobody2020"])
    # Act
    outcomes, _ = _outcomes()
    # Assert
    assert outcomes["concl"] == "SUPPORT_MISSING"


def test_cycle_is_caught_at_verify_time(tmp_path):
    # Arrange: a cycle written by another writer, bypassing registration
    _add(tmp_path, "a", supports=["b"])
    _add(tmp_path, "b")
    store = _open_store()
    try:
        store.put(
            {"claim_id": "b", "metadata": json.dumps({"clew:supports": ["a"]})},
            expected_revision=ANY_REVISION,
        )
    finally:
        store.close()
    # Act
    outcomes, result = _outcomes()
    # Assert
    assert (outcomes["a"], outcomes["b"], result.exit_code) == (
        "CLAIM_CYCLE",
        "CLAIM_CYCLE",
        codes.CLAIM_CYCLE,
    )


def test_each_upstream_is_verified_once_per_pass(tmp_path):
    # Arrange: two sentences rest on one statistic
    _value(tmp_path, "stat_a", "S1")
    _add(tmp_path, "c1", "text", supports=["stat_a"])
    _add(tmp_path, "c2", "text", supports=["stat_a"])
    from scitex_clew._claim._support_pass import VerifyPass

    verify_pass = VerifyPass()
    # Act
    first = verify_pass.outcome("c1").result["supports"][0]
    verify_pass.outcome("c2")
    # Assert
    assert (
        verify_pass.outcome("stat_a") is verify_pass._memo["stat_a"]
        and first["outcome"] == "OK"
    )


def test_changed_config_file_support_fails(tmp_path):
    # Arrange: a methods sentence rests on the config it describes
    config = tmp_path / "config.yaml"
    config.write_text("lr: 0.01\n")
    _add(tmp_path, "methods", "text", supports=[f"file:{config}"])
    config.write_text("lr: 0.1\n")
    # Act
    outcomes, _ = _outcomes()
    # Assert
    assert outcomes["methods"] == "SUPPORT_FAILED"


def test_unchanged_config_file_support_verifies(tmp_path):
    # Arrange
    config = tmp_path / "config.yaml"
    config.write_text("lr: 0.01\n")
    _add(tmp_path, "methods", "text", supports=[f"file:{config}"])
    # Act
    outcomes, _ = _outcomes()
    # Assert
    assert outcomes["methods"] == "OK"


def test_verify_claim_alone_checks_supports(tmp_path):
    # Arrange
    _add(tmp_path, "concl", "text", supports=["absent"])
    # Act
    result = clew.verify_claim("concl")
    # Assert
    assert [f["outcome"] for f in result["supports"]] == ["SUPPORT_MISSING"]


# -- opt-in strictness --------------------------------------------------------


def test_text_without_supports_passes_by_default(tmp_path):
    # Arrange: a sentence bound only to its own source
    src = _produce(tmp_path, "r.json", '{"v": 1}\n', "S1")
    _add(tmp_path, "sentence", "text", source_file=str(src))
    # Act
    outcomes, _ = _outcomes()
    # Assert
    assert outcomes["sentence"] == "OK"


def test_require_support_text_flags_unsupported(tmp_path):
    # Arrange
    src = _produce(tmp_path, "r.json", '{"v": 1}\n', "S1")
    _add(tmp_path, "sentence", "text", source_file=str(src))
    # Act
    outcomes, result = _outcomes(require_support=["text"])
    # Assert
    assert (outcomes["sentence"], result.exit_code) == (
        "UNSUPPORTED",
        codes.UNSUPPORTED,
    )


def test_require_support_reads_the_config_key(tmp_path):
    # Arrange
    cfg = tmp_path / "clew.yaml"
    cfg.write_text("verify:\n  require_support: [text]\n")
    src = _produce(tmp_path, "r.json", '{"v": 1}\n', "S1")
    _add(tmp_path, "sentence", "text", source_file=str(src))
    # Act
    outcomes, _ = _outcomes(config=cfg)
    # Assert
    assert outcomes["sentence"] == "UNSUPPORTED"


def test_cli_require_support_exits_unsupported(tmp_path):
    # Arrange
    from click.testing import CliRunner
    from scitex_clew._cli._main import main

    src = _produce(tmp_path, "r.json", '{"v": 1}\n', "S1")
    _add(tmp_path, "sentence", "text", source_file=str(src))
    # Act
    run = CliRunner().invoke(main, ["verify", "--require-support", "text"])
    # Assert
    assert run.exit_code == codes.UNSUPPORTED


# -- legacy form + register_intermediate ---------------------------------------


def _legacy(tmp_path, name, supports):
    payload = {"name": name, "value": "1", "supports": supports}
    return clew.add_claim(
        str(tmp_path / "run.py"),
        "value",
        claim_value=json.dumps(payload, sort_keys=True),
        source_session="S0",
    )


def test_legacy_json_in_value_supports_still_read(tmp_path):
    # Arrange
    legacy = _legacy(tmp_path, "n_sig", ["upstream_x"])
    # Act
    claim = next(c for c in clew.list_claims() if c.claim_id == legacy.claim_id)
    # Assert
    assert claim.supports == ["upstream_x"]


def test_migration_moves_legacy_supports_resolving_names(tmp_path):
    # Arrange: "n_sig" rests on the legacy intermediate named "pvals"
    pvals = _legacy(tmp_path, "pvals", [])
    n_sig = _legacy(tmp_path, "n_sig", ["pvals", "gone"])
    from scitex_clew._claim._supports import migrate_claim_supports

    # Act
    report = migrate_claim_supports()
    store = _open_store()
    try:
        raw = json.loads(store.get({"claim_id": n_sig.claim_id}).values["metadata"])
    finally:
        store.close()
    # Assert
    assert (raw["clew:supports"], report["unresolved"]) == (
        [pvals.claim_id, "gone"],
        {n_sig.claim_id: ["gone"]},
    )


def test_register_intermediate_stores_native_supports_under_its_name(tmp_path):
    # Arrange
    _value(tmp_path, "pvals", "S1")
    # Act
    claim = clew.register_intermediate("n_sig", 3, supports=["pvals"], session_id="S1")
    # Assert
    assert (claim.claim_id, claim.supports) == ("n_sig", ["pvals"])
