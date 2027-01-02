---
description: |
  [TOPIC] Env Vars
  [DETAILS] Environment variables read by scitex-clew at import / runtime.
tags: [scitex-clew-env-vars]
---

# scitex-clew — Environment Variables

| Variable | Purpose | Default | Type |
|---|---|---|---|
| `SCITEX_STORE_DSN` | Override for THE store this host uses. Owned by `scitex_dev.store.host_store()`, not by clew. | per-user local PostgreSQL (`~/.scitex/store/local`, UNIX socket, created on first use) | Postgres DSN |
| `SCITEX_CLEW_CAPTURE` | Whole-capture switch. `0`/`false`/`no`/`off` turns ALL automatic recording off: the `@stx.session` / `stx.io` hooks open no run, record no file, install no audit hook and never touch the store (one WARNING per process says so). Explicit API calls (`clew.session()`, `record_input`, `add_claim`, `verify`) still run. For no-recording baselines and runs you do not want recorded. See 16_unconscious-capture.md. | `1` (on) | bool |
| `SCITEX_CLEW_AUDIT_CAPTURE` | Inside a session, record files opened under the project root by any Python code (audit hook). `0`/`false`/`no`/`off` disables it for performance-sensitive runs (a WARNING says so); imported-code capture stays on. See 16_unconscious-capture.md. | `1` (on) | bool |
| `SCITEX_CLEW_NATIVE_CAPTURE` | Inside a session on Linux, record files under the project root that compiled code opens (Parquet, HDF5, SQLite, OpenCV). `0`/`false`/`no`/`off` disables it; the run's `capture.compiled_code.state` says so. Needs the `open` capture. See 16_unconscious-capture.md. | `1` (on) | bool |
| `SCITEX_CLEW_JOURNAL` | Kill-durable recording journal. Every queued row is also appended to a per-session journal so a run killed before close (SIGKILL, OOM, harness timeout) is recovered at the next clew start; also gates the SIGTERM/SIGHUP handlers. `0`/`false`/`no`/`off` turns it off (a kill then loses the queued rows). See 17_killed-runs-journal.md. | `1` (on) | bool |
| `SCITEX_CLEW_JOURNAL_DIR` | Where journals live (one sub-directory per machine). Must be a local, persistent path the user owns — never `/tmp`. | `$SCITEX_DIR/clew/journal` (`~/.scitex/clew/journal`) | path |
| `SCITEX_CLEW_FLUSH_SECONDS` | The oldest queued row waits at most this long before a recording flushes the queue to the store (visibility for long runs; durability comes from the journal). `0` = flush every row. | `30` | float (s) |
| `SCITEX_CLEW_AUTO_EXPORT_CLAIMS` | How `claims.json` follows claim changes. `0` = no automatic export; `full` = rebuild every claim after each add; default = update only the changed claim (full rebuild when the file is out of step). See 26_many-claims.md. | `1` (incremental) | `0` / `1` / `full` |
| `SCITEX_CLEW_DEBUG_MODE` | Enable verbose tracing for claim execution and DAG re-run. | `false` | bool |
| `SCITEX_API_KEY` | API key for registering a hash with the SciTeX registry (`SCITEX_REGISTRY_URL`). | unset | string |
| `SCITEX_REGISTRY_URL` | SciTeX registry that records a hash with a trusted timestamp. | `https://scitex.ai` | string (URL) |

Store resolution (`scitex_dev.store.host_store()`): `SCITEX_STORE_DSN` if
set, otherwise the per-user local PostgreSQL over a private UNIX socket
(created and started on first use). There are only those two steps, and
neither names a remote host. A set but unreachable `SCITEX_STORE_DSN` fails
loudly rather than falling through, and a host that manages a node of a
shared deployment (`~/.scitex/pg` exists) is refused the local default.

clew has **no database file** and no clew-specific path variable.
`SCITEX_CLEW_DB_PATH` is retired and has no effect.

Storage is per-HOST; RECORDS are still per-project. Every project on one
machine shares the one database, where clew's stores are separated by
store `name` (`runs`, `file_hashes`, `claims`, `citations`, …) and each
project's records are separated by a `project` identity column. That
column matters because `claim_id` and `cite_key` are chosen by the author:
without it, two manuscripts citing `smith2020` would be one row.

`SCITEX_CLEW_PROJECT` overrides the project scope. Unset, the scope is
the id persisted at `<root>/.scitex/clew/project-id` (minted with the
first record, gitignored; reading a project writes nothing into it), so it travels with the directory on a move. Every
checkout mints its own id — a linked `git worktree` included, so two
worktrees running the same pipeline never see each other's records (clew
0.41-0.57 shared the main checkout's id instead). Sharing is only ever
explicit — `SCITEX_CLEW_PROJECT=<main id>`, or the main checkout's id file
copied into the worktree — and a worktree sharing its main checkout's scope
logs a warning on every run.

## Feature flags

- **opt-in:** `SCITEX_CLEW_DEBUG_MODE=true` to enable debug tracing (verbose, default off).
- **opt-out:** `SCITEX_CLEW_CAPTURE=0` turns all automatic recording off;
  `SCITEX_CLEW_AUDIT_CAPTURE=0` only the `open()` capture;
  `SCITEX_CLEW_EXTERNAL_CAPTURE=0` only external-input recording.
  `SCITEX_CLEW_JOURNAL=0` turns off the kill-durable journal (and the
  SIGTERM/SIGHUP handlers).

## Config files (`.scitex/clew`)

Beyond env vars, scitex-clew reads layered YAML config from the SciTeX
`.scitex/<pkg>` convention (`pkg = clew`):

| Scope | Path | Precedence |
|---|---|---|
| user | `$SCITEX_DIR/clew/` (default `~/.scitex/clew/`) | low |
| project | `<git-root>/.scitex/clew/` | high (overrides user, per key) |
| explicit | `clew verify --config PATH` (file or dir) | highest |

Within a scope, `config.yaml` is the base and any `config/*.yaml` files are
deep-merged on top (sorted by name) — the `{config.yaml, config/}` shape.
`$SCITEX_DIR` relocates the user-scope root.

Keys clew reads:

| Key | Use |
|---|---|
| `verify.severity` | severity per pattern, below |
| `verify.require_support` | claim types that need supports ([27](27_claim-supports.md)) |
| `capture.external` | files read outside the project ([16](16_unconscious-capture.md)) |
| `capture.child_processes` | programs to ignore ([31](31_child-processes.md)) |
| `git.public_url` | web address of a Git service whose remote has a host without a dot ([29](29_git-provenance.md)) |
| `grouper` | graph grouping ([14](14_grouping.md)); taken whole from the highest scope that has it |

`verify.severity` sets what each pattern does to `clew verify` (`error` fails the run / blocks DONE, `warning` is reported but
tolerated, `ignore` is dropped):
Under `--strict`, a pattern that is `error` by default stays `error`: no settings file can lower it.

```yaml
verify:
  severity:
    unverified: error      # the fabrication case
    source_missing: error
    hash_mismatch: error
    no_lineage: warning    # only fires under --strict, which promotes it to error
    no_claims: error
```

Absent config → the built-in defaults above. A malformed file, an unknown
pattern key, or an invalid severity value **raises** (fail-loud, no silent
fallback).

## Audit

```bash
grep -rhoE 'SCITEX_[A-Z0-9_]+' $HOME/proj/scitex-clew/src/ | sort -u
```
