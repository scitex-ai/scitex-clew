---
description: |
  [TOPIC] Offline runs — steps computed where no Clew store was reachable (HPC jobs, other machines)
  [DETAILS] Describe the run on its host with a manifest (`manifest.yaml` + `files.csv`: step, reason, code identity, inputs/outputs with sha256 or size, project-relative paths) via `clew offline-run write` or by hand; check it with `clew offline-run validate`; record it here with `clew offline-run ingest` (`scitex_clew.ingest_offline_run`). It becomes a run node with status `exception` and its declared reason: raw data -> offline step -> local sessions -> claims, instead of treating its outputs as root inputs. Verification hash-checks its declared files that are present here, never re-runs it; claims downstream read `exception` (lowest passing level). `clew verify` reports it as a warning (exit 0, also under --strict); `--fail-on-exception` (severity key `exception`) makes it exit 25.
tags: [scitex-clew-offline-runs]
---

# Offline runs

Some steps cannot run where the claims are verified: a GPU job on an HPC
cluster whose nodes reach no database, a collaborator's machine, a vendor
pipeline. Without a record their outputs look like hand-made root inputs.
An offline run links them in:

```
raw data -> offline step (exception, with a reason) -> local sessions -> claims
```

## 1. On the remote host: describe the run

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
| `n_inputs`, `n_outputs`, `n_files`, `n_<role>` | no | counts, CHECKED against `files.csv` (a truncated list is refused) |
| `files_csv` | no | default `files.csv` beside the manifest |
| `environment`, `inputs`, `outputs`, others | no | kept in the run's metadata |

`files.csv` — one row per file; tens of thousands of rows are fine:

| Column | Meaning |
|---|---|
| `kind` | `input` or `output` (a `role` of `input`/`output` works without it) |
| `role` | free label, e.g. `raw_ecog_h5`, `pac_db` |
| `path` | project-relative; an absolute path outside `project_root` = a file outside the project |
| `size` | bytes |
| `mtime` | epoch seconds or ISO 8601: when the bytes were written |
| `sha256` | 64 hex; may be empty for an input (then identified by size only — weaker, reported) |

## 2. Here: ingest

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

## 3. Verify

| Situation | Result |
|---|---|
| declared file present here, hash (or size) matches | checked, passes |
| declared file present here, changed | the run fails -> downstream claims `STALE_LINEAGE` |
| declared file not on this host (raw data, 400 GB of outputs, a scratch dir) | taken as declared, listed, not failed |
| script present here and edited since | fails, like a tracked run |
| `clew rerun` / `rerun-dag` | never executes it; hash-checks instead |

A claim whose lineage passes through the node: stored status `verified`,
reader status **`exception`** ("matches its source, but a hand-declared step
is not checked") — the lowest passing level, never green.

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
