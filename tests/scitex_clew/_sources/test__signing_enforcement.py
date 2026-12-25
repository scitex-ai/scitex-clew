#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Signature-aware ENFORCEMENT: an untrusted manifest grounds nothing.

Real Ed25519 (no mocks). End-to-end: the SAME claim (a run reading a registered
data source) GROUNDS under a validly-signed manifest but is BLOCKED (is_grounded
False) under an unsigned/tampered manifest once a signing.pub is committed —
so editing the manifest to launder a claim fails. Absent a committed pubkey,
signing is not enforced (permissive; zero behavior change). Skipped when the
optional 'cryptography' dependency is absent.
"""

import json
from contextlib import chdir

import pytest

pytest.importorskip("cryptography")

from click.testing import CliRunner  # noqa: E402

import scitex_clew as clew  # noqa: E402
from scitex_clew._cli import main  # noqa: E402
from scitex_clew._claim._register import list_claims  # noqa: E402
from scitex_clew._db import get_db  # noqa: E402
from scitex_clew._sources import is_grounded, load_sources_manifest  # noqa: E402
from scitex_clew._sources._gate import unsourced_message  # noqa: E402
from scitex_clew._sources._grounding_api import is_claim_grounded  # noqa: E402
from scitex_clew._sources._signing import (  # noqa: E402
    generate_keypair,
    sign_manifest,
)
from scitex_clew._sources._writer import register_source  # noqa: E402


def _manifest_path(tmp_path):
    clew_dir = tmp_path / ".scitex" / "clew"
    clew_dir.mkdir(parents=True)
    return clew_dir / "sources.json"


def _register_run_claim(tmp_path, manifest_path):
    """Register a data source, record a run reading it -> output, claim on the
    output. Returns the Claim (grounds to the source under a trusted manifest)."""
    src = tmp_path / "data.csv"
    src.write_text("x\n1\n")
    out = tmp_path / "out.json"
    out.write_text('{"n": 1}\n')
    register_source([src], sources_path=manifest_path, root=tmp_path)
    with clew.session() as run:
        run.record_input(src)
        run.record_output(out)
    clew.add_claim("paper.tex", "value", 1, "1", source_file=str(out))
    return list_claims(limit=10)[0]


def _commit_pubkey(tmp_path):
    private_pem, public_pem = generate_keypair()
    signed_dir = tmp_path / ".scitex" / "clew" / "signed"
    signed_dir.mkdir(parents=True)
    (signed_dir / "signing.pub").write_bytes(public_pem)
    return private_pem


def _sign_on_disk(manifest_path, private_pem):
    raw = json.loads(manifest_path.read_text())
    raw["signature"] = sign_manifest(raw, private_pem)
    manifest_path.write_text(
        json.dumps(raw, indent=2, sort_keys=True, ensure_ascii=False)
    )


# --- manifest-level trust state ---------------------------------------------


def test_no_pubkey_is_permissive_and_active(tmp_path):
    # Arrange — no signing.pub committed.
    manifest_path = _manifest_path(tmp_path)
    src = tmp_path / "data.csv"
    src.write_text("x\n1\n")
    register_source([src], sources_path=manifest_path, root=tmp_path)
    # Act
    manifest = load_sources_manifest(manifest_path, root=tmp_path)
    # Assert — signing not enforced -> trusted -> active.
    assert manifest.active is True


def test_unsigned_manifest_under_pubkey_keeps_gate_active(tmp_path):
    # Arrange — pubkey committed, manifest UNSIGNED (untrusted).
    manifest_path = _manifest_path(tmp_path)
    src = tmp_path / "data.csv"
    src.write_text("x\n1\n")
    register_source([src], sources_path=manifest_path, root=tmp_path)
    _commit_pubkey(tmp_path)
    # Act
    manifest = load_sources_manifest(manifest_path, root=tmp_path)
    # Assert — gate FIRES even untrusted, so its claims get blocked (not dormant).
    assert manifest.active is True


def test_unsigned_manifest_under_pubkey_anchors_nothing(tmp_path):
    # Arrange
    manifest_path = _manifest_path(tmp_path)
    src = tmp_path / "data.csv"
    src.write_text("x\n1\n")
    register_source([src], sources_path=manifest_path, root=tmp_path)
    _commit_pubkey(tmp_path)
    # Act
    manifest = load_sources_manifest(manifest_path, root=tmp_path)
    # Assert — untrusted -> no trusted anchors.
    assert manifest.anchor_paths() == set()


def test_key_is_found_from_another_directory(tmp_path):
    # Arrange — key and manifest both in signed/, the check runs elsewhere.
    _commit_pubkey(tmp_path)
    src = tmp_path / "data.csv"
    src.write_text("x\n1\n")
    path = tmp_path / ".scitex" / "clew" / "signed" / "sources.json"
    register_source([src], sources_path=path, root=tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    # Act
    with chdir(elsewhere):
        manifest = load_sources_manifest(path)
    # Assert
    assert manifest.signing_enforced is True


def test_key_beside_a_manifest_in_an_own_folder_is_found(tmp_path):
    # Arrange — not the standard layout: key and manifest share a folder.
    folder = tmp_path / "trust"
    folder.mkdir()
    (folder / "signing.pub").write_bytes(generate_keypair()[1])
    src = tmp_path / "data.csv"
    src.write_text("x\n1\n")
    register_source([src], sources_path=folder / "sources.json", root=tmp_path)
    # Act
    manifest = load_sources_manifest(folder / "sources.json", root=tmp_path)
    # Assert
    assert manifest.signing_enforced is True


def test_key_of_the_project_applies_to_a_manifest_kept_elsewhere(tmp_path):
    # Arrange — the project has a key; its manifest is kept in another project.
    project, other = tmp_path / "project", tmp_path / "other"
    project.mkdir()
    (project / "pyproject.toml").write_text("")
    _commit_pubkey(project)
    path = _manifest_path(other)
    src = other / "data.csv"
    src.write_text("x\n1\n")
    register_source([src], sources_path=path, root=other)
    # Act
    with chdir(project):
        manifest = load_sources_manifest(path)
    # Assert
    assert manifest.signing_enforced is True


# --- end-to-end grounding (the actual enforcement) --------------------------


def test_signed_manifest_grounds_a_claim(tmp_path):
    # Arrange — register + run + claim, then commit pubkey and SIGN the manifest.
    manifest_path = _manifest_path(tmp_path)
    claim = _register_run_claim(tmp_path, manifest_path)
    private_pem = _commit_pubkey(tmp_path)
    _sign_on_disk(manifest_path, private_pem)
    db = get_db()
    manifest = load_sources_manifest(manifest_path, root=tmp_path)
    # Act
    grounded = is_grounded(claim, manifest, db)
    # Assert — trusted signed manifest grounds the claim to its registered source.
    assert grounded is True


def test_untrusted_manifest_blocks_a_grounded_claim(tmp_path):
    # Arrange — identical run+claim, but commit pubkey WITHOUT signing (untrusted).
    manifest_path = _manifest_path(tmp_path)
    claim = _register_run_claim(tmp_path, manifest_path)
    _commit_pubkey(tmp_path)
    db = get_db()
    manifest = load_sources_manifest(manifest_path, root=tmp_path)
    # Act
    grounded = is_grounded(claim, manifest, db)
    # Assert — the SAME claim that grounds when signed is BLOCKED when untrusted.
    assert grounded is False


def test_tampered_manifest_blocks_a_grounded_claim(tmp_path):
    # Arrange — sign, then tamper (inject a fabricated source) -> signature breaks.
    manifest_path = _manifest_path(tmp_path)
    claim = _register_run_claim(tmp_path, manifest_path)
    private_pem = _commit_pubkey(tmp_path)
    _sign_on_disk(manifest_path, private_pem)
    raw = json.loads(manifest_path.read_text())
    raw["sources"].append({"path": "fabricated.csv", "sha256": "0" * 64})
    manifest_path.write_text(
        json.dumps(raw, indent=2, sort_keys=True, ensure_ascii=False)
    )
    db = get_db()
    manifest = load_sources_manifest(manifest_path, root=tmp_path)
    # Act
    grounded = is_grounded(claim, manifest, db)
    # Assert — tamper breaks the signature -> untrusted -> claim blocked.
    assert grounded is False


# --- what the author of an unsourced claim is told ---------------------------


def _unlisted_claim_under_a_signed_list(tmp_path):
    """A valid signed list, and a claim whose run read a file outside it."""
    manifest_path = _manifest_path(tmp_path)
    listed = tmp_path / "listed.csv"
    listed.write_text("x\n1\n")
    register_source([listed], sources_path=manifest_path, root=tmp_path)
    _sign_on_disk(manifest_path, _commit_pubkey(tmp_path))
    typed = tmp_path / "typed.csv"
    typed.write_text("x\n2\n")
    out = tmp_path / "out.json"
    out.write_text('{"n": 2}\n')
    with clew.session() as run:
        run.record_input(typed)
        run.record_output(out)
    clew.add_claim("paper.tex", "value", 1, "2", source_file=str(out))
    claim = list_claims(limit=10)[0]
    return claim, load_sources_manifest(manifest_path, root=tmp_path)


def test_signed_list_is_not_offered_for_a_change(tmp_path):
    # Arrange
    claim, manifest = _unlisted_claim_under_a_signed_list(tmp_path)
    # Act
    text = unsourced_message(claim, manifest, get_db())
    # Assert — registering would remove the signature.
    assert "register-source" not in text and "declare-exception" not in text


def test_message_under_a_signed_list_names_the_file_and_the_way_out(tmp_path):
    # Arrange
    claim, manifest = _unlisted_claim_under_a_signed_list(tmp_path)
    # Act
    text = unsourced_message(claim, manifest, get_db())
    # Assert
    assert str(tmp_path / "typed.csv") in text and "clew list-sources" in text


def test_an_editor_is_given_the_advice_of_the_check(tmp_path):
    # Arrange
    claim, manifest = _unlisted_claim_under_a_signed_list(tmp_path)
    said = unsourced_message(claim, manifest, get_db()).removeprefix("Unsourced: ")
    # Act
    verdict = is_claim_grounded(claim.claim_id, workdir=str(tmp_path))
    # Assert
    assert (verdict["reason"], verdict["fix_hint"]) == ("no_chain_match", said)


def test_adding_to_a_signed_list_says_that_the_signature_is_gone(tmp_path):
    # Arrange
    _claim, manifest = _unlisted_claim_under_a_signed_list(tmp_path)
    more = tmp_path / "more.csv"
    more.write_text("x\n3\n")
    # Act
    result = CliRunner().invoke(
        main, ["register-source", str(more), "--sources-path", str(manifest.path)]
    )
    # Assert
    assert "no longer signed" in result.output


# EOF
