# SciTeX Clew (<code>scitex-clew</code>)

<p align="center">
  <a href="https://scitex.ai">
    <img src="docs/scitex-icon-navy-inverted.png" alt="SciTeX" width="80">
  </a>
</p>

<p align="center"><b>Trace every manuscript claim back to the code and data that produced it.</b></p>

<p align="center">
  <a href="https://scitex-clew.readthedocs.io/">Full Documentation</a> · <code>uv pip install "scitex-clew[all]"</code>
</p>

<!-- scitex-badges:start -->
<p align="center">
  <a href="https://pypi.org/project/scitex-clew/"><img src="https://img.shields.io/pypi/v/scitex-clew?label=pypi" alt="pypi"></a>
  <a href="https://pypi.org/project/scitex-clew/"><img src="https://img.shields.io/pypi/pyversions/scitex-clew?label=python" alt="python"></a>
  <a href="https://scitex-clew.readthedocs.io/"><img src="https://img.shields.io/readthedocs/scitex-clew?label=docs" alt="docs"></a>
</p>
<p align="center">
  <a href="https://github.com/scitex-ai/scitex-clew/actions/workflows/release-ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/scitex-ai/scitex-clew/release-ci.yml?branch=develop&label=tests" alt="tests"></a>
  <a href="https://codecov.io/gh/scitex-ai/scitex-clew"><img src="https://img.shields.io/codecov/c/github/scitex-ai/scitex-clew/develop?label=cov" alt="cov"></a>
</p>
<!-- scitex-badges:end -->

---

## Problem and Solution

| # | Problem | Solution |
|---|---------|----------|
| 1 | **Unverified claims** — reviewers cannot tell which code and data produced a number in a manuscript. | **Claim back-trace** — each registered claim resolves to the runs and files behind it in a hash-linked DAG. |
| 2 | **Silent drift** — outputs change after the code or inputs move on, and nobody notices. | **Hash verification** — `clew verify` re-hashes recorded files and names the first broken link. |
| 3 | **Logging is extra work** — provenance tools need calls researchers forget to make. | **Unconscious capture** — `@stx.session` and `stx.io` record inputs, scripts and outputs as a side effect. |

> **Why claim binding matters.** In a seizure-forecasting analysis
> (2026-06-30) two same-named scripts produced "Table 03". One fabricated
> timestamps and showed near-chance numbers; the other used the real time
> column. Both looked like the source until each claim had to resolve to one
> registered session. That incident made clew registration mandatory for every
> manuscript value (ADR-0021).

Clew establishes provenance (this result came from this code and data,
unchanged), not correctness. The name is the thread Ariadne gave Theseus to
find his way back through the labyrinth.

## Quick Start

### Try it first

Write a local record of the input and output of one calculation, using invented data. The example uses an offline manifest and needs no database.

```bash
pip install scitex-clew
```

Copy this into `example.py` and run `python example.py`.

```python
import csv
from pathlib import Path

from scitex_clew import write_offline_manifest

Path("measurements.csv").write_text("reading\n10\n14\n", encoding="utf-8")
with open("measurements.csv", encoding="utf-8") as source:
    values = [int(row["reading"]) for row in csv.DictReader(source)]
Path("summary.txt").write_text(f"Mean: {sum(values) / len(values):g}\n", encoding="utf-8")

manifest = write_offline_manifest(
    "record", step="mean", reason="Example run",
    inputs={"measurements": ["measurements.csv"]},
    outputs={"summary": ["summary.txt"]},
)
print(manifest)
print(Path("summary.txt").read_text().strip())
```

It prints:

```text
record/manifest.yaml
Mean: 12
```

Tested with 0.76.0.

### Recorded runs

These calls use an existing Clew run or output file and need PostgreSQL for the stored run records. See [Installation](#installation) below.

```python
import scitex_clew as clew

clew.status()                                   # git-status-like overview
clew.run("session_20250301_143022")             # verify one run (hash check)
clew.chain("output/figure.png")                 # trace a file's provenance chain
clew.dag(["output/figure.png"])                 # verify the DAG behind a target
clew.rerun("session_20250301_143022")           # re-execute in a sandbox and compare
```

<p align="center">
  <img src="src/scitex_clew/dag.png" alt="DAG verification example" width="80%"/>
</p>
<p align="center"><sub><b>Figure 1.</b> DAG verification. Green nodes are sessions whose recorded hashes still match disk; red nodes flag a drift.</sub></p>

## Demo

<p align="center">
  <a href="https://scitex.ai/demos/watch/clew-concept-clip/">
    <img src="https://scitex.ai/static/public_app/clew/short-clip-poster.jpg" alt="Clew concept clip — a thread of evidence (click to watch)" width="80%"/>
  </a>
</p>
<p align="center"><sub><b>Figure 2.</b> <a href="https://scitex.ai/demos/watch/clew-concept-clip/">Clew — a thread of evidence</a> (concept clip, narrated).</sub></p>

## Installation

```bash
uv pip install "scitex-clew[all]"
```

Requires Python >= 3.11. Records go to PostgreSQL through
`scitex_dev.store.host_store()`: `SCITEX_STORE_DSN` when set, otherwise a
per-user local store under `~/.scitex/store/local`, created on first use. The
local store needs the PostgreSQL server binaries (`initdb`, `pg_ctl`) from
your OS, conda, or `pip install 'scitex-dev[local-store]'` (Python <= 3.12).

## Architecture

```mermaid
graph LR
    S[Source<br/>01_download.py] --> I[Input<br/>raw_data.csv]
    I --> P[Processing<br/>03_analyze.py]
    P --> O[Output<br/>figure1.png]
    O --> C[Claim<br/>'Fig 1: p<0.05']
```

<p align="center"><sub><b>Figure 3.</b> The five node classes. Verification walks backward from a claim to its sources, checking every hash on the way.</sub></p>

| Mode | API | Answers |
|------|-----|---------|
| **Project** | `clew.dag()` | Is the whole project intact? |
| **Files** | `clew.dag(["output.csv"])` | Can I trust this specific file? |
| **Claims** | `clew.verify_claim("Fig 1")` | Is this figure or statistic still backed by the data? |

<p align="center"><sub><b>Table 1.</b> Three verification modes. Each supports cache verification (hash comparison) and re-run verification (sandbox re-execution).</sub></p>

What clew guarantees, each with its full statement in a skill page:

- **Verification covers only what a claim rests on.** `clew.prune(target)` (CLI `clew prune`) keeps the runs and files on a path to the target; claim verification uses this pruned graph. The pre-0.40 `slice` names remain as deprecated aliases until 1.0.0. [Pruned graph](src/scitex_clew/_skills/scitex-clew/06_minimal-pruned-graph-and-claim-values.md)
- **Caches never hide a change.** Each verification reads the recorded files again and compares their SHA-256; no earlier verdict is reused. [Python API](src/scitex_clew/_skills/scitex-clew/03_python-api.md)
- **Capture is automatic inside the project root.** Files read from outside it are recorded as external inputs with their hash. [Unconscious capture](src/scitex_clew/_skills/scitex-clew/16_unconscious-capture.md)
- **Killed runs keep their record.** A per-session journal is replayed on the next start. [Killed runs](src/scitex_clew/_skills/scitex-clew/17_killed-runs-journal.md)
- **Recording can be turned off.** `SCITEX_CLEW_CAPTURE=0` disables all automatic recording. [Environment variables](src/scitex_clew/_skills/scitex-clew/20_env-vars.md)
- **Large pipelines stay readable.** Groupers collapse per-subject files into one node with a Merkle root. [Grouping](src/scitex_clew/_skills/scitex-clew/14_grouping.md)

## Four Interfaces

<details open>
<summary>🐍 <strong>Python API</strong> ⭐⭐⭐ — <code>import scitex_clew as clew</code></summary>

<br>

```python
clew.add_claim("paper.tex", "statistic", line_number=42,
               claim_value="p = 0.003", source_file="results/stats.csv",
               claim_id="fig1_p")
clew.verify_claim("fig1_p")        # or "paper.tex:L42"
clew.mermaid(claims=True)          # Mermaid DAG diagram
```

`clew list-python-apis -v` prints the full API.
**[Full API reference](https://scitex-clew.readthedocs.io/en/latest/api/scitex_clew.html)**

</details>

<details>
<summary>💻 <strong>CLI</strong> ⭐⭐⭐ — <code>clew</code></summary>

<br>

```bash
clew status                          # overview
clew verify                          # verify every registered claim
clew dag --strict --json             # strict DAG check with failure attribution
clew export-evidence --out report.json
clew --help-recursive                # every command
```

A check exits `0` only when it passed, `10` when it failed or there was nothing
to check, and `20` when there are no claims. `clew verify` has one code per kind
of failure: [all exit codes](src/scitex_clew/_skills/scitex-clew/34_exit-codes.md).

**[Full CLI reference](https://scitex-clew.readthedocs.io/en/latest/cli.html)**

</details>

<details>
<summary>🔧 <strong>MCP Server</strong> ⭐⭐ — <code>clew mcp start</code></summary>

<br>

Agents verify runs, trace provenance and manage claims with the same
operations as the Python API. `clew mcp list-tools -vv` lists every tool with
its arguments.

**[MCP guide](https://scitex-clew.readthedocs.io/en/latest/mcp.html)**

</details>

<details>
<summary>📖 <strong>Skills</strong> ⭐⭐ — <code>clew docs list</code></summary>

<br>

Workflow pages for agents: claims, evidence bundles, the evidence provider,
capture boundaries and common workflows.

```bash
clew docs list
scitex-dev skills export --package scitex-clew   # install for Claude Code
```

</details>

## SciTeX Ecosystem

```mermaid
flowchart LR
    session["scitex-session"] -->|run hooks| clew["<b>scitex-clew</b>"]
    io["scitex-io"] -->|load/save hooks| clew
    scholar["scitex-scholar"] -->|resolved citations| clew
    clew -->|evidence-report<br/>entry point, no import| lp["scitex-live-paper"]
    lp -->|PDF viewer| rp["scitex-rich-pdf"]
```

<p align="center"><sub><b>Figure 4.</b> scitex-clew and the packages it is most often used with.</sub></p>

- **scitex-session** and **scitex-io** own running scripts and file I/O; clew subscribes to their hooks and records what they open and write.
- **scitex-scholar** resolves `\cite` keys; clew keeps the citation ledger and checks manuscript citations against it.
- **scitex-live-paper** renders the paper and per-claim state. It never imports clew: clew owns the evidence-provider adapter and reports through the `scitex-live-paper.evidence-report` contract, found by the `scitex.livepaper.renderers` entry point. [Evidence provider](src/scitex_clew/_skills/scitex-clew/07_evidence-provider.md)
- **scitex-rich-pdf** is the PDF viewer live-paper uses; clew does not touch it.

With the umbrella, one decorator records a whole run:

```python
import scitex as stx

@stx.session
def main(CONFIG=stx.INJECTED):
    data = stx.io.load("input.csv")      # recorded as input
    stx.io.save(process(data), "output.csv")  # recorded as output
    return 0
```

## Part of SciTeX

`scitex-clew` is part of [**SciTeX**](https://scitex.ai).

The SciTeX system follows the Four Freedoms for Scientific Research below, inspired by [the Free Software Definition](https://www.gnu.org/philosophy/free-sw.en.html):

>Four Freedoms for Scientific Research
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
