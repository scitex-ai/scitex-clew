"""A project with signing keys in a temporary folder (real Ed25519, no mocks).

Only keys made here are used: HOME points into the temporary folder.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

from cryptography.hazmat.primitives import serialization

from scitex_clew._exchange._signing import _raw_public, key_id_of
from scitex_clew._sources._signing import generate_keypair, sign_manifest

LIST = {"schema": "sources-1.0", "sources": [], "signature": None}


class Pair:
    """A key pair with its id and the entry it has in ``keys.json``."""

    def __init__(self):
        self.private_pem, self.public_pem = generate_keypair()
        raw = _raw_public(serialization.load_pem_public_key(self.public_pem))
        self.id = key_id_of(raw)
        self.entry = {
            "id": self.id,
            "public_key": base64.b64encode(raw).decode("ascii"),
        }

    def sign(self, manifest: dict | None = None) -> dict:
        manifest = dict(manifest or LIST)
        manifest["signature"] = sign_manifest(manifest, self.private_pem)
        return manifest


class Project:
    def __init__(self, folder: Path):
        self.root = folder / "project"
        self.signed = self.root / ".scitex" / "clew" / "signed"
        self.signed.mkdir(parents=True)
        (self.root / "pyproject.toml").write_text("")
        self.home = folder / "home"
        self.keys_dir = self.home / ".scitex" / "clew"
        self.keys_dir.mkdir(parents=True)
        self.pub = self.signed / "signing.pub"
        self.keys_json = self.signed / "keys.json"
        self.manifest = self.signed / "sources.json"
        self.key = Pair()
        self.pub.write_bytes(self.key.public_pem)
        self.env = {
            "HOME": str(self.home),
            "SCITEX_CLEW_SIGNING_KEY": None,
            "SCITEX_CLEW_SOURCES": None,
        }

    def list_keys(self, *entries: dict) -> None:
        text = json.dumps({"schema": "signing-keys-1.0", "keys": list(entries)})
        self.keys_json.write_text(text)

    def write_list(self, manifest: dict) -> None:
        self.manifest.write_text(json.dumps(manifest, indent=2, sort_keys=True))
