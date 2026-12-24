---
description: |
  [TOPIC] Evidence bundle — clew's portable, signed exchange format
  [DETAILS] `.scitex/clew/evidence-bundle.json` (scitex-clew.evidence-bundle 1.1.0) travels with the repo so a third party verifies and re-runs the evidence WITHOUT the host store; `clew bundle keygen|export|verify|rerun`; Ed25519 signature over canonical JSON; shipped JSON Schemas; store-free rerun report (scitex-clew.rerun-report 1.3.0; `--work-dir` keeps the replay; every cited DOI looked up again: present/absent/unavailable/exception/no_doi; `--strict` fails on absent, exit 30 CITATION_ABSENT).
tags: [scitex-clew-evidence-bundle]
---

# Evidence bundle (exchange format 1.1.0)

Runs and claims live in the host store (`scitex_dev.store.host_store()`), which
a journal, reviewer or remote CI cannot reach. `clew bundle export` writes them
to **`<root>/.scitex/clew/evidence-bundle.json`** — commit it with the code —
and `clew bundle verify` / `clew bundle rerun` check it from a checkout alone.

```bash
pip install 'scitex-clew[sign]'                 # cryptography + jsonschema
clew bundle keygen --out ~/.scitex/clew/bundle.key     # 0600; keep OFF the repo
clew bundle export --sign-key ~/.scitex/clew/bundle.key
clew bundle verify .scitex/clew/evidence-bundle.json --json   # exit 0 = ok
clew bundle rerun  .scitex/clew/evidence-bundle.json --json --timeout 1800
```

## Document

`schema` `scitex-clew.evidence-bundle`, `schema_version` `1.1.0`,
`exported_at`, `clew_version`, `project {project_id, root_name}`, then:

| key | content |
|---|---|
| `runs[]` | `run_id`, `script`, `argv`, `interpreter {name, version}`, `cwd`, `inputs {relpath: sha256}`, `outputs {…}`, `external_inputs [{path\|uri, sha256}]`, `status`, `started_at`, `finished_at` (+ `script_sha256`, `command`, `run_dir`) |
| `edges[]` | `{parent, child}` run ids |
| `claims[]` | `claim_id`, `claim_type`, `location {file,line,label}`, `stated_text`, `stated_value`, `precision`, `source {file, locator}`, `state` (supported / not_supported / not_checkable / no_evidence_graph — the evidence-provider vocabulary), `reason`, `producing_runs`, `graph` (evidence-report graph shape) |
| `citations[]` | optional (1.1.0): `cite_key`, `doi`, `outcome` (the citation check's), `group` (verified / exception / suspect / failed), `reason`, `checked_at`, `resolver`, `source` (the record the DOI resolved to) — from the project's citation store |
| `signature` | optional `{alg: ed25519, key_id, public_key, value}` |

* **Paths** are repo-relative POSIX. A file outside the root is an
  `external_inputs` entry named by the in-project path it was read through,
  else `<external>/<file name>` — never an absolute host path.
* **argv** is replayed as `<python> <argv…>` from `cwd`; in-project absolute
  arguments are rewritten relative to `cwd`.
* **Runs exported** by default: the newest successful producer of each output
  whose recorded hash still matches the file on disk (the runs that made THIS
  snapshot). `--all-runs` exports the whole history.
* **precision** describes clew's claim-check tolerance
  (`_claim/_locator.py:compare`): `declared` abs/rel_tol verbatim, else
  `implied` by the written precision (`2.0` → ±0.05, `p = 0.003` → ±0.0005),
  `exact` for non-numeric values; `fields` per located field.
* **Signature** = Ed25519 over `json.dumps(doc minus "signature",
  sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()`;
  `key_id` = first 16 hex of sha256(raw public key). Signing is pluggable
  (`scitex_clew._exchange.Signer` / `Verifier`, `register_verifier`). Key
  policy is not decided: keys are files; pin one with `verify --expect-key-id`.

Schemas ship in the wheel: `scitex_clew/_exchange/evidence-bundle.schema.1.1.0.json`
(`$id` `https://scitex.ai/schemas/scitex-clew/evidence-bundle/1.1.0`; 1.0.0 still
shipped, and `bundle verify` validates a bundle against the version it declares) and
`rerun-report.schema.1.3.0.json` (`…/rerun-report/1.3.0`; 1.2.0, 1.1.0 and 1.0.0 still shipped). Consumers ignore
unknown keys; additive changes keep the major version.

## verify (store-free, read-only)

Schema validity, signature (`signed: false` when absent), and every recorded
input/output/script hash against the files under `--project-root`. Missing
files are findings, not crashes (`--allow-missing` makes them warnings).
Exit 0 ok, 1 findings (JSON `findings[]` with `code`), 10 when the bundle
records no file to check.

**Which tree is checked.** Without `--project-root`, the tree is the bundle's
OWN project (`<root>/.scitex/clew/<file>` → `<root>`, else the git work tree
holding the file; a linked worktree is its own tree, never the shared git dir).
It must be the working directory's project too; if the two differ the command
exits 2 (`ambiguous project root`) instead of guessing. A loose bundle file in
no project is checked against the working directory's project. `verify`,
`rerun` and `export` always print `project root: <path> (<rule>)` (JSON:
`project_root`, `project_root_source`; `rerun --json` prints it on stderr).
Read that line: it is the tree the verdict is about.

## rerun (store-free; EXECUTES PROJECT CODE)

Copies the tree (minus `.git`) to a temp dir, deletes every recorded output,
replays the runs in topological order with an explicit env (clew capture and
journal off, `SCITEX_STORE_DSN` pointing at no server, HOME/TMPDIR inside the
temp dir), compares outputs' sha256 and recomputes each claim from
`source + locator` with the same tolerance. Never writes the project root,
never touches a store, adds **no sandbox** — run it inside an isolated
container. `--work-dir DIR` (absent or empty) replays there and KEEPS it; the
report then names `work_dir`, each run's `run_dir` and each output's
`resolved_path` (relative to `work_dir`) so a host-side verifier can hash
exactly the compared files. Report: `schema` `scitex-clew.rerun-report` 1.3.0, `bundle_sha256`,
`executable`, `runs[] {run_id, exit_code, status: reproduced|differs|failed|skipped,
outputs[], stderr_tail}`, `claims[] {claim_id, status: reproduced|differs|not_checkable,
stated_value, recomputed_value, tolerance}`. Exit 0 iff every run reproduced
and no claim differs, 10 when the bundle holds no run (`message` says so). Notebook runs are `skipped`.

### Cited references: still in the database?

Rerun also asks the DOI resolver again for every cited reference in the
bundle (`citations[]`) — not only "was it found once" but "is it still
there". Report `citations[] {cite_key, doi, exported_outcome, state, reason,
resolver, resolver_kind, checked_at}`, `citation_summary {present,
present_online, absent, unavailable, exception, no_doi}` and
`citation_resolver [{name, version, date, endpoint, kind}]`
(the sources asked, with the corpus package version or a snapshot's content
hash and date when the resolver can tell).

| state | meaning |
|---|---|
| `present` | the DOI still resolves, to the same DOI, and title / first author / year still match the exported record |
| `present_online` | as `present`, but the record came from an online source (Crossref, PubMed, DataCite) because no offline corpus holds the DOI; `resolver` names it |
| `absent` | the resolver answered, but the DOI no longer resolves, now resolves to another DOI, or its record changed |
| `unavailable` | the resolver could not answer (none configured, not installed, unreachable, failed), or only an offline corpus / index answered and lacks the DOI — never counted as absent |
| `exception` | declared by hand (`manually_verified`, no DOI): kept as declared with its reason, not looked up |
| `no_doi` | no DOI and no declared exception: nothing to look up |

The resolver is the one clew's citation check uses
(`SCITEX_CLEW_CITATION_RESOLVER`: `auto`, `offline`, a comma list of
`crossref-local` / `openalex-local` / `crossref` / `pubmed` / `datacite`,
or a `.json` snapshot);
`--resolver SETTING` overrides it for one rerun, `--no-recheck-citations`
skips the re-check (`citations: []`, summary and resolver `null`). The
re-check never changes `executable`. Without `--strict` it never changes the
exit code either: it is reported only.

**`--strict`** (Python `rerun_bundle(..., strict=True)`): an `absent` citation
fails the rerun with exit **30 `CITATION_ABSENT`** (when the runs and claims
reproduced; a failed reproduction is exit 1 `NOT_REPRODUCED` first).
`unavailable` never fails — an unreachable resolver is not evidence of
absence — and neither do `exception` and `no_doi`. A project can lower it in
`.scitex/clew/config.yaml` (`verify: {severity: {citation_absent: warning}}`).
The report records `strict`, `exit_code` and `exit_name`.

The text output adds one line:

```
  citations: 1 present, 1 absent, 0 unavailable, 1 exception, 1 no DOI [absent: gone2001] (resolver: crossref-local 0.5.1)
```

Plain `clew verify` and `clew bundle verify` stay hash-only: they never look a DOI up.
