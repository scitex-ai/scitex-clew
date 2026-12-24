---
description: |
  [TOPIC] Registering many claims
  [DETAILS] add_claims / claims_batch defer the claims.json export to one rebuild; single add_claim updates only its own entry.
tags: [scitex-clew-many-claims]
---

# Registering many claims

`claims.json` (`.scitex/clew/runtime/claims.json`) is kept current after every
`add_claim`. Only the added claim's entry is re-enriched (status, lineage
flags, paths); the other entries are kept from the current file, so one
registration costs about the same with 100 or 1000 claims stored.

For a manuscript's whole claim list, register in bulk. The export then runs
once, as a full rebuild, when the outermost block exits:

```python
import scitex_clew as clew

clew.add_claims([
    {"file_path": "paper.tex", "claim_type": "value", "claim_id": "n",
     "claim_value": "36", "source_file": "results/summary.json"},
    ...
], project_root=".")

with clew.claims_batch():  # same effect around your own loop
    for row in rows:
        clew.add_claim(**row)
```

Both log progress (count, rate, ETA) at INFO every 100 claims, and so does a
full `export_claims_json()` over many claims. A block that raises still
exports the claims it stored. Blocks nest; only the outermost one exports.

## When the whole file is rebuilt anyway

The single-claim update falls back to the full rebuild when the current file
cannot be trusted to match the store apart from that claim:

- no file yet, or one written by another schema or clew version;
- claims added or removed while the export was off;
- an exception node in the claim's chain (the top-level `exceptions` list is
  shared across claims).

`SCITEX_CLEW_AUTO_EXPORT_CLAIMS`: `0` turns the automatic export off, `full`
rebuilds every claim after each add (the behaviour before 0.54.0).
`clew.export_claims_json()` is always the full rebuild.
