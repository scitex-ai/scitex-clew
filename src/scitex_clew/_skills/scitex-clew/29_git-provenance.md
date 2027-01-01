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
(exit 1 on `content_changed` / `missing`, 10 when no run has a git record). MCP: `clew_git_state`, `clew_git_verify`.

## Live Paper

`export_live_paper_bundle(..., repository_url=None)` (CLI `--repository-url`)
writes `source-version.json` (`scitex-clew.source-version` 1.0.0): `commit`,
`short`, `committed_at`, `branch`, `dirty`, `uncommitted_sources`,
`repository_url` / `commit_url` / `history_url`, and localized `summary` text.

For a public repository, opt in with the project's `.scitex/clew/config.yaml`:

```yaml
git:
  public: true
```

Git cannot tell whether a stranger can open a repository. The project setting
declares that readers can open it without signing in. Clew includes links only
when a local remote-tracking branch of `origin` contains the commit. It uses the
refs already on disk, so fetch before publishing if they are stale. An explicit
`repository_url` must match the web address derived from `origin`. For an
internal forge address such as `http://gitea:3000`, `git.public_url` can name
the forge's public address. Without a public declaration or a matching
remote branch, readers see the commit ID without links.

`claims.json` entries carry `git` (without the host's absolute `root`).

An app that assembles its own bundle writes the same file with
`clew.write_source_version(bundle_dir, project_root, entries,
repository_url=None)`: `entries` are claim dicts whose `source_file` is
relative to `project_root` (entries with `source_file_external` are
skipped; `[]` for none). Returns the record written, or `None` (outside
git, or the probe failed; never raises, writes nothing). Python only, on
purpose: it writes into a bundle directory an app is building in-process;
the CLI/MCP surface for a whole bundle is `clew export-live-paper` /
`clew_export_live_paper_bundle`.
