#!/usr/bin/env python3
"""CLI integration tests for keygen / sign / verify-signatures.

Real click CliRunner + real Ed25519 (no mocks), explicit --key/--pub/manifest
paths so the test is isolated from project-root / home resolution. Skipped when
the optional 'cryptography' dependency is absent.
"""

import json
import subprocess

import pytest

pytest.importorskip("cryptography")

from click.testing import CliRunner

from scitex_clew._cli._signing import (
    keygen_cmd,
    sign_cmd,
    verify_signatures_cmd,
)


def _write_manifest(path):
    path.write_text(
        json.dumps(
            {
                "schema": "sources-1.0",
                "sources": [{"path": "data/cars2.csv", "sha256": "abc123"}],
                "signature": None,
            }
        )
    )


def test_keygen_sign_verify_roundtrip(tmp_path):
    # Arrange — keygen then sign the manifest with the fresh key.
    runner = CliRunner()
    key = tmp_path / "signing.key"
    pub = tmp_path / "signing.pub"
    manifest = tmp_path / "sources.json"
    _write_manifest(manifest)
    runner.invoke(keygen_cmd, ["--key", str(key), "--pub", str(pub)])
    runner.invoke(sign_cmd, [str(manifest), "--key", str(key)])
    # Act
    result = runner.invoke(verify_signatures_cmd, [str(manifest), "--pub", str(pub)])
    # Assert
    assert result.exit_code == 0


@pytest.mark.parametrize("original", [b"", b"# Custom rule\n*.local", b"/*\n"])
def test_keygen_keeps_project_signing_files_out_of_git_add(tmp_path, original):
    # Arrange
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    signed = tmp_path / ".scitex" / "clew" / "signed"
    ignore = signed / ".gitignore"
    signed.mkdir(parents=True)
    ignore.write_bytes(original)
    pub = signed / "signing.pub"
    runner = CliRunner()
    # Act
    result = runner.invoke(
        keygen_cmd,
        ["--key", str(signed / "signing.key"), "--pub", str(pub)],
        catch_exceptions=False,
    )
    _write_manifest(signed / "sources.json")
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    staged = subprocess.check_output(
        ["git", "-C", str(tmp_path), "diff", "--cached", "--name-only"], text=True
    )
    # Assert
    rules = ignore.read_bytes() if ignore.exists() else b""
    assert (
        result.exit_code,
        staged.splitlines(),
        rules.startswith(original),
        rules.splitlines().count(b"/*"),
        rules.splitlines().count(b"!/sources.json"),
    ) == (
        0,
        [".scitex/clew/signed/sources.json"],
        True,
        1,
        1,
    )


def test_keygen_reports_read_only_ignore_before_writing_keys(tmp_path):
    # Arrange
    signed = tmp_path / ".scitex" / "clew" / "signed"
    signed.mkdir(parents=True)
    ignore = signed / ".gitignore"
    original = b"# Keep this\n*.local"
    ignore.write_bytes(original)
    ignore.chmod(0o444)
    private = tmp_path / "signing.key"
    public = signed / "signing.pub"
    # Act
    result = CliRunner().invoke(
        keygen_cmd,
        ["--key", str(private), "--pub", str(public)],
        catch_exceptions=False,
    )
    # Assert
    assert (
        result.exit_code,
        ".gitignore is read-only" in result.output,
        ignore.read_bytes(),
        private.exists(),
        public.exists(),
    ) == (1, True, original, False, False)


def test_verify_signatures_fails_on_tamper(tmp_path):
    # Arrange — sign, then tamper the manifest on disk.
    runner = CliRunner()
    key = tmp_path / "signing.key"
    pub = tmp_path / "signing.pub"
    manifest = tmp_path / "sources.json"
    _write_manifest(manifest)
    runner.invoke(keygen_cmd, ["--key", str(key), "--pub", str(pub)])
    runner.invoke(sign_cmd, [str(manifest), "--key", str(key)])
    raw = json.loads(manifest.read_text())
    raw["sources"][0]["sha256"] = "tampered"
    manifest.write_text(json.dumps(raw, indent=2, sort_keys=True))
    # Act
    result = runner.invoke(verify_signatures_cmd, [str(manifest), "--pub", str(pub)])
    # Assert
    assert result.exit_code == 1


def test_keygen_refuses_to_overwrite_existing_key(tmp_path):
    # Arrange — a key already exists.
    runner = CliRunner()
    key = tmp_path / "signing.key"
    pub = tmp_path / "signing.pub"
    runner.invoke(keygen_cmd, ["--key", str(key), "--pub", str(pub)])
    # Act — a second keygen without --force.
    result = runner.invoke(keygen_cmd, ["--key", str(key), "--pub", str(pub)])
    # Assert
    assert result.exit_code != 0
