---
description: |
  [TOPIC] Git version facts in clew's records
  [DETAILS] Inside a git work tree, runs, claims and stamps record the repository (root, HEAD, branch, dirty, remote) and each file's last commit; `clew git verify` tells `recommitted` (same bytes, new commit) from `content_changed`; Live Paper bundles carry `source-version.json`.
tags: [scitex-clew-git-provenance]
---

# Git provenance

A SciTeX Hub project is a git repository, so "which version of the sources"
has a precise answer: a commit. Clew records it next to the content hashes.
Plain `git` subprocesses with a 5 s timeout, no new dependency; outside git
(or with `SCITEX_CLEW_GIT=0`) nothing is added and nothing fails.

## What is recorded

| Record | Where | Fields |
|---|---|---|
| run | `runs.metadata["clew_git"]` | `root`, `head`, `branch`, `committed_at`, `dirty`, `untracked`, `remote_url` (no credentials) at the run's start; at close `files: {repo-relative path: {"commit", "state"}}` for every input, output and the script |
| claim | `Claim.git` (stored under the reserved metadata key `clew:git`) | the same repository fields + `files` for the claim's document and source file |
| stamp | `Stamp.metadata["git"]` | the repository fields when stamped |

`commit` is `git log -1 --format=%H -- <file>`; `state` is `clean`,
`modified` (differs from HEAD, staged or not), `untracked`, `ignored` or
`missing`. Paths are repository-relative, so the record survives a project
move (`clew store rebase`).

## Verify

```python
r = clew.verify_git()            # latest 20 runs; or verify_git("SESSION_ID")
r["ok"], r["counts"]             # ok: no file content_changed / missing
```

| Per-file status | Meaning |
|---|---|
| `unchanged` | same bytes, same last commit |
| `recommitted` | same bytes, the last commit moved (rebased / amended / committed after the run); `recorded_commit_exists` says whether the old commit survived |
| `content_changed` | bytes differ from the recorded hash |
| `missing` | file gone |
| `not_recorded` | no git record (outside git, older clew, or disabled) |

CLI: `clew git state [PATH] [--json]`, `clew git verify [SESSION_ID...] [--limit N] [--json]`
(exit 1 on `content_changed` / `missing`). MCP: `clew_git_state`, `clew_git_verify`.

## Live Paper

`export_live_paper_bundle(..., repository_url=None)` (CLI `--repository-url`)
writes `source-version.json` (`scitex-clew.source-version` 1.0.0): `commit`,
`short`, `committed_at`, `branch`, `dirty`, `uncommitted_sources`,
`repository_url` / `commit_url` / `history_url` (Gitea, GitHub and GitLab
URL shapes; none for an ssh alias or a local path) and
`summary.ja` = 「この記事は 2026-12-17 版（コミット abc1234、2026-12-17 01:38）の資料から作成」.
`claims.json` entries carry `git` (without the host's absolute `root`).
