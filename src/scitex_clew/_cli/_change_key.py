#!/usr/bin/env python3
"""CLI: ``clew change-key``, and how a passphrase is asked for.

A passphrase is typed by a person at a terminal. There is no option and no
variable for it, and it is never printed.
"""

from __future__ import annotations

import getpass
import json
import os
import sys
import warnings
from pathlib import Path

import click
from scitex_dev.ecosystem import SpecCommand

from ._help_specs import CLI_HELP


def private_key_home() -> Path:
    return Path.home() / ".scitex" / "clew"


def _ask(prompt: str) -> bytes:
    if sys.stdin is None or not sys.stdin.isatty():
        raise click.ClickException(
            "the private key needs a passphrase, and there is no terminal to type it "
            "at. Run this command yourself in a terminal."
        )
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            # A person types the passphrase; by design no option or variable takes it,
            # and without a terminal the command has stopped above.
            # audit-cli: interactive-ok
            text = getpass.getpass(prompt)
    except (EOFError, KeyboardInterrupt):
        raise click.Abort() from None
    except getpass.GetPassWarning:
        raise click.ClickException(
            "this terminal cannot hide what is typed, so no passphrase is asked for"
        ) from None
    if not text:
        raise click.ClickException("the passphrase is empty")
    return text.encode("utf-8")


def ask_passphrase(path: Path) -> bytes:
    """The passphrase of an existing private key, asked once."""
    return _ask(f"Passphrase of {path}: ")


def ask_new_passphrase() -> bytes:
    """A new passphrase, asked twice."""
    first = _ask("New passphrase: ")
    if _ask("The same again: ") != first:
        raise click.ClickException("the two passphrases differ; nothing was written")
    return first


@click.command("change-key", cls=SpecCommand, help_spec=CLI_HELP["change_key_cmd"])
@click.option(
    "--reason", required=True, help="Why the key changes; kept in signed/keys.json."
)
@click.option(
    "--use",
    type=click.Path(exists=True, dir_okay=False),
    help="Take this private key instead of making one (a second project of yours).",
)
@click.option(
    "--passphrase", is_flag=True, help="Ask for a passphrase for the new private key."
)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON output.")
def change_key_cmd(reason, use, passphrase, as_json):
    """End the project's signing key and put a new one in its place."""
    from .._sources._key_change import KeyFileProblem, change_key, find_private_key
    from .._sources._keys import KeysProblem, load_keys
    from ._signing import _default_pub_path

    if not reason.strip():
        raise click.UsageError("--reason is empty")
    if use and passphrase:
        raise click.UsageError(
            "--passphrase is for a key that is made now; --use takes one as it is"
        )
    pub_path, home = _default_pub_path(), private_key_home()
    if not pub_path.exists():
        raise click.ClickException(
            f"no public key at {pub_path}, so there is none to change. "
            "`clew keygen` makes the first one."
        )
    try:
        done = change_key(
            pub_path,
            home,
            " ".join(reason.split()),
            use=Path(use) if use else None,
            ask=ask_passphrase,
            new_passphrase=ask_new_passphrase if passphrase else None,
        )
        found = find_private_key(load_keys(pub_path), home)
    except (KeysProblem, KeyFileProblem, RuntimeError, OSError) as exc:
        raise click.ClickException(str(exc)) from None

    keys_json = pub_path.with_name("keys.json")
    if as_json:
        payload = {
            "old_key": done.old.id,
            "ended": done.old.ends.isoformat(),
            "reason": done.old.reason,
            "new_key": done.new.id,
            "private_key": str(done.private) if done.private else None,
            "public_key": str(pub_path),
            "keys": str(keys_json),
            "finished_earlier_change": done.finished_earlier,
        }
        click.echo(json.dumps(payload, indent=2))
        return
    if done.finished_earlier:
        click.echo("A change that had stopped half-way is finished now.")
    click.secho(
        f"[OK] the key {done.old.id} ended on {done.old.ends_text} ({done.old.reason})",
        fg="green",
    )
    click.secho(f"[OK] the current key is {done.new.id} -> {pub_path}", fg="green")
    if done.private:
        click.echo(
            f"Its private key: {done.private} (keep it off the project, back it up)"
        )
    else:
        click.secho("[!] Its private key is not on this machine.", fg="yellow")
    sign = "clew sign"
    if done.private and (found is None or not os.path.samefile(found, done.private)):
        sign = f"clew sign --key {done.private}"
    click.secho(
        "Lists signed with the old key no longer count. Next: check your list, sign it "
        f"again with `{sign}`, use `git add -f` on {pub_path.name} and {keys_json.name}, "
        "and commit both public files and the list.",
        fg="cyan",
    )
    click.echo(
        "Clew 0.76 and older reads signing.pub only: wherever this change has not "
        "arrived yet, it goes on accepting the old key."
    )
    if os.environ.get("SCITEX_CLEW_SIGNING_KEY"):
        click.secho(
            "[!] $SCITEX_CLEW_SIGNING_KEY is set, and `clew sign` uses the key it names.",
            fg="yellow",
        )


# EOF
