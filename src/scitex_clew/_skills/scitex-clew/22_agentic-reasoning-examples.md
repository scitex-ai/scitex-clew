---
description: |
  [TOPIC] Agentic Reasoning — rationale, anti-patterns, worked example
  [DETAILS] The *why* behind the agentic-reasoning discipline in 21_agentic-reasoning.md: what you gain by registering every intermediate (reuse of valid steps, claim-granular tamper detection, durable final-answer provenance), which values to register vs. skip, and an end-to-end five-step RNA-seq analysis mapping each step to its Clew API call. Read after 21_agentic-reasoning.md when you want the motivation and a concrete template, not just the rules.
tags: [scitex-clew-agentic-reasoning-examples]
---

# Agentic Reasoning with Clew — rationale and example

This page accompanies [21_agentic-reasoning.md](21_agentic-reasoning.md). That page is the *when-to-call* discipline (the required behavior + the `clew verify` DONE gate); this one is the *why* plus a worked example.

## What you get for following this discipline

Reuse of steps that are still valid. Clew does not store results or answer a call from a cache, but it tells you which recorded outputs still match their inputs and script (`clew_chain`, `clew_dag`). Read those files instead of computing them again. `clew.rerun_dag(targets, skip_unchanged=True)` skips unchanged runs in the same way.

Tamper detection at claim granularity. If any input changes — even one byte in a data file, even one character in a parameter — `clew verify` fails the claims that rest on it. Claims that do not rest on it stay verified. This means you can localize where a divergence began without re-running the entire chain.

Final-answer provenance. The `clew_chain` call from any future inspector returns the full path from the answer back to the source data and code. The agent's reasoning is no longer ephemeral; it survives the conversation as a queryable graph.

## What to avoid

Do not produce final answers without a passing `clew_dag` verification. Do not register every single trivial value (loop counters, intermediate arrays for plotting) — register the *claims* that back the answer, not the implementation noise. Do not use generic ids like `value_1`, `temp`, `result`; the id is the only handle a future inspector has on the value.

Do not use this skill in single-step tasks where the agent's job is just to call one function and return its output. The overhead of registration is not worth it for trivially-traceable computations. The threshold is roughly three or more intermediate values, or any value the agent produced through a non-trivial choice (which method, which threshold, which subset).

## Example: a five-step analysis

The agent receives raw RNA-seq counts plus the question "which condition shows the strongest pathway enrichment?". The five steps and their API calls (each step is an `@stx.session` run, so its files are recorded):

1. Load and normalize the counts. Save via `stx.io.save(normalized, "counts_normalized.csv")`. Auto-recorded.
2. Compute differential expression per condition. Each condition's DE table → `stx.io.save(de_acute, "de_acute.csv")` etc. Auto-recorded.
3. Map RefSeq IDs to gene symbols → `stx.io.save(mapping, "refseq_to_symbol.json")`. Auto-recorded.
4. Run pathway over-representation per condition → `stx.io.save(pathways, "pathways.json")`. Register `n_sig` of each condition (acute, chronic_r1, chronic_r2, chronic_r3):

   ```python
   clew.add_claim(
       file_path="answer.md", claim_type="value",
       claim_id="acute_n_sig_pathways", claim_value="12",
       source_file="pathways.json", source_keys={"pointer": "/acute/n_sig"},
   )
   ```

5. Pick the winning condition → `stx.io.save({"q1": winner}, "answer.json")`. Register the final answer with the claims it rests on:

   ```python
   clew.add_claim(
       file_path="answer.md", claim_type="text",
       claim_id="q1_answer", claim_value="chronic round 2",
       source_file="answer.json", source_keys={"pointer": "/q1"},
       supports=["acute_n_sig_pathways", "chronic_r2_n_sig_pathways"],   # and the others
   )
   ```

Before answering, `clew_dag(target_files="answer.json")` must return `is_verified=True`: it takes file paths, not claim ids. If it does not, look at the entries of `runs` whose `is_verified` is false. Then `clew verify --strict` must exit `0`; it checks the claims.

## Summary

The discipline is not optional. A value that is not registered is not checked, and a claim whose source no recorded run produced fails `clew verify --strict`. In return, any later reader can trace the answer to its data and code.
