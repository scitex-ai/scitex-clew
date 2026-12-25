---
description: |
  [TOPIC] Registered-source gate + the `unsourced` verdict
  [DETAILS] Opt-in, hash-pinned source whitelist: a claim is green only if its provenance chain traces to a human-registered source, else it gets the amber `unsourced` verdict (exit 17). Covers the manifest, `clew register-source`, `clew grounding`, signing (`clew keygen` / `change-key` / `sign` / `verify-signatures`), several public keys, and opt-in + monotonic semantics.
tags: [scitex-clew-registered-source-gate]
---

# Registered-source gate + the `unsourced` verdict

`green = link-hash-consistency` is not enough. A claim can be
link-hash-consistent yet reach **no true source** — its provenance chain
terminates at a hand-made leaf. The registered-source gate adds a
human-curated whitelist of trusted source files so that **green means
grounded to a registered source**. A claim that is link-verified but reaches
no registered source gets the new **amber `unsourced`** verdict (exit code
`UNSOURCED = 17`).

The gate is **opt-in** (no manifest ⇒ zero behavior change) and **monotonic**
(registering a source can only turn amber → green, never break an existing
green).

## The manifest (host-side, hash-pinned)

`<project_root>/.scitex/clew/signed/sources.json`:

```json
{
  "schema": "sources-1.0",
  "sources": [{"path": "data/raw.csv", "sha256": "<64-hex>"}],
  "signature": null
}
```

* `path` is relative to the root of the project the manifest lies in, from
  whatever directory clew runs; `sha256` is the full digest of the
  file at registration time.
* `signature` holds an Ed25519 signature (`null` = unsigned), see
  [Signing](#signing).
* The manifest used is the first of: explicit argument, `$SCITEX_CLEW_SOURCES`,
  then under `<project_root>/.scitex/clew/`: `signed/sources.json`,
  `user_definitions/sources.json`, `sources.json` (the last two are old places).
* The manifest is **read** by verify/export and **written only** by commands a
  human runs: `clew register-source`, `unregister-source` and `sign`.

Every entry is **tamper-checked on load**: the file's current sha256 is
recomputed and compared to the pin. A changed file (`TAMPERED`) or an absent
file (`MISSING`) is **not** a trust anchor and is surfaced loudly.

## CLI

```bash
clew register-source data/raw.csv       # pin a trusted source (idempotent)
clew register-source a.csv b.csv        # register several at once
clew list-sources                       # show entries + OK/TAMPERED/MISSING
clew unregister-source data/raw.csv     # remove an entry
clew grounding auc                      # why claim `auc` is grounded or not
```

`clew grounding` takes a claim id or `paper.tex:L42` and prints the reason
(`grounded`, `no_chain_match`, `no_manifest`, `manifest_untrusted`,
`claim_not_found`), the matched source and a hint to fix it.

## Signing

Optional. Once `.scitex/clew/signed/signing.pub` exists, only a correctly
signed manifest counts; with an unsigned or changed one every claim is
`unsourced`.

```bash
clew keygen               # private key: ~/.scitex/clew/signing.key; public key: signed/signing.pub
clew sign                 # sign the manifest; repeat after every change of the manifest
clew verify-signatures    # exit 0 = signed with a current key
```

Commit `signing.pub` and `sources.json`; never commit the private key. Needs
`pip install 'scitex-clew[sign]'`: without it a signed project's claims all
read `unsourced`.

Without a passphrase, whoever can read the private key file can sign with it.
`clew keygen --passphrase` asks for one twice, and `clew sign` then asks once.
It can only be typed at a terminal: there is no option and no variable for it.

### Several public keys

A project can have several public keys. `signing.pub` holds the current one;
`signed/keys.json` beside it lists the others and the ones that ended:

```json
{
  "schema": "signing-keys-1.0",
  "keys": [
    {"id": "<16 hex>", "public_key": "<base64>",
     "ends": "2026-12-26T03:00:00+00:00", "reason": "new laptop",
     "replaced_by": "<id of the new key>"}
  ]
}
```

```bash
clew change-key --reason 'new laptop'              # new private key: ~/.scitex/clew/signing-<id>.key
clew sign                                          # sign the list again, after checking it
clew change-key --reason '...' --use KEY_FILE      # the same new key in your next project
```

* Commit `signing.pub`, `keys.json` and the list. A change that stopped
  half-way is finished by running `clew change-key` again.
* The id is the first 16 hex digits of the SHA-256 of the raw public key.
  `ends` is a date and time with its time zone; until then the key counts. A
  key without `ends` counts, for example the key of a second author.
* `clew sign` uses the private key on this machine that belongs to a current
  key of the project, and refuses one that ended.

What the check of a list can find:

| Result | Counts | Meaning |
|---|---|---|
| signed with a current key | yes | |
| signed with a key that ended | no | Also when the signature is older than the end: whoever has the old private key can still sign, and a signature does not show when it was made. Whoever has the current key checks the list and signs it again. |
| the signature fits no known key | no | Made with another key, or the list was changed after signing; the signature does not show which. |
| not signed | no | |
| `keys.json` cannot be used | no | An entry that does not fit makes the whole file unusable; the message names it. |

In a git repository `clew verify-signatures` also names the first commit that
holds exactly this list. Whoever commits can set that date, so it never changes
the result.

`signing.pub` and `keys.json` are trusted because of who may commit them:
whoever can change them can put in a key of their own. Review their changes as
you review the list.

Clew 0.76 and older does not read `keys.json`. It accepts the key in
`signing.pub` only, so a list signed with an earlier key, or with a second
current key, fails there. The one exception: while `signing.pub` still holds a
key that ended (a change that stopped half-way, or an end date that has
passed), an older version goes on accepting that key.

## The verdict (precedence)

The gate is **active** as soon as a source is registered, `signing.pub` exists,
or `$SCITEX_CLEW_SOURCES` names a manifest. A manifest that is missing or has no
usable source then grounds nothing; `clew verify` and `clew grounding` say why.
While it is active:

```
mismatch / missing  (red, hash failures)      # outrank everything
  > unsourced        (amber, ungrounded)       # DEMOTES a would-be green
    > exception / frozen / verified / suspect / registered
```

Key points:

* `unsourced` **demotes an otherwise-green (verified) claim** — being
  link-hash-verified does **not** exempt a claim from the source gate.
* A warning does not exempt it either: a claim whose value nothing checked
  (`VALUE_UNCHECKED`) is asked for its source too. The message names the files
  its chain starts from. Register them; for a step done by hand or on another
  machine register the file it delivered, and record the reason with
  `clew declare-exception SESSION_ID --reason '...'` (the reason alone does not
  ground a claim).
* Hash failures still win: a hash-mismatching ungrounded claim reads **red**,
  not amber.
* Colour ≠ exit severity: the node is amber, but the gate still **fails**
  (`clew verify` returns `17`).

When the gate is **inactive** (none of these), resolution is identical to the
pre-gate behavior — verified stays verified.

## Grounding (the laundering guard)

`is_grounded(claim, manifest, db)` walks the provenance chain to its root(s)
and returns `True` iff **at least one** file in the chain (including the
claim's own source) matches a **valid** registered-source entry by
`(path, sha256)`. So:

* a mixed chain with ≥1 registered root among several is **grounded**;
* a chain whose every root is unregistered is **unsourced**;
* a chain grounded only by a **tampered** entry is **unsourced** (the tampered
  entry is not a valid anchor).

A claim with only `supports` is grounded when every claim it rests on is.

## Schema (additive, backward-compatible)

* Per-claim `claims.json` → `1.4`: adds `unsourced` to the palette, a
  per-claim `grounded` bool (`null` when the gate is inactive) and
  `attestation.unsourced_count`.
* Unified render feed → `1.6-unified`: adds the `unsourced` bucket to
  `attestation.counts`; an ungrounded claim makes the badge `partial`.
* Consumers that ignore the new fields are unaffected.
* Later: `1.5` / `1.7-unified` make in-project paths project-relative (see
  [05](05_verify-claim-contract.md)).

## Palette

`unsourced` = burnt amber `#b26a00` in the status palette. Readers see it in
the `suspect` bucket (`display_group`, `#d29922`). The hue clears the palette's colour-universal-design ΔE
floor (CIE76 ≥ 12) against all 7 other states across normal / protanopia /
deuteranopia / tritanopia (Machado-2009, severity 1.0).

## Python API

```python
import scitex_clew as clew
clew.register_source("data/raw.csv")        # write the manifest (human path)
clew.list_sources()                          # entries + validity
clew.load_sources_manifest()                 # SourcesManifest | None
clew.is_claim_grounded("auc")                # {"grounded", "reason", "matched_source", "fix_hint", ...}
```
