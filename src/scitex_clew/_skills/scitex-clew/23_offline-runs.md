---
description: |
  [TOPIC] Computation on other machines (HPC, collaborators) and declared exceptions with a reason
  [DETAILS] Preferred: runs on another machine record into the SAME project store (a Postgres DSN reachable from the cluster, `SCITEX_STORE_DSN` + `SCITEX_CLEW_PROJECT`) or into a store there that is merged in with `clew records export` / `clew records import --rebase CLUSTER_ROOT=LOCAL_ROOT` (paths re-rooted so records from every machine line up). A step that cannot be re-run here is declared with `clew declare-exception SESSION --reason "..."` (`scitex_clew.declare_exception`). Fallback when no store is reachable at all: a manifest (`manifest.yaml` + `files.csv`) via `clew offline-run write` / `validate` / `ingest`. Either way the step is an `exception` node with its reason; present files are hash-checked, absent ones stand as declared, it is never re-run; claims downstream read `exception`. `clew verify` reports exit 25 EXCEPTION as a warning (also under --strict); `--fail-on-exception` makes it an error.
tags: [scitex-clew-offline-runs]
---

# Computation on other machines, and declared exceptions

A GPU job on a cluster, a collaborator's machine, a vendor pipeline: the
lineage should still read

```
raw data -> remote step (exception, with a reason) -> local sessions -> claims
```

never "its outputs are root inputs". Pick the first route that works:

| Route | When | How |
|---|---|---|
| A. same store | the cluster reaches the project's Postgres | on the cluster: `SCITEX_STORE_DSN=postgresql://user@host:port/db SCITEX_CLEW_PROJECT=<project scope>`; here: `clew store rebase --from <cluster root> --to <local root>` |
| B. merge stores | the cluster has a store of its own (its own Postgres, or the per-user local store) | there: `clew records export --out records.json`; here: `clew records import records.json --project-scope <scope> --rebase <cluster root>=<local root>` (idempotent; DML only) |
| C. manifest | no store reachable at all | `clew offline-run write` there, `clew offline-run ingest` here (below) |

Clew stores paths in resolved form against a project root; `--rebase` /
`clew store rebase` re-root every record from the cluster's root onto this
checkout, so records from any machine line up. Paths outside the root stay
absolute (external).

## Declaring an exception (routes A and B)

A recorded step that cannot be re-run where claims are verified:

```bash
clew declare-exception 2026Y-12M-01D-10h00m00s_GPU1 \
    --reason "GPU computation is heavy; rerunning it under Clew is impractical"
```

Python: `scitex_clew.declare_exception(session_id, reason)`. A reason is
required. The run becomes `provenance = exception`; its files present here
are still hash-checked (a changed one fails), files not on this host stand as
declared, `clew rerun-dag` never executes it, and claims downstream read
`exception` with the reason. (A run marked `exception` by other means, without
this declaration, keeps the strict rule: a missing file fails it.)

## Withheld inputs (a redacted copy is published)

When the published copy replaces a sensitive input (e.g. recording start
dates in a config file) with a stand-in and the real file stays on the
private machine, declare it there:

```bash
clew declare-withheld config/recordings.yaml \
    --reason "withheld for privacy (data agreement)"   # or --sha256 <real content>
```

Python: `scitex_clew.declare_withheld(path, reason, sha256=None)`. Every run
that read exactly those bytes records `{path, sha256, reason}`. Where the
real file is present, it is hash-checked as usual (claims stay `verified`);
where it is absent or a stand-in, the input stands as declared, the run reads
as an exception ("recordings.yaml withheld: <reason>") and claims downstream
read `exception` — same report as above. Whole files only for now.

## Route C: the manifest fallback

### 1. On the remote host: describe the run

After the job, from the project root (nothing but `scitex-clew` needed, no store):

```bash
clew offline-run write --out run_manifest --step calc_pac \
    --reason "GPU PAC on the cluster; sessions there cannot reach a store" \
    --script scripts/calc_pac.py --config config/PAC.yaml \
    --input raw_ecog=data/raw --output pac_db=data/pac_db \
    --no-hash-inputs            # inputs too large to hash: size + mtime only
clew offline-run validate run_manifest   # validate before copying
```

Python: `scitex_clew.write_offline_manifest(out_dir, step=..., reason=...,
inputs={role: [paths]}, outputs={role: [paths]}, script=..., config=[...])`.
A job may also write the two files itself; the format:

`manifest.yaml`

| Field | Required | Meaning |
|---|---|---|
| `step` | yes | name of the step |
| `reason` | yes | why it cannot be re-run where claims are verified |
| `strictness` | no | only `exception` is accepted |
| `project_root` | no | the root ON THAT HOST; absolute paths under it are made relative |
| `host`, `job`, `partition` | no | where it ran (may be the manifest job's, if the original is unknown) |
| `started_at`, `finished_at` | no | ISO times of the computation |
| `status` | no | `success` (default) / `failed` |
| `code` | no, recommended | `script`, `script_sha256`, `script_last_commit`, `repo_head`, `script_dirty` |
| `config` | no | `[{path, sha256}]` config files the step read (recorded as inputs) |
| `counts` | no | `[{role_kind: pac_db/output, n: 9250}, ...]`, checked exactly per role/kind (a truncated list is refused) |
| `n_inputs`, `n_outputs`, `n_files`, `n_<role>` | no | legacy counts, checked (`n_<role>` counts every row of the role); only a warning when `counts` is present |
| `missing_inputs` | no | inputs referenced but absent at run time (or `missing_inputs.txt` beside it, `missing: <path>` per line); reported and put in the reason |
| `files_csv` | no | default `files.csv` beside the manifest |
| `environment`, `inputs`, `outputs`, others | no | kept in the run's metadata |

`files.csv` — one row per file; tens of thousands of rows are fine:

| Column | Meaning |
|---|---|
| `kind` | `input` or `output` (a `role` of `input`/`output` works without it); any other kind, e.g. `sidecar` (SQLite -shm/-wal), is counted and reported but not recorded |
| `role` | free label, e.g. `raw_ecog_h5`, `pac_db` |
| `path` | project-relative; an absolute path outside `project_root` = a file outside the project |
| `size` | bytes |
| `mtime` | epoch seconds or ISO 8601: when the bytes were written |
| `sha256` | 64 hex; may be empty for an input (then identified by size only — weaker, reported) |

### 2. Here: ingest

```bash
clew offline-run ingest run_manifest            # --dry-run to preview, --json
```

* One run node, `provenance = exception`, `exception_reason` = the reason,
  plus what the record shows is weak ("the script had uncommitted changes",
  "N input(s) identified by size only").
* Paths resolve against THIS host's project root and are stored like every
  other record. Files outside the project are marked external.
* Each output row carries its `mtime`, so a local session that read it later
  binds to this run by content hash. Ingest order does not matter.
* The node id is derived from the manifest + file list: re-ingesting the same
  files updates the same node.
* Outputs without `sha256` cannot link downstream sessions (warned).

## Verify (all routes)

| Situation | Result |
|---|---|
| declared file present here, hash (or size) matches | checked, passes |
| declared file present here, changed | the run fails -> downstream claims `STALE_LINEAGE` |
| declared file not on this host (raw data, 400 GB of outputs, a scratch dir) | taken as declared, listed, not failed |
| script present here and edited since | fails, like a tracked run |
| `clew rerun-dag` / `clew rerun-claims` | never executes it; hash-checks instead. Exit `0` when the other runs were reproduced, `10` when one was not or when every run is such a step (nothing was run), `20` without claims |
| `clew chain` / `clew dag` | hash-checked like above: exit `0` passed, `10` failed |

A claim whose lineage passes through the node: stored status `verified`,
reader status **`exception`** ("matches its source, but a hand-declared step
is not checked") — the lowest passing level, never green.

In the evidence report (1.7.0) such a claim carries `declared_exception`:
`{"reason": …, "steps": [scripts]}`; its `state` stays `supported` and its `reason`
says that a step was declared by hand and not re-run. No such step: no key.

`clew verify` prints, per such claim:

```
[OK] verify claims: 1/1 verified -> OK (exit 0)
  warnings (tolerated): EXCEPTION
  [EX] OK             paper.tex:L1 = 0.5 [ok]
      exception: offline-summarise_signal-1a2b3c4d5e6f (not re-run) — GPU job on the cluster; ...
```

| Mode | Exception on a lineage |
|---|---|
| `clew verify` | warning, exit 0 |
| `clew verify --strict` | warning, exit 0 (allowed, always reported) |
| `clew verify --fail-on-exception` | error, exit `25 EXCEPTION` |
| `.scitex/clew/config.yaml` `verify: {severity: {exception: error}}` | error for the project |

`clew verify <session_id>` on the node lists each file: `DECLARED (not on this
host)`, `SIZE ONLY (no sha256)`, `EXTERNAL`.

## Worked example

`examples/offline_run/run_example.sh` (synthetic data): raw CSV -> "remote"
step described with `clew offline-run write` -> ingest -> local session ->
registered claim -> `clew verify` shows `exception` with the reason;
`--fail-on-exception` exits 25.
