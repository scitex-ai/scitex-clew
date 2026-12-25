---
name: scitex-clew
description: |
  [WHAT] Hash-based reproducibility verification for scientific pipelines — SHA-256 fingerprints every input/output file, builds a provenance DAG, and rechecks hashes on demand (git-status-like).
  [WHEN] Use whenever the user asks to "verify a run", "check if results are reproducible", "did this pipeline change?", "trace where this figure came from", "audit the DAG", "rerun the whole pipeline and compare", "register a manuscript claim", "link a figure to its source session", "stamp a file's provenance", or "show the Mermaid DAG of my experiments".
  [HOW] Drop-in replacement for ad-hoc `md5sum` logs, `dvc status`, Snakemake hash tracking, and manual "did I rerun this?" checks. Uses SciTeX's PostgreSQL store; auto-integrates with `@stx.session` and `stx.io.save/load`.
tags: [scitex-clew]
allowed-tools: mcp__scitex__clew_*
primary_interface: cli
interfaces:
  python: 2
  cli: 3
  mcp: 2
  skills: 2
  http: 0
---

# scitex-clew

Hash-based verification tracking for reproducible science. Provenance goes to the per-host PostgreSQL store. Auto-integrates with `@stx.session` and `stx.io` when scitex is present.

## Why clew — the broken-twin incident

Two same-named scripts once both looked like the source of one table;
the wrong one fabricated timestamps and showed near-chance numbers.
Claim→source binding makes "which code produced this value" have one
answer, so clew registration is mandatory for every manuscript value
(ADR-0021). The full story is in the package README.

## Forced, not asked

Clew vouches only for what went through recorded sessions. An AI agent that is
only *asked* to use SciTeX leaves most of its shell work unrecorded, so make the
recorded way the only way: [35_forced-use.md](35_forced-use.md).

## Installation & import

`pip install scitex-clew` provides `import scitex_clew`; installing `scitex`
provides `scitex.clew`. Both use the same module.

```python
import scitex_clew                  # standalone
scitex_clew.status(...)
```

## Sub-skills

* [01_installation.md](01_installation.md) — pip install + verify
* [02_quick-start.md](02_quick-start.md) — minimal usage
* [03_python-api.md](03_python-api.md) — public callables
* [04_cli-reference.md](04_cli-reference.md) — `clew` subcommands
* [05](05_verify-claim-contract.md) — `verify_claim` consumer contract: return shape, status vocabularies, palette + display collapse, DB precedence, re-verify recipe
* [06](06_minimal-pruned-graph-and-claim-values.md) — pruned graph + claim value-vs-source; [07](07_evidence-provider.md) — live-paper evidence ([28](28_live-paper-supplement.md): supplement); [08](08_evidence-bundle.md) — signed bundle; [09](09_moving-records-between-stores.md) — move records between stores
* [10_common-workflows.md](10_common-workflows.md), [12_mcp-tools-for-ai-agents.md](12_mcp-tools-for-ai-agents.md) — workflows + MCP access
* [11](11_host-project-store.md) — a host's per-project store for a block: `clew.project_store(dsn, project_scope=...)`, `clew.store_target(name)`; per-thread, no env mutation
* [13](13_registered-source-gate.md) — registered-source whitelist + amber `unsourced` verdict: `clew register-source`, hash-pinned manifest, signing, `clew grounding`, exit `17`
* [15_zero-dep-session.md](15_zero-dep-session.md) — `clew.session()`, the zero-dependency recorder (fallback for `@stx.session`)
* [16_unconscious-capture.md](16_unconscious-capture.md), [17_killed-runs-journal.md](17_killed-runs-journal.md), [31](31_child-processes.md) — capture, kills, child processes
* [18_moving-the-project-directory.md](18_moving-the-project-directory.md) — lineage follows a moved or copied project: `clew store list-roots` / `clew store rebase`
* [19_manuscript-provenance-marks.md](19_manuscript-provenance-marks.md) — `clew export-tex` writes the manuscript's provenance marks (clew_rendered.tex, incl. the explanation); `clew store provision` creates every Clew store
* [24_citation-claims.md](24_citation-claims.md) — citations as their own kind of claim: `register_citations` records the bib entry (file + hash) and a DOI resolution record (offline resolver, field-by-field match)
* [32_claim-sync.md](32_claim-sync.md) — `sync_claims` / `clew claim sync`: one registrar's current claim set; unlisted claims withdrawn
* [20_env-vars.md](20_env-vars.md), [14_grouping.md](14_grouping.md) — env vars + DAG-node grouping
* [21](21_agentic-reasoning.md) — when AI agents should call Clew
* [35](35_forced-use.md) — **forced use**: asking an agent is not enough; finish check, CI check, data only through recorded runs
* [23](23_offline-runs.md) — other machines: shared DSN or `clew records import --rebase`; `declare-exception` / `declare-withheld`; `offline-run write|validate|ingest`; exception nodes, exit `25` warning
* [22](22_agentic-reasoning-examples.md) — anti-patterns, a worked example
* [25](25_source-references.md) — hash-pinned rectangles and time ranges within project artifacts
* [26](26_many-claims.md) — `add_claims` / `claims_batch`: bulk, one export
* [27](27_claim-supports.md) — `supports=`: claims on claims
* [29](29_git-provenance.md) — git commits in records; `clew git verify`; Live Paper `source-version.json`; `write_source_version`
* [30](30_verification-levels.md) — `clew verify --level N`; `verdict_of`; [33](33_verify-lint.md) — `--lint`

## Commands and tools

Read the live surface instead of a copy:

```bash
clew --help-recursive        # every CLI command and option
clew mcp list-tools -vv      # every clew_* MCP tool with arguments
clew list-python-apis -v     # the public Python API
```

`clew verify` (no arg) is the agent DONE gate: exit `0` only when every
registered claim is source-verified; distinct nonzero codes for the
fabrication case (`10`), missing/changed source (`11`/`12`), missing
lineage under `--strict` (`13`), ungrounded-against-a-registered-source
(`17`, when the [source gate](13_registered-source-gate.md) is active),
no claims (`20`), and a lineage through a hand-declared step such as an
[offline run](23_offline-runs.md) (`25`, a warning unless
`--fail-on-exception`). Per-pattern severity
(`error`/`warning`/`ignore`) is tunable in `.scitex/clew/config.yaml`. All
codes, per command: [34_exit-codes.md](34_exit-codes.md).

## Environment

See [20](20_env-vars.md).

- [GUI plugin workflow](40_gui-plugin.md) — leaf-owned standalone and hosted interfaces.
