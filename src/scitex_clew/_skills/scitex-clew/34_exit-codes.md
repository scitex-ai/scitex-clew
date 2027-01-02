---
description: |
  [TOPIC] Exit codes of every check
  [DETAILS] The complete table of `clew` exit codes, and per command when it exits 0, 1, 10, 20 or 30. `0` only when a check passed; nothing checked or run is never `0`; queries (`grounding`, `list-sources`, `prune`) always exit `0`.
tags: [scitex-clew-exit-codes]
---

# Exit codes

A command that checks something exits `0` only when the check passed. When
nothing was checked or run it is never `0`: a sentence says so and what to do,
and `--json` has it in `message` (else `null`). The JSON is printed complete
before the exit. The Python API and the MCP tools return results; they have no
exit code.

## Which command exits with what

`1` also means that a command could not start (an unreadable file, no such
item), `2` a usage error (unknown option, ambiguous project).

| Command | `0` | `10` | other |
|---|---|---|---|
| `clew verify` | every claim passes | see the table below | one code per kind of failure; `20` no claims |
| `clew verify SESSION` | the run's files hold | nothing to compare, or not checked | `11` a file is missing, `12` one changed, `22` a file from outside the project is absent |
| `clew claim verify ID` | `clew verify` passes this claim (warnings included) | it fails the claim; `outcome` in `--json` names the kind | `1` no such claim |
| `clew chain FILE` | every run behind the file holds | one does not, or no recorded run wrote the file | `1` no such file |
| `clew dag` | every run holds | one does not, or nothing is recorded | `20` `--claims` without claims |
| `clew rerun-dag`, `clew rerun-claims` | every run was reproduced | one was not, or nothing was run | `20` `rerun-claims` without claims |
| `clew check-stamp` | the stamped runs are recorded as they were | they are not | `1` no such stamp |
| `clew git verify` | every file with a git record holds | no run, or none with a git record | `1` a file changed or is missing, or no such session |
| `clew bundle verify` | no findings | the bundle records no file | `1` findings |
| `clew bundle rerun` | everything reproduced | the bundle holds no run | `1` something did not; `30` `--strict` and a cited record is absent |
| `clew gate-completeness` | answers and grounded claims match one to one | no answer and no grounded claim | `1` they do not match |
| `clew verify-citations` | every key is verified | - | `14`, `15`, `16`; `20` no keys |
| `clew verify-signatures` | signed with a current key | - | `1` unsigned, signed with a key that ended, a signature that fits no known key, `keys.json` cannot be used, or no manifest or key |
| `clew offline-run validate` | valid manifest | - | `1` invalid |
| `clew mcp doctor` | the server can start | a dependency is missing or the server does not load | - |

**Queries** answer a question and exit `0` whatever they find: `clew status`,
`list-runs`, `show-stats`, `claim list`, `grounding`, `list-sources`, `prune`,
`print-mermaid`, `export-evidence`. To check, use `clew verify` (claims and
their grounding) or `clew chain FILE --minimal` (the pruned graph of a file).

## All codes

| Exit | Name | Meaning |
|---|---|---|
| `0` | `OK` | every claim is source-verified (`--strict`: and has `@stx.session` lineage) |
| `10` | `UNVERIFIED` | a claim was registered but never verified (the fabrication case); in the other commands: failed, or nothing was checked |
| `11` | `SOURCE_MISSING` | a claim's source file is gone |
| `12` | `HASH_MISMATCH` | a claim's source changed since registration |
| `13` | `NO_LINEAGE` | `--strict` only: the source is a hand-written leaf, no computation |
| `14` | `CITATION_STUB` | a cited key resolves to an auto-generated placeholder |
| `15` | `CITATION_UNRESOLVED` | a cited key has no confirmed source yet |
| `16` | `CITATION_UNLINKED` | a cited key was never registered |
| `17` | `UNSOURCED` | verified, but not grounded in a registered source (only with an active [source gate](13_registered-source-gate.md)) |
| `18` | `STALE_LINEAGE` | the source has recorded lineage that no longer holds: an upstream input, output or script changed, or a run in it failed |
| `19` | `VERIFY_ERROR` | the claim could not be checked: its lineage walk raised, or a `source_keys` locator could not be read |
| `20` | `NO_CLAIMS` | nothing is registered, nothing to verify |
| `21` | `VALUE_MISMATCH` | the value at a claim's `source_keys` differs from the claimed value beyond tolerance, or the claim text does not state its registered `value` |
| `22` | `EXTERNAL_MISSING` | the lineage reads a file from outside the project that is absent here, and nothing else failed: restore it at its recorded path ([16](16_unconscious-capture.md)) |
| `23` | `ENV_NOT_REPRODUCIBLE` | a package its runs imported cannot be reproduced from the record (installed from a local directory, archive, editable or VCS source; edited after installation; other content here). Warning; error under `--strict` |
| `24` | `VALUE_UNCHECKED` | the claim states a value without `source_keys`, and its source does not hold it at exactly one location; or the text says more than was compared (another number, a value in words). Warning; error under `--strict` |
| `25` | `EXCEPTION` | the lineage passes through a hand-declared step ([offline run](23_offline-runs.md)). Warning, also under `--strict`; error with `--fail-on-exception` |
| `26` | `SUPPORT_FAILED` | a claim it rests on fails ([27](27_claim-supports.md)) |
| `27` | `SUPPORT_MISSING` | a support names no registered claim, citation or file |
| `28` | `CLAIM_CYCLE` | the claim's supports lead back to itself |
| `29` | `UNSUPPORTED` | `--require-support TYPE` only: a claim of that type rests on nothing |
| `30` | `CITATION_ABSENT` | `clew bundle rerun --strict` only: a cited record is gone, moved or changed ([08](08_evidence-bundle.md)) |
| `31` | `CHILD_PROCESS_UNRECORDED` | a run started another program whose reads were not recorded ([31](31_child-processes.md)). Warning; error under `--strict` |
| `32` | `READ_UNRECORDED` | a run read a file that could not be recorded ([16](16_unconscious-capture.md)). Warning; error under `--strict` |
| `33` | `LINT_ERROR` | `--lint` only: a linter error in a file behind a claim, or the project was not checked ([33](33_verify-lint.md)). Warning; error under `--strict` |

The codes are stable; `--json` and `clew.verify_all_claims(...)` give them as
`exit_code` / `exit_name` / `counts`. Which one wins when several apply, and
how to change a severity: [04](04_cli-reference.md#clew-verify--fail-loud-exit-codes-the-done-gate).

## In a script

```bash
clew rerun-dag --json > dag.json || code=$?     # under `set -e`
```
