---
description: |
  [TOPIC] Moving, copying or mounting a project directory
  [DETAILS] Recorded lineage follows the project directory on the same store: each checkout keeps a project-root marker (`.scitex/clew/runtime/project-root.json`); when clew opens a project whose marker names another root that is gone (or is a symlink/mount to here), every record under it is re-keyed onto the current root. A copy beside its still-existing original is left alone with a warning. `clew store list-roots` lists recorded roots; `clew store rebase --from OLD [--to NEW] [--dry-run]` (`scitex_clew.rebase_store`) rebases explicitly. External paths stay absolute.
tags: [scitex-clew-moving-the-project-directory]
---

# Moving, copying or mounting a project

clew records paths absolute (`/home/u/paper/data/a.csv`), and the project's
scope travels with the directory (`.scitex/clew/project-id`). So that the
paths travel too, each checkout keeps a marker naming the root its records
were written at:

```
<root>/.scitex/clew/runtime/project-root.json   # regenerable, never committed
```

## What happens automatically

When clew opens a project (any command or API call, same store), it compares
the marker with the current root:

| Marker says | Old root now | clew does |
|---|---|---|
| this root | — | nothing (one small file read) |
| OLD | gone (moved, copied then deleted, container run dir removed) | re-keys every record under OLD onto this root; logs one line |
| OLD | a symlink or mount pointing here | same: re-keys onto the resolved root |
| OLD | still exists as another directory (a copy beside its original) | nothing; warns with the exact `clew store rebase` command |
| OLD containing this root, or inside it | — | nothing; warns (OLD inside: with the `clew store rebase` command) |

Re-keyed: runs (`script_path`, paths inside the run metadata), file hashes
(`file_path`, `derived_from`, an external input's in-project `via`), claims
(`file_path`, `source_file`) and citations (`manuscript_file`). Hashes,
statuses and every other field are kept: verify re-hashes the files at the
new place, so content stays the source of truth.

Paths outside OLD — system files, shared datasets, a sibling checkout's
outputs — are **never** rewritten. They stay absolute and are reported as
external.

## Explicit rebase

```bash
clew store list-roots                              # roots the runs were recorded at
clew store rebase --from /old/path/paper --dry-run # what would move
clew store rebase --from /old/path/paper           # --to defaults to the current root
clew store rebase --from /work/run-1234 --to /home/me/paper --json
```

```python
import scitex_clew as clew
clew.recorded_roots()                       # [{"root", "runs", "exists", "current"}, ...]
clew.rebase_store("/old/path/paper")        # -> {"runs", "file_hashes", "claims", "citations", "external", ...}
```

Use it when:

* a copy should take over the records while its original still exists (the
  two share one scope, so the records can point at only one of them);
* the store was written by clew < 0.43, before the marker existed, and the
  project already moved (`clew store list-roots` shows the old root as MISSING).

* a **nested checkout is deleted**: a git worktree kept inside the main
  checkout (`<repo>/.worktrees/<name>`, the Claude Code layout) wrote into
  the main checkout's scope under clew 0.41-0.57 (or when the scope was
  shared on purpose with `SCITEX_CLEW_PROJECT`), so those records are keyed
  under `<repo>/.worktrees/<name>/...` and turn `SOURCE_MISSING` once the
  worktree is removed. Adopt them into the checkout that contains it (a
  worktree now has its own scope, so new records never land there):

  ```bash
  clew store rebase --from <repo>/.worktrees/<name> --to <repo>
  ```

  Only paths under the worktree move (`<repo>/.worktrees/<name>/a` ->
  `<repo>/a`); the parent's own records and a sibling worktree's
  (`<repo>/.worktrees/<name>2/...`: matching is by whole path components)
  are untouched.

The rebase is idempotent. It refuses the filesystem root and a NEW root
inside the OLD one (`--from <repo> --to <repo>/.worktrees/<name>` would move
`<repo>/.worktrees/<name>/a` to `<repo>/.worktrees/<name>/.worktrees/<name>/a`).
`--from` equal to `--to` changes nothing. clew never does a nested rebase on
its own; when the marker names a directory inside the current root it warns
with the explicit command.

### When --to already has records of the same files

Rows moved beside rows already at `--to` for the same path (other runs,
other bytes: a copy or worktree re-run after the original) are history and
are kept side by side. Verify and registration pick a producer by content
(the run whose recorded hash is the bytes in question), never "whoever wrote
last". Only an identity clash refuses the rebase, writing nothing: the same
`(session, path, role)` already at `--to` with other bytes, which a move
would overwrite. `--dry-run` lists clashes too. Nothing is ever hidden or
dropped.

```bash
clew store rebase --from <repo>/.worktrees/<name> --to <repo> --dry-run
clew store rebase --from <repo>/.worktrees/<name> --to <repo> --rebind-by-disk
```

Which run a claim rests on stays the registrar's call. `--rebind-by-disk`
(`rebase_store(..., rebind_by_disk=True)`; `--resolve-by-disk` is its
0.60.0 name) binds each claim on a moved path to the newest run whose
recorded hash is the bytes on disk, listing every change (`rebound`) and
every claim whose bytes no run recorded (`not_rebound`, left as it is).
A value registered for other bytes stays and is reported as `VALUE NOT
UPDATED`: register that claim again.

## Adopting a merged worktree's records

Since 0.58 a linked git worktree has its own scope, so `store rebase` (one
scope) cannot hand its records to the main checkout. After the branch is
merged and the main checkout fast-forwarded, copy them across:

```bash
clew store adopt --from-worktree <repo>/.worktrees/<name> --dry-run   # copies, kept claims, clashes
clew store adopt --from-worktree <repo>/.worktrees/<name>             # --into defaults to the main worktree
clew store adopt --from-worktree <repo>/.worktrees/<name> --into <repo> --rebind-by-disk --json
```

```python
clew.adopt_worktree("<repo>/.worktrees/<name>", dry_run=True)  # -> {"copied", "claims_kept", "conflicts", "rebound", ...}
```

Runs, file hashes, session parents, environments, claims and citations of
the worktree's scope are copied into the main checkout's scope, paths under
the worktree root re-keyed onto the main root. Copied runs and file hashes
are added as history beside the main scope's own rows for the same paths;
nothing is hidden or dropped, and the worktree's scope is left as it is.
Only rows that cannot coexist refuse the adoption, writing nothing: one
session id with two scripts, one `(session, path, role)` with two hashes,
one cite key with two DOIs. A claim id the main scope already has is kept,
not overwritten, and reported in `claims_kept`; `--rebind-by-disk` binds
claims on touched paths to the run that recorded the bytes on disk, takes the
value the worktree registered for those bytes, and lists every change.

## Not covered here

* **Another machine / another store.** The marker moves paths within one
  store. To move records to a different store, use `clew records export` /
  `clew records import --rebase SRC=DST` ([09](09_moving-records-between-stores.md));
  for a store-free review, the evidence bundle ([08](08_evidence-bundle.md)).
* **Two checkouts used alternately at two paths on one store** (e.g. a host
  path and a container mount of the same directory). Each switch re-keys the
  records; it is correct but rewrites the project each time. Use one path.
