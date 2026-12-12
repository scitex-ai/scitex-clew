---
description: |
  [TOPIC] Claims that rest on other claims (supports)
  [DETAILS] add_claim(supports=[...]): a conclusion sentence is verified through the value/statistic/figure/table claims, citations and code/config files it rests on; SUPPORT_FAILED / SUPPORT_MISSING / CLAIM_CYCLE; opt-in --require-support text (UNSUPPORTED).
tags: [scitex-clew-claim-supports]
---

# Claims that rest on other claims

A sentence such as a conclusion is an inference that rests on evidence, not
on a file of its own. Register it with what it rests on; Clew then checks the
chain of evidence (not whether the inference is valid).

```python
import scitex_clew as clew

clew.add_claim("paper.tex", "statistic", claim_id="t_test_p",
               claim_value="p = 0.003", source_file="results/stats.json")
clew.add_claim("paper.tex", "figure", claim_id="fig2", source_file="fig2.png")
clew.add_claim("paper.tex", "text", claim_id="conclusion",
               claim_value="Hence the effect is robust.",
               supports=["t_test_p", "fig2", "cite:Smith2020"])
clew.add_claim("paper.tex", "text", claim_id="methods_lr",
               claim_value="We trained with lr = 0.01.",
               supports=["file:config/train.yaml"])
```

| Entry | Meaning |
|---|---|
| `<claim_id>` | a value, statistic, figure or table claim |
| `cite:<key>` | a citation claim (`register_citations`) |
| `file:<path>` | a code or config file, SHA-256 pinned at registration |

A text claim is never evidence. Self-support, a text claim as a support and a
cycle are refused at registration (`ValueError`). A support may be registered
after the claim that names it.

Definitions, hypotheses and speculation are plain prose: no claim, no verdict.

## Verification

`clew verify` verifies every claim's supports first (each once per pass) and
reports the worse of the claim's own check and its supports':

| Code | Exit | When |
|---|---|---|
| `SUPPORT_FAILED` | 26 | an upstream claim fails (the detail names it and the path, `conclusion -> mid -> leaf`), a citation fails, or a pinned file changed or is gone |
| `SUPPORT_MISSING` | 27 | the entry names nothing registered |
| `CLAIM_CYCLE` | 28 | the supports lead back to the claim |
| `UNSUPPORTED` | 29 | opt-in: `clew verify --require-support text` (or config `verify: {require_support: [text]}`) and a text claim has no supports |

A claim with supports and no source of its own verifies when all its
supports verify; its status then reads `verified`. Per-claim findings are in
`ClaimVerification.supports` (`--json`: `claims[].supports`).

## Storage and legacy

Supports live in the claim's existing `metadata` column (reserved keys
`clew:supports`, `clew:support_files`), so stores keep working without any
schema change; `Claim.metadata` returns the caller's keys only. Claims from an
older `register_intermediate` (supports packed into `claim_value`) still read
back their supports; `clew claim migrate-supports` (or
`clew.migrate_claim_supports()`) stores them natively, mapping an
intermediate's name to its claim id. `register_intermediate` now uses `name`
as the claim id.

## Evidence report

Contract `scitex-live-paper.evidence-report` 1.6.0: the claim's graph holds
one `claim` node per upstream claim or citation (and an `input` node per
file), each with its own `state`, joined by `supports` edges from supporter to
supported.
