#!/usr/bin/env python3
"""CLI for the manifest trust layer: keygen / sign / verify-signatures.

``clew change-key`` is in :mod:`._change_key`.

``clew keygen`` mints an Ed25519 keypair (private OFF-tree, public committed as
``signing.pub``); ``clew sign`` signs a source/exception manifest with the
private key; ``clew verify-signatures`` checks a manifest against the committed
public key. Signing means "without the key it can't be run/edited": any edit
breaks the signature and re-signing needs the private key the human holds.

Requires the ``[all]`` extra (python-cryptography); the verbs fail-loud with an
install hint if it is absent.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import click
from scitex_dev.ecosystem import SpecCommand, SpecGroup

from .._db._core import _find_project_root
from ._help_specs import CLI_HELP


def _default_key_path() -> Path:
    env = os.environ.get("SCITEX_CLEW_SIGNING_KEY")
    if env:
        return Path(env)
    return Path.home() / ".scitex" / "clew" / "signing.key"


def _default_pub_path() -> Path:
    return _find_project_root() / ".scitex" / "clew" / "signed" / "signing.pub"


def _resolve_manifest(manifest) -> Path:
    if manifest:
        return Path(manifest)
    from .._sources import resolve_sources_path

    return Path(resolve_sources_path()[0])


@click.command("keygen", cls=SpecCommand, help_spec=CLI_HELP['keygen_cmd'])
@click.option("--key", type=click.Path(), help="Private key output path (default ~/.scitex/clew/signing.key).")
@click.option("--pub", type=click.Path(), help="Public key output path (default <root>/.scitex/clew/signed/signing.pub).")
@click.option(
    "--force",
    is_flag=True,
    help="Put the new key in place of an existing private key file; the key in it is kept beside it under another name.",
)
@click.option(
    "--use",
    type=click.Path(exists=True, dir_okay=False),
    help="Make no new key: write the public key of this private key into the project (your next project).",
)
@click.option("--passphrase", is_flag=True, help="Ask for a passphrase for the private key.")
def keygen_cmd(key, pub, force, use, passphrase):
    """Generate an Ed25519 signing keypair.

    Writes the PRIVATE key (0600) to --key/$SCITEX_CLEW_SIGNING_KEY/~/.scitex/clew/
    signing.key — keep it OFF the repo tree and BACK IT UP — and the PUBLIC key to
    signed/signing.pub. To enable gate verification, stage it with git add -f
    and commit it.
    """
    from .._sources._key_change import (
        KeyFileProblem,
        private_pem,
        protect_signing_directory,
        set_aside,
        write_private_key,
    )
    from .._sources._signing import _load_crypto, generate_keypair
    from ._change_key import ask_new_passphrase

    if use and (key or force or passphrase):
        raise click.UsageError("--use takes a key as it is: no --key, --force, --passphrase")
    key_path = Path(key) if key else _default_key_path()
    pub_path = Path(pub) if pub else _default_pub_path()

    for place in (pub_path, pub_path.with_name("keys.json")):
        if os.path.lexists(place):  # with --force too: the old key would be lost
            raise click.ClickException(
                f"this project already has public keys ({place}), and a new pair would "
                "replace the current one. To change the key of a project use `clew "
                "change-key`, which keeps the old public key with its end."
            )
    if use:
        _use_existing_key(Path(use), pub_path)
        return
    if key_path.exists() and not force:
        raise click.ClickException(
            f"there is a private key already at {key_path}. To sign this project with "
            f"it: `clew keygen --use {key_path}`. For another key: --key PATH, or "
            "--force, which first keeps the present key under another name."
        )

    new_pem, public_pem = generate_keypair()
    if passphrase:
        private = _load_crypto()[0].load_pem_private_key(new_pem, password=None)
        new_pem = private_pem(private, ask_new_passphrase())

    try:
        pub_path.parent.mkdir(parents=True, exist_ok=True)
        protect_signing_directory(pub_path, public=True)
        if key_path.parent.is_dir():
            protect_signing_directory(key_path)
    except OSError as exc:
        raise click.ClickException(str(exc)) from None
    if key_path.exists():
        try:
            kept = set_aside(key_path)
        except (KeyFileProblem, OSError) as exc:
            raise click.ClickException(f"{exc}; nothing was changed") from None
        if kept:
            click.echo(f"[KEPT] the private key that was in {key_path} -> {kept}")
    try:
        write_private_key(key_path, new_pem, overwrite=force)
    except OSError as exc:
        raise click.ClickException(str(exc)) from None
    pub_path.write_bytes(public_pem)

    click.secho(
        f"[OK] private key -> {key_path} (mode 0600 — keep OFF-TREE + BACK UP)",
        fg="green",
    )
    click.secho(f"[OK] public key  -> {pub_path}", fg="green")
    click.secho(
        "Next: sign sources.json with `clew sign`, then use `git add -f` on the public key and commit it.",
        fg="cyan",
    )


def _use_existing_key(use: Path, pub_path: Path) -> None:
    """Write the public key of the private key ``use`` into the project."""
    from .._sources._key_change import (
        KeyFileProblem,
        key_id_of_file,
        load_private,
        protect_signing_directory,
        public_of,
        public_pem,
    )
    from ._change_key import ask_passphrase, private_key_home

    try:
        key = public_of(load_private(use, ask_passphrase))
        pub_path.parent.mkdir(parents=True, exist_ok=True)
        protect_signing_directory(pub_path, public=True)
    except (KeyFileProblem, RuntimeError, OSError) as exc:
        raise click.ClickException(str(exc)) from None
    pub_path.write_bytes(public_pem(key))
    click.secho(f"[OK] public key {key.id} -> {pub_path}", fg="green")
    default = private_key_home() / "signing.key"
    named = private_key_home() / f"signing-{key.id}.key"
    found = named.is_file() or (default.is_file() and key_id_of_file(default) == key.id)
    sign = "clew sign" if found else f"clew sign --key {use}"
    click.secho(
        f"Next: sign sources.json with `{sign}`, then use `git add -f` on the public key and commit it.",
        fg="cyan",
    )


def _signing_key(mpath: Path, key):
    """The private key to sign ``mpath`` with, and its id.

    ``--key`` and the variable win; else the key on this machine that belongs
    to a current key of the project. A key that ended is refused.
    """
    from .._exchange._signing import _raw_public, key_id_of
    from .._sources._key_change import KeyFileProblem, find_private_key, load_private
    from .._sources._keys import KeysProblem, load_keys
    from .._sources._manifest import find_signing_pub
    from ._change_key import ask_passphrase, private_key_home

    pub_path = find_signing_pub(mpath)
    named = key or os.environ.get("SCITEX_CLEW_SIGNING_KEY")
    try:
        keys = load_keys(pub_path) if pub_path else None
        if named or keys is None:
            key_path = Path(named) if named else _default_key_path()
        else:
            key_path = find_private_key(keys, private_key_home())
            if key_path is None and keys.unfinished:
                raise click.ClickException(
                    f"the key {keys.main.id} ended, and {pub_path} still holds it: run "
                    "`clew change-key` to finish the change, then sign."
                )
            if key_path is None:
                raise click.ClickException(
                    "no private key on this machine belongs to a current key of the "
                    f"project ({', '.join(k.id for k in keys.current)}; looked in "
                    f"{private_key_home()}). Pass it with --key or "
                    "$SCITEX_CLEW_SIGNING_KEY."
                )
        if not key_path.exists():
            raise click.ClickException(
                f"no private key at {key_path}. Run `clew keygen` first "
                "(or pass --key / set $SCITEX_CLEW_SIGNING_KEY)."
            )
        private = load_private(key_path, ask_passphrase)
    except (KeysProblem, KeyFileProblem, RuntimeError) as exc:
        raise click.ClickException(str(exc)) from None
    key_id = key_id_of(_raw_public(private.public_key()))
    if keys is not None:
        known = keys.get(key_id)
        if known is not None and known.ended(keys.now):
            raise click.ClickException(
                f"the key {key_id} in {key_path} ended on {known.ends_text}: a list "
                "signed with it does not count. Sign with the current key."
            )
        if known is None:
            if not named:
                raise click.ClickException(
                    f"the private key {key_path} belongs to no public key of the project."
                )
            click.secho(
                f"[!] the key {key_id} is not one of the project's public keys, so the "
                "list will not count here.",
                fg="yellow",
                err=True,
            )
    return private, key_id


@click.command("sign", cls=SpecCommand, help_spec=CLI_HELP['sign_cmd'])
@click.argument("manifest", required=False, type=click.Path())
@click.option("--key", type=click.Path(exists=True), help="Private key (default ~/.scitex/clew/signing.key or $SCITEX_CLEW_SIGNING_KEY).")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
def sign_cmd(manifest, key, as_json):
    """Sign a source/exception MANIFEST with the private key.

    MANIFEST defaults to the resolved sources manifest. Signs the canonical form
    (pretty-JSON minus the signature, sort_keys) and writes the manifest back in
    that same canonical serialization with the signature attached.
    """
    from .._sources._signing import sign_with

    mpath = _resolve_manifest(manifest)
    private, key_id = _signing_key(mpath, key)
    if not mpath.exists():
        raise click.ClickException(
            f"no manifest to sign at {mpath}. Create it first — `clew "
            "register-source <data files>` (or `--from-list <CLEW_SOURCE_LIST.txt>`) "
            "writes the JSON sources.json. (keygen only makes the keypair; it does "
            "NOT create the manifest.)"
        )

    raw = json.loads(mpath.read_text())
    raw["signature"] = sign_with(raw, private)
    # Write back in the canonical serialization so the on-disk pretty-JSON
    # (minus its signature) IS the signed byte string.
    mpath.write_text(
        json.dumps(raw, indent=2, sort_keys=True, ensure_ascii=False)
    )

    if as_json:
        click.echo(json.dumps({"signed": str(mpath), "algo": "ed25519", "key_id": key_id}, indent=2))
        return
    click.secho(f"[OK] signed {mpath} (ed25519, key {key_id}). Commit it alongside signing.pub.", fg="green")


def _since_line(since) -> str:
    """What git knows of the file. It never changes the result of the check."""
    if since.commit is None:
        return "git: no commit in this history holds the file exactly as it is now"
    partial = " (this clone does not hold the whole history)" if since.shallow else ""
    return (
        f"git: first committed exactly like this in {since.commit[:12]}, dated "
        f"{since.date}{partial}. Whoever commits can set that date, so it does not "
        "change the result."
    )


@click.command("verify-signatures", cls=SpecCommand, help_spec=CLI_HELP['verify_signatures_cmd'])
@click.argument("manifest", required=False, type=click.Path())
@click.option("--pub", type=click.Path(exists=True), help="Public key (default <root>/.scitex/clew/signed/signing.pub).")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
@click.pass_context
def verify_signatures_cmd(ctx, manifest, pub, as_json):
    """Verify a MANIFEST's signature against the committed public key (fail-loud).

    Exit 0 iff the signature is present AND verifies; nonzero otherwise (unsigned
    or tampered). MANIFEST defaults to the resolved sources manifest.
    """
    from .._sources._manifest import find_signing_pub
    from .._git._first import first_commit
    from .._sources._keys import signature_state
    from .._sources._signing import is_signed

    mpath = _resolve_manifest(manifest)
    pub_path = Path(pub) if pub else find_signing_pub(mpath) or _default_pub_path()
    if not mpath.exists():
        raise click.ClickException(f"manifest not found: {mpath}")
    if not pub_path.exists():
        raise click.ClickException(
            f"no public key at {pub_path} (commit signing.pub, or pass --pub)."
        )

    raw = json.loads(mpath.read_text())
    signed = is_signed(raw)
    try:
        state = signature_state(raw, pub_path)
    except RuntimeError as exc:
        raise click.ClickException(str(exc)) from None
    valid = state.valid
    since = first_commit(mpath)

    if as_json:
        payload = {
            "manifest": str(mpath),
            "signed": signed,
            "valid": valid,
            "state": state.state,
            "key_id": state.key_id,
            "key_ends": state.ends,
            "message": state.text,
            "first_commit": since.commit if since else None,
            "first_commit_date": since.date if since else None,
        }
        click.echo(json.dumps(payload, indent=2))
    elif valid:
        click.secho(f"[OK] signature valid: {mpath} {state.text}", fg="green")
    else:
        click.secho(f"[FAIL] {mpath} {state.text}", fg="red")
    if since and not as_json:
        click.echo(_since_line(since))

    if not valid:
        ctx.exit(1)
