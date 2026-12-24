---
description: |
  [TOPIC] Claim-set sync
  [DETAILS] `sync_claims(registrar, document, claims)` / `clew claim sync` make a list of claims the current set of one registrar and document: claims are added or updated, and that registrar's claims for that document that are no longer listed are withdrawn (kept as history, dropped from claims.json and totals). Other registrars' and documents' claims are never touched.
tags: [scitex-clew-claim-sync]
---

# Claim-set sync

When claims come from a spec (a `claims.yaml`, a manuscript compiler's list of
figures), removing a claim from the spec must remove it from the store too.
Plain `add_claim` calls cannot do that: they only ever add. `sync_claims` takes
the **complete current set** from one registrar and makes the store match it.

```python
import scitex_clew as clew

report = clew.sync_claims(
    "my-paper-claims",          # registrar: who registers this set
    "manuscript",               # document: what the set belongs to
    [
        {"claim_id": "n_subjects", "file_path": "paper.tex", "line_number": 12,
         "claim_type": "value", "claim_value": "24",
         "source_file": "results/summary.json",
         "source_keys": {".": {"pointer": "/n"}}},
        clew.ClaimSpec(file_path="paper.tex", claim_type="figure",
                       claim_id="fig:accuracy", source_file="figs/acc.png"),
    ],
    dry_run=False,
    project_root=None,          # default: from the working directory
)
print(report.summary())         # my-paper-claims / manuscript: added 1, updated 0, unchanged 1, withdrawn 2, conflicts 0
report.to_dict()                # {"added": [...], "updated": [...], "unchanged": [...], "withdrawn": [...], "conflicts": [...], ...}
```

```bash
clew claim sync --registrar my-paper-claims --document manuscript --from claims.yaml --dry-run
clew claim sync --registrar my-paper-claims --document manuscript --from claims.yaml
```

`claims.yaml` is a list of claims, or a mapping with a `claims:` list. Each
entry takes `add_claim`'s keys: `file_path`, `claim_type`, `claim_id`,
`line_number`, `claim_value`, `source_file`, `source_session`, `value`,
`source_keys`, `tolerance`, `metadata`, `source_references`, `supports`. Relative paths resolve against
`--project-root` (default: the current directory). MCP: `clew_sync_claims`.

## Rules

| Case | What happens |
|---|---|
| id not in the store (or withdrawn earlier) | **added** |
| id owned by this registrar + document, fields changed (or the source or a `file:` support changed) | **updated** (re-registered; status back to `registered`) |
| id owned by this registrar + document, nothing changed | **unchanged** (not rewritten; its verification status is kept) |
| owned by this registrar + document, not in the set | **withdrawn** |
| id owned by another registrar or document, or registered without a registrar | **conflict**: left alone; CLI exits 1 |

- Ownership is `metadata["registrar"]` and `metadata["document"]` (also on
  `Claim.registrar` / `Claim.document`). `sync_claims` writes both; an
  `add_claim` caller may set them too.
- A claim registered without a registrar is never withdrawn by any sync.
- A spec file without a `claims` list is refused. To withdraw the whole set, write
  `claims: []`.
- **Withdrawn** = status `withdrawn` and the row hidden. The row and its
  history stay in the store; it is excluded from `list_claims`, `claims.json`,
  the manuscript feed and every total. Syncing it again restores it.
- Give each claim a stable `claim_id`. Without one the id is derived from
  location, type and value, so rewording or moving the claim withdraws the old
  claim and adds a new one.
- An empty set withdraws all of this registrar's claims for the document.
- `dry_run=True` / `--dry-run` reports the same lists and writes nothing.
