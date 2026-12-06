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
| OLD containing this root, or inside it | — | nothing; warns |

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

The rebase is idempotent and refuses the filesystem root and nested roots.

## Not covered here

* **Another machine / another store.** The marker moves paths within one
  store. To move records to a different store, use `clew records export` /
  `clew records import --rebase SRC=DST` ([09](09_moving-records-between-stores.md));
  for a store-free review, the evidence bundle ([08](08_evidence-bundle.md)).
* **Two checkouts used alternately at two paths on one store** (e.g. a host
  path and a container mount of the same directory). Each switch re-keys the
  records; it is correct but rewrites the project each time. Use one path.
