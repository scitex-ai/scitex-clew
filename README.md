<!-- ---
!-- Timestamp: 2026-03-11 12:29:46
!-- Author: ywatanabe
!-- File: /home/ywatanabe/proj/scitex-clew/README.md
!-- --- -->

# SciTeX Clew (<code>scitex-clew</code>)

<p align="center">
  <a href="https://scitex.ai">
    <img src="docs/scitex-logo-blue-cropped.png" alt="SciTeX" width="400">
  </a>
</p>

<p align="center">
  <a href="https://scitex-clew.readthedocs.io/">Full Documentation</a> · <code>uv pip install scitex-clew[all]</code>
</p>

<!-- scitex-badges:start -->
<p align="center">
  <a href="https://pypi.org/project/scitex-clew/"><img src="https://img.shields.io/pypi/v/scitex-clew?label=pypi" alt="pypi"></a>
  <a href="https://pypi.org/project/scitex-clew/"><img src="https://img.shields.io/pypi/pyversions/scitex-clew?label=python" alt="python"></a>
  <a href="https://github.com/ywatanabe1989/scitex-clew/actions/workflows/rtd-sphinx-build-on-ubuntu-latest.yml"><img src="https://img.shields.io/github/actions/workflow/status/ywatanabe1989/scitex-clew/rtd-sphinx-build-on-ubuntu-latest.yml?branch=develop&label=docs" alt="docs"></a>
</p>
<p align="center">
  <a href="https://github.com/ywatanabe1989/scitex-clew/actions/workflows/pytest-matrix-on-ubuntu-py3-11-3-12-3-13.yml"><img src="https://img.shields.io/github/actions/workflow/status/ywatanabe1989/scitex-clew/pytest-matrix-on-ubuntu-py3-11-3-12-3-13.yml?branch=develop&label=tests" alt="tests"></a>
  <a href="https://codecov.io/gh/ywatanabe1989/scitex-clew"><img src="https://img.shields.io/codecov/c/github/ywatanabe1989/scitex-clew/develop?label=cov" alt="cov"></a>
</p>
<!-- scitex-badges:end -->

---

## Problem

Scientific publications are growing exponentially — accelerated by LLM-assisted writing — yet peer review remains a manual bottleneck. 70% of researchers report failed replication attempts, and only 11-36% of high-profile findings are successfully reproduced. Existing tools (pre-registration, containerization, workflow managers) address whether research *could be* reproduced, but not whether it *has been*.

## Solution

SciTeX Clew records every artifact produced during research — code, data, figures, statistics — into a **hash-linked DAG (directed acyclic graph)**. This creates a **verifiable knowledge graph** of scientific experiments, which can be explored by humans or AI agents.

Named after the thread Ariadne gave Theseus to trace his path through the labyrinth, Clew serves two purposes:

1. **Reproducibility verification** — confirm that outputs remain unchanged and that every step in the pipeline is intact.
2. **Research logic comprehension** — visualize and navigate the structural skeleton of a research project, from raw data through analysis to manuscript claims.

The DAG is a structured, machine-readable representation of an entire research project — enabling both human reviewers and AI agents to inspect, verify, and understand the logic programmatically. It lets you:

- **Verify** that outputs remain consistent with recorded hashes
- **Trace** provenance chains from any file back to its source
- **Visualize** the structural logic of a research project as a navigable graph
- **Re-execute** scripts in a sandbox to confirm reproducibility
- **Link** manuscript claims to the computational sessions that produced them

### Case Study: The Broken Twin

A real incident (NeuroVista seizure-forecasting analysis, 2026-06-30) shows why claim→source binding matters. Two same-named "warning-metrics Table 03/04" scripts coexisted in the repository:

- **Broken twin** — `compute_warning_tables.py` fabricated timestamps (`times = arange(n) * 60 s`) from a block-ordered CSV that had no time column. On that surrogate timeline, a uniform-Poisson alarm *beat* the real model: AUC 0.46, IoC < 0.
- **Valid script** — `_table03_warning_fullwindow.py` used the real `window_datetime` column with `forecasting.evaluate_stream`: sensitivity 0.70, specificity 0.96, 0.17 false positives/h, 10.7 min median lead time, IoC +0.56.

Without a claim→source→`@stx.session` binding, both scripts were equally plausible as "the source" of the table. Hours went into diagnosing the broken twin, and near-chance numbers were almost shipped. With clew, "which code produced this value?" has exactly one answer: the claim resolves to its registered source session, and the broken twin — which has no registered claim — cannot masquerade as evidence. This incident drove **ADR-0021**: clew registration is mandatory for every manuscript value.

### Five Node Classes

Every node in the DAG is classified into one of five semantic roles:

| Class | Role | Examples |
|-------|------|----------|
| **Source** | Data acquisition scripts | `01_download.py`, `collect.sh` |
| **Input** | Raw data and configuration | `raw_data.csv`, `config.yaml` |
| **Processing** | Transform and analysis scripts | `03_analyze.py`, `train.R` |
| **Output** | Intermediate and final data products | `results.csv`, `figure1.png` |
| **Claim** | Manuscript assertions tied to evidence | `"Fig 1 shows p<0.05"`, `"Table 2"` |

<p align="center"><sub><b>Table 1.</b> Five node classes. Classification is inferred automatically from file extensions and session roles, or set explicitly via <code>set_node_class()</code>.</sub></p>

This classification turns the DAG into a navigable map of the research project. The key operation is **backpropagation from claims to sources**: starting from a manuscript assertion (claim), Clew traces backward through outputs, processing scripts, and inputs to the original raw data — verifying every hash along the way.

### Three Verification Modes

| Mode | Scope | API | Description |
|------|-------|-----|-------------|
| **Project** | Entire pipeline | `clew.dag()` | Verifies every session recorded in the database in topological order. A navigation map for ongoing project monitoring. Answers: *"Is the whole project intact?"* |
| **Files** | Specific outputs | `clew.dag(["output.csv"])` | Traces backward from target files through their dependency chain and verifies each session. Answers: *"Can I trust this specific file?"* |
| **Claims** | Manuscript assertions | `clew.verify_claim("Fig 1")` | Verifies individual claims linked to source sessions. Answers: *"Is this figure/statistic still backed by the data?"* |

<p align="center"><sub><b>Table 2.</b> Three verification modes. Each mode supports both <b>cache verification</b> (millisecond hash comparison) and <b>re-run verification</b> (sandbox re-execution with <code>rerun_dag</code> / <code>rerun_claims</code>).</sub></p>

### Pruning: Only What a Claim Rests On

`clew.prune(target_or_claim)` (CLI: `clew prune`) cuts the provenance graph down to the runs and files on a path that ends at the target, and returns a `PrunedGraph`. Level 0 is the run-level closure, level 1 (`LEVEL_ON_PATH`, the default) keeps only files on a path to the target, and level 2 (`LEVEL_DECLARED`) also honours per-output `derived_from` declarations. `chain`/`dag`/`mermaid` take `minimal=True` to verify or draw the pruned graph only, and claim verification always uses the level-1 pruned graph. The literature calls this operation provenance or program slicing (Weiser 1981; noWorkflow for Python).

**Renamed in 0.39.0 (deprecated aliases, no hard break).** The operation was called `slice` before 0.39.0. Every old name still works and emits a `DeprecationWarning`; the aliases stay until 1.0.0:

| Deprecated (≤ 0.38) | Use (≥ 0.39) |
|---|---|
| `clew.slice(...)` | `clew.prune(...)` |
| `clew slice ...` (CLI) | `clew prune ...` |
| `clew.ProvenanceSlice` | `clew.PrunedGraph` |
| `ChainVerification.slice` / `DAGVerification.slice` | `.pruned` |
| `verify_run(slice_files=...)` | `verify_run(pruned_files=...)` |
| `scitex_clew._chain._slice` (`build_slice`, `SliceEdge`, `resolve_slice_target`) | `scitex_clew._chain._prune` (`build_pruned_graph`, `PrunedEdge`, `resolve_prune_target`) |
| `LEVEL_PATH_PRUNED` | `LEVEL_ON_PATH` (level 1; the old name read as "the pruned level of prune") |
| JSON key `"slice"` (`clew chain/dag --minimal --json`) | `"pruned"` (both keys are emitted) |
| JSON keys `slice_level` / `slice_counts` (graph JSON) | `prune_level` / `prune_counts` (both are emitted) |

The evidence-report contract (`scitex-live-paper.evidence-report`) has no field named after the operation, so its schema is unchanged.

### Verification Caching Guarantee

All caching in Clew is **content-keyed**: every cache key is a SHA-256 hash of live file bytes — no mtime logic exists anywhere in the package. Per-pass hash caches are created fresh for each verification pass and never persisted; the opt-in `rerun_dag(skip_unchanged=True)` skip re-hashes the script and every recorded input before skipping (skipped sessions are marked `level=CACHE`, never `RERUN`); and stored verdicts are an append-only history, never read back to skip live hashing. A cache can speed up verification but can never return "verified" for content that has changed. Full audited statement: [Verification caching — correctness guarantee](src/scitex_clew/_skills/scitex-clew/03_python-api.md).

### Capture Boundary: Inputs Outside the Project

Inside an `@stx.session` run, clew records every file the run opens under the project root, whichever library opened it. Data read from **outside** the root (a shared dataset on `/data`, `/scratch`, a NAS mount, `~/datasets`, a sibling project's outputs, or an in-project symlink such as `data/raw -> /mnt/shared/raw`) is recorded as an **external input**: its resolved path, content hash, size, mtime (for information only; verification compares hashes) and the in-project path used. A pruned graph cannot bundle these files, so `clew prune` lists them as *required but not bundled*. `clew verify` hash-checks them, and reports a missing one as `EXTERNAL_MISSING` (exit 22). Both the session close and `add_claim` warn about them. Interpreter, library, system and hidden tool-state files are never recorded; a temp-dir file is recorded only when it existed before the process started (staged by hand or by a wrapper), never when the run or its children made it. The include/exclude knobs and the full exclusion list are in [Unconscious capture](src/scitex_clew/_skills/scitex-clew/16_unconscious-capture.md).

### Turning Recording Off

`SCITEX_CLEW_CAPTURE=0` turns all of clew's automatic recording off for a process: the `@stx.session` and `stx.io` hooks open no run, record no file, install no audit hook and never touch the store, and one WARNING says so. Use it for a no-recording baseline or a run you do not want recorded; explicit calls (`clew.session()`, `clew.record_input`, `clew.add_claim`, `clew verify`) still run. `SCITEX_CLEW_AUDIT_CAPTURE=0` turns off only the `open()` capture. All variables: [Environment variables](src/scitex_clew/_skills/scitex-clew/20_env-vars.md).

### Killed Runs Keep Their Record

clew writes a session's rows to the store in one transaction, so a process killed before it closes (`SIGKILL`, the OOM killer, a container or agent-harness timeout) cannot run that write. Each session therefore also appends every recorded row, and every file its `open()` capture hashed, to a per-session journal as it happens (`~/.scitex/clew/journal/<host>/`, one append per row, no `fsync`). The next session start or `clew` command on that machine replays the journal of any process that died: the rows it never wrote, the captured inputs it never recorded, and its producer links. The run is then closed as `killed`. `SIGTERM` and `SIGHUP` are handled before the process dies, and an interpreter that exits with a session still open closes it as `incomplete`. Replay is idempotent. It never touches a live process's journal, and it skips journals written for a different store. `killed` and `incomplete` runs are failed runs for `clew verify`, but their rows still show what they read and wrote up to the kill. Run it by hand with `clew recover-journals [--dry-run]` or `clew.recover_journals()`, and turn it off with `SCITEX_CLEW_JOURNAL=0`. Details: [Killed runs](src/scitex_clew/_skills/scitex-clew/17_killed-runs-journal.md).

### Which Directory Is the Project

The project root decides clew's capture boundary, its store scope (`<root>/.scitex/clew/project-id`), the `claims.json` export location and the project-scope config (`<root>/.scitex/clew/config.yaml`). Inside an `@stx.session` run clew uses the root **scitex-session recorded** (`project_root` in the start metadata), so the two never disagree. Standalone (the `clew` CLI, the Python API) clew applies the same rule itself, first match wins: explicit `project_root=` > `$SCITEX_SESSION_PROJECT_ROOT` > git work-tree root (not one at `$HOME`) > nearest ancestor holding `.git`/`.hg`/`.svn`, `pyproject.toml`, `setup.cfg`, `setup.py`, `scitex/.scitex-structure-version` or `scripts/` + `config/` > the working directory. The search stays below `$HOME` and `/` and stops at mount points; `.scitex/` is not a marker. `scitex_clew._db._paths.project_root_info()` reports the root and the rule that chose it, and every run records it as `metadata["clew_project_root"]`. A project id that older clew left in the wrong place (e.g. `scripts/.scitex/clew/`) is kept in use, never moved, and warned about with the exact `mv` command.

**Conformance:** `tests/scitex_clew/conformance/project-root-vectors.json` is byte-identical to scitex-session's `tests/scitex_session/conformance/project-root-vectors.json`, and both suites run their resolver against it. A change to the rule must update `scitex_clew/_core/_project_root.py`, `scitex_session/_lifecycle/_project_root.py` and the vector file in **both** repositories.

### Evidence for scitex-live-paper

clew is an evidence provider for [scitex-live-paper](https://github.com/ywatanabe1989/scitex-live-paper) and implements its provider-neutral contract `scitex-live-paper.evidence-report` **1.1.0**. Neither package imports the other. clew registers the entry point `scitex.livepaper.renderers` → `clew` (`port = "evidence"`). For each registered claim it reports the `verify --strict` outcome as `supported` / `not_supported` / `not_checkable` / `no_evidence_graph` with a plain reason, plus the claim's level-1 pruned graph as its minimal evidence graph. `clew export-evidence --out report.json` writes the same report to a file. The schema is vendored version-pinned in `src/scitex_clew/_evidence_provider/`. Details: [Evidence provider](src/scitex_clew/_skills/scitex-clew/07_evidence-provider.md).

### Grouping for Readable DAGs

Large pipelines emit many per-patient / per-fold files. The grouping API collapses related files into a single DAG node while preserving every underlying hash via a **Merkle root** — aggregate verification remains cryptographically meaningful.

```python
from scitex_clew.groupers import pattern_grouper, auto, compose
import scitex_clew as clew

clew.mermaid(claims=True, grouper=compose(
    pattern_grouper(r"P\d{2}"),   # collapse P01, P02, ..., P15
    auto(),                        # sensible directory + bundle fallbacks
))
```

Project default via `<project_root>/.scitex/clew/config.yaml` (auto-loaded):

```yaml
grouper:
  type: compose
  steps:
    - {type: pattern, regex: 'P\d{2}'}
    - {type: directory, min_size: 10}
    - {type: auto}
```

The same JSON/dict schema works across Python, CLI (`--grouper`), MCP (`{"grouper": {...}}`), and the YAML config file. See the [grouping skill](src/scitex_clew/_skills/scitex-clew/grouping.md).

## Installation

Requires Python >= 3.10. Provenance is recorded in PostgreSQL, reached
through `scitex_dev.store.host_store()`: `SCITEX_STORE_DSN` when set,
otherwise a per-user local store under `~/.scitex/store/local` that is
created and started on first use — no configuration needed. It needs the
PostgreSQL server binaries (`initdb`, `pg_ctl`): from your OS
(`apt install postgresql`, `brew install postgresql@16`), conda, or
`pip install 'scitex-dev[local-store]'` (Python <= 3.12).

```bash
pip install scitex-clew
```

## Architecture

```mermaid
graph LR
    S[Source<br/>01_download.py] --> I[Input<br/>raw_data.csv]
    I --> P[Processing<br/>03_analyze.py]
    P --> O[Output<br/>figure1.png]
    O --> C[Claim<br/>'Fig 1: p<0.05']
    classDef src fill:#cfe8ff,stroke:#1f6feb
    classDef inp fill:#e6ffec,stroke:#1a7f37
    classDef proc fill:#fff8c5,stroke:#9a6700
    classDef out fill:#ffe0b2,stroke:#bc4c00
    classDef cl fill:#ffd6cc,stroke:#cf222e
    class S src
    class I inp
    class P proc
    class O out
    class C cl
```

```
scitex-clew/
├── src/scitex_clew/
│   ├── __init__.py              # status, run, chain, dag, rerun, mermaid
│   ├── _db/                     # hash-linked DAG store, Store-backed (package)
│   │   ├── __init__.py
│   │   ├── _core.py             # VerificationDB, connection mgmt
│   │   ├── _chain.py            # ChainMixin: get_chain, get_children, set_parent
│   │   ├── _queries.py          # VerificationQueryMixin
│   │   └── _parents.py          # Parent-session operations
│   ├── _hash.py                 # file + directory Merkle hashing
│   ├── _chain/                  # chain/DAG verification (types, ops, routes)
│   ├── _claim/                  # Claim CRUD + verification
│   ├── _citation/               # \cite -> scholar-verified source gate
│   ├── _core/                   # config, logging, node classes, public-API registry
│   ├── _attest/                 # external attestation
│   │   ├── _stamp.py            # Temporal stamping backends (file/RFC3161/Zenodo)
│   │   └── _registry.py         # Clew Registry client (scitex.ai)
│   ├── _rerun.py                # Sandbox re-execution
│   ├── _tracker.py              # Session tracking
│   ├── _register_intermediate.py# Agentic intermediate-value registration
│   ├── _viz/                    # Mermaid/HTML/Graphviz DAG rendering
│   ├── _estimate.py             # Pre-flight runtime/success estimate
│   ├── _examples.py             # Bundled example locator
│   ├── _linter_plugin.py        # scitex-linter plugin entry point
│   ├── _observers/              # scitex-io / scitex-session hook subscribers
│   ├── _groupers/               # Pattern / directory / auto / compose
│   │   ├── __init__.py
│   │   └── _config.py           # Per-project grouper config loader
│   ├── groupers.py              # Public re-exports
│   ├── _cli/                    # clew entrypoint (recursive --help)
│   ├── _mcp/                    # MCP server for AI agents
│   │   ├── server.py            # FastMCP server
│   │   └── tools/               # Tool definitions (skills, claims, hashing, stamping, verification)
│   └── _skills/scitex-clew/     # Workflow skill pages
└── tests/
```

## Quickstart

```python
import scitex_clew as clew

# Git-status-like overview
clew.status()

# Verify a run (hash check)
result = clew.run("session_20250301_143022")

# Trace a file's provenance chain
chain = clew.chain("output/figure.png")

# Verify the full DAG
dag_result = clew.dag(["output/figure.png"])

# Re-execute in sandbox and compare
rerun_result = clew.rerun("session_20250301_143022")
```

<p align="center">
  <img src="src/scitex_clew/dag.png" alt="DAG verification example" width="80%"/>
</p>
<p align="center"><sub><b>Figure 1.</b> Example DAG visualization. Green nodes indicate verified sessions; red nodes indicate hash mismatches. Clew traces the dependency graph backward from target files to raw data sources.</sub></p>

## Four Interfaces

<details open>
<summary><strong>Python API</strong></summary>

<br>

```python
import scitex_clew as clew

clew.status()                              # overview
clew.run("session_id")                     # verify one run
clew.chain("output/figure.png")            # trace provenance
clew.dag(["output/figure.png"])            # verify full DAG
clew.rerun("session_id")                   # sandbox re-execution
clew.mermaid(claims=True)                  # Mermaid DAG diagram
clew.add_claim("Fig 1 shows p<0.05", source_files=["fig1.png"])
```

> **[Full API reference](https://scitex-clew.readthedocs.io/en/latest/api/scitex_clew.html)**

</details>

<details>
<summary><strong>CLI Commands</strong></summary>

<br>

```bash
clew --help-recursive                      # Show all commands
clew status                                # Git-status-like overview
clew verify <session_id>                   # Verify a run
clew list                                  # List tracked runs
clew stats                                 # Database statistics
clew mermaid                               # Generate Mermaid diagram
clew list-python-apis                      # List Python API tree
clew mcp list-tools                        # List MCP tools

# Claims, hashing, stamping (F1)
clew claim add --file-path paper.tex --type statistic --value "p=0.003"
clew claim list
clew claim verify <claim_id>
clew hash-file path/to/data.csv
clew hash-directory path/to/dir/
clew stamp --backend file
clew list-stamps
clew check-stamp [STAMP_ID]

# Universal --json on every command (F5)
clew --json status
clew status --json
clew --json list --limit 20

# Strict DAG verification with failure attribution (F2)
clew dag --strict --json --target results/figure.csv
```

> **[Full CLI reference](https://scitex-clew.readthedocs.io/en/latest/quickstart.html)**

</details>

<details>
<summary><strong>MCP Server — for AI Agents</strong></summary>

<br>

AI agents can verify reproducibility and trace provenance autonomously.

| Tool | Description |
|------|-------------|
| `clew_status` | Git-status-like overview |
| `clew_run` | Verify a specific run |
| `clew_chain` | Trace file provenance chain |
| `clew_dag` | Verify full DAG (`strict=True` returns failure attribution, F2) |
| `clew_list_runs` | List tracked runs |
| `clew_stats` | Database statistics |
| `clew_mermaid` | Generate Mermaid DAG diagram |
| `clew_rerun_dag` | Rerun full DAG in sandbox |
| `clew_rerun_claims` | Rerun all claim-backing sessions |
| `clew_add_claim` / `clew_list_claims` / `clew_verify_claim` | Claim CRUD (F1) |
| `clew_hash_file` / `clew_hash_directory` | File/directory hashing (F1) |
| `clew_stamp` / `clew_list_stamps` / `clew_check_stamp` | Temporal stamping (F1) |

<sub><b>Table 3.</b> MCP tools available for AI-assisted verification. All tools accept JSON parameters and return JSON results.</sub>

```bash
clew mcp start
```

> **[Full MCP specification](https://scitex-clew.readthedocs.io/en/latest/api/scitex_clew._mcp.html)**

</details>

<details>
<summary><strong>Skills</strong></summary>

<br>

Skills provide workflow-oriented guides that AI agents query to discover capabilities and usage patterns.

```bash
clew skills list              # List available skill pages
clew skills get SKILL         # Show main skill page
scitex-dev skills export --package scitex-clew  # Export to Claude Code
```

| Skill | Content |
|-------|---------|
| `quick-start` | Basic API, session tracking, first verification |
| `cli-commands` | CLI reference (`clew status`, `clew verify`, etc.) |
| `mcp-tools-for-ai-agents` | MCP tool reference for AI agents |
| `common-workflows` | Claims, DAG patterns, stamps, reproducibility |

</details>

## Demo

<p align="center">
  <a href="https://scitex.ai/demos/watch/clew-concept-clip/">
    <img src="https://scitex.ai/static/public_app/clew/short-clip-poster.jpg" alt="Clew concept clip — a thread of evidence (click to watch)" width="80%"/>
  </a>
</p>
<p align="center"><sub>▶️ <b>Watch:</b> <a href="https://scitex.ai/demos/watch/clew-concept-clip/">Clew — a thread of evidence (concept clip, narrated)</a> — every claim linked back to its source.</sub></p>

<p align="center">
  <img src="src/scitex_clew/dag.png" alt="DAG verification example" width="80%"/>
</p>
<p align="center"><sub><b>Figure 2.</b> Live DAG verification. Green nodes are sessions whose recorded hashes still match disk; red nodes flag a drift. <code>clew dag --strict</code> walks claims back to raw data and prints the first failure.</sub></p>

## Part of SciTeX

`scitex-clew` is part of [**SciTeX**](https://scitex.ai). Install via
the umbrella with `pip install scitex[clew]` to use as
`scitex.clew` (Python) or `scitex clew ...` (CLI).

```python
import scitex

@scitex.session
def main(CONFIG=scitex.INJECTED):
    data = scitex.io.load("input.csv")    # auto-tracked as input
    result = process(data)
    scitex.io.save(result, "output.csv")   # auto-tracked as output
    return 0
```

All file I/O through `scitex.io` is recorded in the clew database:

```python
scitex.clew.status()              # overview
scitex.clew.run("session_id")     # verify
scitex.clew.mermaid(claims=True)  # DAG diagram
```

The SciTeX system follows the Four Freedoms for Research below, inspired by [the Free Software Definition](https://www.gnu.org/philosophy/free-sw.en.html):

>Four Freedoms for Research
>
>0. The freedom to **run** your research anywhere — your machine, your terms.
>1. The freedom to **study** how every step works — from raw data to final manuscript.
>2. The freedom to **redistribute** your workflows, not just your papers.
>3. The freedom to **modify** any module and share improvements with the community.
>
>AGPL-3.0 — because we believe research infrastructure deserves the same freedoms as the software it runs on.

---

<p align="center">
  <a href="https://scitex.ai" target="_blank"><img src="docs/scitex-icon-navy-inverted.png" alt="SciTeX" width="40"/></a>
</p>

<!-- EOF -->

GUI development follows the [leaf plugin workflow](src/scitex_clew/_skills/scitex-clew/40_gui-plugin.md). The new GUI and SDK capabilities are an unpublished local migration candidate.
