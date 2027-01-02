---
description: |
  [TOPIC] Pruned provenance graph + claim value-vs-source
  [DETAILS] clew.prune levels 0/1/2 and minimal= on chain/dag/mermaid; claim source_keys (RFC 6901 pointer, csv row+column), tolerance, native value/metadata fields, project_root=, VALUE_MISMATCH/VERIFY_ERROR/VALUE_UNCHECKED; claim text must state its value.
tags: [scitex-clew-minimal-pruned-graph-and-claim-values]
---

# Pruned graph and claim values

## Pruned provenance graph

`prune` is what the literature calls provenance/program slicing (Weiser
1981; noWorkflow). Before 0.40.0 it was `clew.slice` / `clew slice` /
`ProvenanceSlice` / `LEVEL_PATH_PRUNED`; those names still work with a
`DeprecationWarning` (now `clew.prune` / `clew prune` / `PrunedGraph` /
`LEVEL_ON_PATH`; result attribute `.pruned`, was `.slice`).

```python
sl = scitex_clew.prune("results/fig3.png", level=1)   # or a claim id / "paper.tex:L42"
sl.runs, sl.files, sl.edges           # only what lies on a path to the target
sl.counts()                           # {"runs", "files", "nodes", "edges"}
sl.dropped_outputs, sl.fallback_runs  # what level 1/2 pruned, and why not
from scitex_clew._chain._prune import compare_levels
compare_levels(["results/fig3.png"])  # {0: counts, 1: counts, 2: counts}

scitex_clew.chain("results/fig3.png", minimal=True)  # verify only pruned graph files
verify_dag(targets, minimal=True, level=2)
```

Level 0 = run-level closure; 1 = on-path (keeps every input of a kept
run, except config files recorded as loaded but never read; `sl.unread_config`
lists them, `keep_unread_config=True` / `--keep-unread-config` keeps them); 2 = honours per-output `derived_from` (`tracker.record_output(path,
derived_from=[inp])`), falling back to level 1 per undeclared run.

Declarations arrive without clew calls: `stx.io.save(obj, path,
derived_from=[path_or_loaded_obj])` hands them to `on_io_save`
(`kwargs["derived_from"]`), and figrecipe declares a figure rebuilt by
`fr.reproduce(recipe)` and saved unchanged as derived from the recipe and
its data files. Nothing is inferred: without a declaration level 2 equals
level 1. Recording the same bytes of a path twice in one run (figrecipe
records its image, then the `stx.io.save` that called it fires its hook)
keeps the declaration — an undeclared re-record does not erase it, a second
declaration is unioned; new bytes replace it.
`generate_dag_json` / `generate_mermaid_dag` take the same
`minimal=`/`level=`. Claim verification always uses the level-1 pruned graph.

`clew prune` prints each kept run as its input -> executable -> output
triplet; the run line names the script it executed (project-relative inside
the run's project root, absolute otherwise; `sl.scripts[sid]` /
`"scripts"` in `--json` hold `path`, full `hash`, `project_root`):

```text
prune level=1 runs=1 files=33 nodes=34 edges=33
  run 2026Y-11M-26D-23h46m25s_Osqs  script: scripts/paper/summarise_e3_claims.py (sha256 3f9a1c0be27d)
    <- /abs/project/config/DEV_RUNS.yaml
    -> /abs/project/data/paper_e3_faults/e3_claim_states.csv
```

The script is a run attribute, not a file node: it adds nothing to
`runs/files/nodes/edges` (a notebook run's notebook is the exception — it is
carried as a pruned graph file so the pruned graph can re-execute it). A run without a
recorded script prints `script: not recorded`.

## Claims: value vs source, native fields, `project_root=`

```python
scitex_clew.add_claim(
    "paper.tex", "value", claim_value="AUC = 0.91",   # display string
    source_file="results.json",
    value=0.91,                                       # checked value (else the display string)
    source_keys={".": {"pointer": "/test/auc"}},      # RFC 6901; csv: {"row": 3|{"split":"test"}, "column": "auc"}
    tolerance={"abs_tol": 0.01},                      # optional; else implied by written precision
    metadata={"section": "results"},
    claim_id="auc", project_root="/abs/path/to/my-paper",   # no chdir needed
)
scitex_clew.verify_claim("auc", project_root="/abs/path/to/my-paper")
# -> {"value_verified": True, "value_checks": [...], ...}
```

For a PDF source, `{"page": 4}` (1-based) records where a reader finds the value.
Nothing is read from the page, so the claim is `VALUE_UNCHECKED` (24), never verified.

`source_keys` is scitex-writer's shape (`{field | ".": locator}`, per-locator
`abs_tol`/`rel_tol`). A contradicting value is `VALUE_MISMATCH` (21); an
unreadable locator or a raising lineage walk is `VERIFY_ERROR` (19) — never
OK.

The display text must state the registered `value`: every number in `value`
has to be written in `claim_value` (within the declared tolerance, else the
text's own precision; `%`, `1.2e-3`, `1.2 × 10^-3`, `12,345`, `0.91 ± 0.02`
parse). A drifted text is `VALUE_MISMATCH` (21). Keep `value` to the numbers
the sentence states; other data belongs in `metadata`.

And the other way round: every number in the text must be in `value`, also the one
after `±` (`value={"auc": 0.91, "sd": 0.02}`). `VALUE_UNCHECKED` (24) are: a number
without one; a bound (`p < 0.001`) without a number of its own; a number from ten up
in words; a stated field without `source_keys`; a number resting on `supports` of
which none registers it; and a value that agrees only through a declared tolerance
wider than 1 %. Names and references (`Figure 3`, `95% CI`, `COVID-19`, `m^2`) are not
results. Not seen: digits glued to a letter (`CO2`, `group99`) and one to nine in
words.

No `source_keys`? A stated value (a `value`, or a number in a
`value`/`statistic` claim's text) is searched for in a json/yaml/csv/tsv/npy
source. Exactly one matching location justifies it (the report names it, so
it can be pinned as `source_keys`); none, several, or an unsearchable source
leave it `VALUE_UNCHECKED` (24): a warning, an error under `--strict`. `project_root=` is also accepted by `list_claims`, `verify_all_claims`,
`verify_claims_dag`, `remove_claim(s_by_prefix)`, `supersede_claim(s_by_prefix)`.
Re-adding a claim id after `remove_claim` makes it visible again. To withdraw claims that left a spec, use `sync_claims` ([32](32_claim-sync.md)).

## A claim whose value now comes from another script

Registering a claim again replaces its source. When the producing script is another one,
`clew verify` adds `source changed: until <date> the value of this claim came from
A (hash); since then it comes from B (hash)`. The outcome does not change, because the evidence holds. Which script is
right is the author's decision: report the notice, and run
`clew claim confirm-source <claim_id>` (`scitex_clew.confirm_source`) only on the author's word.

`clew claim diff <claim_id>` lists the scripts and files that differ between the two graphs
(`-` removed, `+` added, `~` changed); `--against <claims.json>` compares with an earlier
version of the paper. It compares recorded hashes and runs nothing.
