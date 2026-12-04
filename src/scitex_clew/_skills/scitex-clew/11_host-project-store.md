---
description: |
  [TOPIC] Host-provided per-project store (`project_store`, `store_target`)
  [DETAILS] For a server that serves many projects in one process (the SciTeX Hub editor): run clew calls against the store and scope the host gives each project, per block and per thread, without touching `os.environ`. Signature, what the block pins, thread rules, nesting, errors, and when NOT to use it.
tags: [scitex-clew-host-project-store]
---

# Host-provided per-project store

By default clew picks its store from the process environment
(`scitex_dev.store.host_store()`: `$SCITEX_STORE_DSN`, else the per-user local
PostgreSQL) and its project scope from the working tree. That is right for a
researcher's shell. A server that compiles many users' projects in one process
owns one private store per project instead, and its process environment
belongs to no project.

```python
import scitex_clew as clew

with clew.project_store(dsn, project_scope=scope):
    claims = clew.list_claims()          # read from `dsn`, scoped to `scope`
    clew.add_claim(...)                  # written there too
```

`project_store(dsn: str, *, project_scope: str)` is a context manager. Inside
the block:

- **every** clew store targets `dsn`: claims, runs, file hashes, verification
  results, citations, stamps and records;
- every record carries `project_scope`. It wins over `$SCITEX_CLEW_PROJECT` and
  the project's `.scitex/clew/project-id`;
- `get_db()` returns the block's own instance, which is closed when the block
  exits. The process-wide cached instance is not used.

Outside the block nothing changes.

`clew.store_target(name)` returns the `scitex_dev.store.StoreTarget` that
clew's `name` store uses at this point: the block's DSN inside a block,
otherwise `host_store()`. It opens nothing, so
`clew.store_target("claims").describe()` is safe to put in a log line, because
the credentials are not shown.

## Threads

The block is held in context variables, never in `os.environ`. Concurrent
blocks in different threads or asyncio tasks each see only their own store.
**A new thread starts with an empty context. It does not inherit the block of
the thread that started it.** Pass the plain values into the worker and enter
the block there:

```python
def compile_worker(dsn, scope):
    with clew.project_store(dsn, project_scope=scope):
        ...

threading.Thread(target=compile_worker, args=(access.dsn, access.project_scope)).start()
```

Nested blocks: the innermost one wins until it exits, and then the outer one is
restored.

## Errors

- A `dsn` that is not `postgres://` or `postgresql://` raises `ValueError`.
- An empty `project_scope` raises `ValueError`.
- An unreachable store fails at connect time, exactly like an unreachable
  `$SCITEX_STORE_DSN`. There is no fallback to the environment.

## Where the values come from

On the SciTeX Hub, use `scitex_sdk.host.store_access(request, project_id)`,
which returns `dsn` and `project_scope`. scitex-writer's editor compile takes
them as `scitex_writer.compile.manuscript(..., claims_store=ClaimsStore(dsn,
project_scope))` and enters this block inside its compile thread.

Do not use `project_store` for a researcher's own runs. The
environment-resolved default is the right store there.
