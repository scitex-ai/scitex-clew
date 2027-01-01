---
description: |
  [TOPIC] Several public keys: changing the signing key of a project
  [DETAILS] `clew change-key`, `signed/keys.json` (further keys and keys that ended), what `clew verify-signatures` says for a current, an ended and an unknown key, why a list signed with an ended key has to be signed again, and what an older Clew does.
tags: [scitex-clew-several-public-keys]
---

# Several public keys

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

## What the check of a list can find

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

## What it rests on

`signing.pub` and `keys.json` are trusted because of who may commit them:
whoever can change them can put in a key of their own. Review their changes as
you review the list.

Clew 0.76 and older does not read `keys.json`. It accepts the key in
`signing.pub` only, so a list signed with an earlier key, or with a second
current key, fails there. The one exception: while `signing.pub` still holds a
key that ended (a change that stopped half-way, or an end date that has
passed), an older version goes on accepting that key.
