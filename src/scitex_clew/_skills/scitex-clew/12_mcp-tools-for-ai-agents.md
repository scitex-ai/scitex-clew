---
description: |
  [TOPIC] MCP tools for AI agents
  [DETAILS] How an agent reaches clew over MCP: start the server, list the clew_* tools with their arguments from the live server (never from a copied table), the intermediate-value tool, and the status vocabulary every tool returns.
tags: [scitex-clew-mcp-tools-for-ai-agents]
---

# MCP Tools for AI Agents

Requires `uv pip install 'scitex-clew[all]'` (adds `fastmcp`).

```bash
clew mcp start              # MCP over stdio
clew mcp list-tools -vv     # every clew_* tool with its arguments and docstring
```

The tool list and argument schemas come from the server itself; read them
there rather than from a copy. Every tool returns a JSON string, and each
mirrors the Python function of the same name (`clew_dag` = `clew.dag`).

## clew_register_intermediate

Record a computed intermediate value as a claim in the provenance DAG, with
explicit upstream dependencies — so a future inspector can trace and re-verify
how that number was derived.

```
clew_register_intermediate(name, value, supports=None, session_id=None, claim_type="value")
```

Parameters:
- `name` (str): descriptive identifier (e.g. `"n_sig_pathways"`); avoid generic
  names like `"result_3"` — this id is the only handle on the value later
- `value` (str): the computed value (stored as its repr for the hash chain)
- `supports` (str, optional): what this value rests on, comma-separated: claim
  ids (another intermediate's `name`), `cite:<key>` or `file:<path>`, e.g.
  `"n_genes,file:config/run.yaml"`. A session id does not work here
  (`clew verify` reports `SUPPORT_MISSING`, exit 27); give it as `session_id`
- `session_id` (str, optional): session this value belongs to; defaults to
  `$SCITEX_SESSION_ID`
- `claim_type` (str, optional): `statistic` / `figure` / `table` / `text` /
  `value` (default `value`)

Returns: JSON for the registered claim (`claim_id`, `claim_type`, …), or
`{error, claim: null}` if no session id can be determined.

## Status values

Files, runs, chains and DAGs use these `status` values:
- `"verified"` — all file hashes match
- `"mismatch"` — at least one hash differs
- `"missing"` — at least one file is absent
- `"suspect"` — its own files match, but an upstream run failed the check
- `"failed"` — the run itself ended with an error
- `"unknown"` — no tracking data available

Claims have their own list (`registered`, `verified`, ...):
[05](05_verify-claim-contract.md).
