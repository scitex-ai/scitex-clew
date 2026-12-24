---
description: |
  [TOPIC] Verification levels and honest verdicts
  [DETAILS] `verify_levels(level)` / `clew verify --level N` / MCP `clew_verify_levels`: L1 link, L2 value re-read, L3 re-run (premium), L4 isolated rebuild (premium, unavailable yet); one verdict per claim — verified / unverifiable / contradicted — with the level reached, recorded with its time.
tags: [scitex-clew-verification-levels]
---

# Verification levels and honest verdicts

## Levels (how hard the claim was checked)

| Level | Name | Shown to readers | What it proves | Cost |
|---|---|---|---|---|
| 1 | `link` | 記録一致 / Record match | source still hashes to the recorded bytes; lineage holds | cheap |
| 2 | `value` | 元資料一致 / Source match | + the stated value was re-read from the source (needs `source_keys`) | cheap |
| 3 | `rerun` | 再計算一致 / Re-run match | the recorded computation re-ran in a sandbox and reproduced its outputs | costly, **premium** |
| 4 | `rebuild` | 隔離環境一致 / Clean-room match | re-run in an isolated environment rebuilt from the record (container) | costly, **premium**; reported `unavailable` until a rebuild runner exists |

This extends the older `VerificationLevel` enum (`_chain/_types.py`):
`CACHE` = level 1, `RERUN` = level 3; its `REGISTERED` is a timestamp
attestation (`clew stamp`), orthogonal to depth.

## Verdicts (what the check can honestly say)

| Verdict | Meaning | Japanese label |
|---|---|---|
| `verified` | proven at `achieved_level` | 「元資料一致：…」 |
| `unverifiable` | the link cannot be proven (source changed / missing / no recorded computation / nothing linked). **Not** "the result is wrong." | 「つながりを確認できません（元資料が変わった）。結果が誤りとは限りません」 |
| `contradicted` | a re-read value (L2) or a re-run (L3+) differs | 「結果が一致しません（元資料の値が記載と異なる）」 |

Outcome → verdict table: `OUTCOME_VERDICTS` in `_levels/_vocabulary.py`
(e.g. `HASH_MISMATCH`, `STALE_LINEAGE`, `NO_LINEAGE` → `unverifiable`;
`VALUE_MISMATCH` → `contradicted`; `OK` / `VALUE_UNCHECKED` / `EXCEPTION`
→ `verified`).

## What no level shows: the right value from the wrong script

A claim bound to another script that gives the same value is `verified` at every level,
because its evidence holds. Only the author knows which script was meant. Two things help:

- `clew verify` prints `source changed: ...` when a claim comes from another script than
  before. It cannot notice a script that was wrong from the first registration.
- `clew claim diff <claim_id>` shows what differs between the earlier claim graph and
  today's.

Details: page 06.

## Use

```python
r = clew.verify_levels(2, strict=True)      # record=True writes each verdict
r["claims"][0]["verdict"], r["claims"][0]["achieved_level"], r["claims"][0]["label"]["ja"]
clew.claim_level_history("auc")              # [{"level": "L2", "status": "verified", "verified_at": ...}]
```

CLI: `clew verify --level N [--strict] [--fail-on-exception]
[--require-support T] [--config C] [--json]`. Never more lenient than plain
`clew verify` with the same options: when that gate fails, its exit code is
kept (e.g. `24 VALUE_UNCHECKED` under `--strict`, although that claim's
verdict is `verified` at level 1 -- see its `gate_severity`); otherwise exit
0 only when every claim is `verified`, else 1. The result's `gate` gives the
plain gate's `exit_code` / `exit_name` / `ok`. MCP: `clew_verify_levels`. The evidence report gives
each claim `verification: {verdict, achieved_level, reason, label}` next to
the unchanged contract `state`.

## One claim's verdict: `verdict_of` (for apps writing their own bundles)

```python
cv = next(c for c in clew.verify_all_claims().claims if c.claim_id == "auc")
claim = next(c for c in clew.list_claims() if c.claim_id == "auc")
v = clew.verdict_of(claim, cv.outcome)               # pure: no I/O, no re-run
# {"verdict": "verified", "achieved_level": 2,
#  "reason": {"en": ..., "ja": ...}, "label": {"en": ..., "ja": ...}}
```

The same dict the evidence report carries as `verification`. `claim` may be
`None` or any object with `source_keys` (non-empty + outcome `OK` -> level
2); an unknown outcome name gives `unverifiable`, never `verified`.
`unverifiable` means the link cannot be proven -- not that the result is
wrong; show it that way (its label ends "the result may still be right").

Python only, on purpose: its input is an in-process claim object plus an
outcome. The CLI/MCP surface for the same per-claim verdicts is
`clew verify --level N --json` / `clew_verify_levels`.
