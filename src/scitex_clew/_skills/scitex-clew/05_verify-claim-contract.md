---
description: |
  [TOPIC] verify_claim consumer contract
  [DETAILS] Exact call/return contract of verify_claim for downstream consumers (scitex-live-paper, scitex-writer) — signature, return shape, the two status vocabularies, DB selection precedence, the 9-status palette + 4-bucket display collapse, and what clew does NOT do (git checkout).
tags: [scitex-clew-verify-claim-contract]
---

# `verify_claim` — the consumer contract

Checked against `src/scitex_clew/_claim/_verify.py` and `_model.py` of
0.71.0. This page is the binding contract.

## 1. Signature — one positional, no commit arg, NO checkout

```python
import scitex_clew as clew
result = clew.verify_claim(claim_id_or_location)   # -> Dict
```

- `claim_id_or_location: str` — a `claim_id`, a `"paper.tex:L42"`
  location, or a bare file path (first claim on that file).
- There is **no** `against=`, `bundle_root=`, or commit argument.
- `project_root="/abs/paper"` is the one other argument for consumers: it
  selects the project without `chdir`. The rest (`hash_cache`, `chain_cache`,
  `env_cache`, `records`) are internal caches.
- **`verify_claim` never checks out a commit.** It re-hashes `claim.source_file` **on disk,
  at its current state** (SHA-256 via `src/scitex_clew/_hash.py`). To
  verify "as of commit X", the HOST must check out X first, then call
  `verify_claim`.
- Side effect: the claim row's `status` and `verified_at` are **written
  back to the DB** on every resolved verification (`_update_claim_status`).

## 2. Return shape — field by field

Unresolved lookup (the ONLY case with a top-level `"status"`):

```python
{"status": "not_found", "message": "No claim found for '...'"}
```

Resolved claim — these four keys are always present:

| Key | Type | Meaning |
|---|---|---|
| `claim` | dict | `Claim.to_dict()` — see below |
| `source_verified` | bool | stored `source_hash` matches the re-hash of `source_file` |
| `chain_verified` | bool | upstream `@stx.session` provenance chain verifies (`verify_chain`) |
| `details` | list[str] | human-readable notes (hash match/mismatch, chain run counts, errors) |

More keys appear when they apply: `value_checks`, `value_verified`,
`chain_status`, `environment_findings`, `supports`, `source_references`,
`source_change`, `exceptions`, `external_missing`, `child_processes`,
`unrecorded_reads`, `provenance_gap` and others. Ignore keys you do not know.

`result["claim"]` fields, and more when set (`_claim/_model.py::Claim.to_dict`): `claim_id`,
`file_path`, `line_number`, `claim_type`, `claim_value`, `source_session`,
`source_file`, `source_hash`, `registered_at`, `verified_at`, `status`.

Gotchas:

- `status` and `verified_at` live **inside `result["claim"]`**, never at
  the top level of a resolved result.
- `result["claim"]["status"]` IS refreshed to this pass's outcome;
  `result["claim"]["verified_at"]` is the value as read at resolution
  time (the DB row gets a new timestamp, the returned dict does not).
- A claim with no `source_file` and no `supports` returns `source_verified=False`,
  `chain_verified=False`, empty `details`, stored status untouched.
- `resolved_status` / `color` / `display_group` / `display_color` are
  **NOT in this return** — they are claims.json enrichment fields (§5).

## 3. Two status vocabularies — do not conflate

**(a) `VerificationStatus` enum** (`src/scitex_clew/_chain/_types.py`) —
for runs / files / chains / DAGs: `VERIFIED`, `MISMATCH`, `SUSPECT`,
`FAILED`, `MISSING`, `UNKNOWN`. `SUSPECT` = locally valid but an upstream
session failed (including: it consumed bytes produced by a FAILED run).
`FAILED` = the run's recorded execution status is `failed`/`error`; its
files are not evidence, so it is never `VERIFIED` whatever its hashes say
(`clew.status()` counts it under `failed_count`, Mermaid draws it `failed`).

**Hash comparison** is full-digest equality everywhere
(`scitex_clew._hash.hashes_match`); the only tolerated prefix is the legacy
32-hex-char truncated sha256 written by pre-0.10 releases. A shorter stored
prefix never verifies.

**Lineage** (every chain / DAG / rerun / renderer view) comes from ONE
resolver, `scitex_clew._chain._routes.resolve_lineage`: a session's input is
bound to the producer that recorded the SAME content hash for that path no
later than the input was loaded. A later run overwriting the path never
re-parents an earlier consumer; an input whose bytes match no recorded output
is left unbound and reported (`external` = never produced by a run,
`unmatched` = produced, but not these bytes).

**(b) Claim `status` strings** (stored on the claims row): `registered`,
`verified`, `suspect`, `mismatch`, `missing`, `unrecorded` — plus `not_found`
as a lookup outcome (never stored). Written by `verify_claim`:

| Outcome | Claim `status` |
|---|---|
| source file gone | `missing` |
| stored hash ≠ current hash | `mismatch` |
| source saved while the store was unavailable, so no record | `unrecorded` |
| stated value differs from the source | `mismatch` |
| value not checked, a read not recorded, or a support fails | `suspect` |
| hash matches, lineage exists but fails (exit `STALE_LINEAGE`) | `suspect` |
| hash matches, no lineage at all | `suspect` |
| hash matches, chain verifies | `verified` |
| never verified | `registered` (initial) |

`suspect` is used in BOTH lists on purpose: "locally valid, upstream not
confirmed". Old stored `"partial"` rows are read as `"suspect"`.

## 4. claims.json fields + precedence

`export_claims_json()` (`src/scitex_clew/_claim/_export.py`) enriches
each claim with:

- `resolved_status` — the single status after precedence:
  `mismatch`/`missing` > `unsourced` > `unrecorded` > [**verified claims only**: `exception` >
  `frozen`] > `suspect` > `verified` > `registered`. Chain overrides
  (exception/frozen) NEVER promote an unverified claim — no false-green.
- `color` — bare 6-hex (no `#`) for the resolved status (§5).
- `chain_has_exception` / `chain_has_frozen` — provenance-DAG flags.
- `display_group` — 4-bucket reader collapse: one of
  `verified` / `suspect` / `failed` / `exception`.
- `display_color` — bare hex for the display group.
- `exception_reasons` — reasons for exception nodes in the chain.
- (1.5) `file_path` / `source_file`: project-relative inside the root, else absolute with `<field>_external: true`.
- (1.6) figure claims with a `source_file` (the figure itself): `figure_path` (= exported `source_file`) and `figure_id` (its stem); bundles copy it to `figz/<figure_id>.<ext>`, which live-paper reads as `extras.figure_id`. Build bundles with `clew export-live-paper` (or `export_live_paper_bundle`): it names each blob from that same `figure_id` and copies the claim's source, never the manuscript's renamed media copy (e.g. writer's `01_concept.png`). A hand-built bundle that copies the media files instead leaves every figure claim without an image; `scitex-live-paper validate` flags it.

Top-level: `schema_version` (`"1.7"`), `palette` (9 statuses),
`display_palette`, `display_groups` (collapse map), `paths`, `attestation`, `legend`, `exceptions`,
`claims_count`, `claims`, `citations_count`, `citations`. `1.7-unified` applies the same rule (+ `link`, citation `manuscript_file`).

## 5. Canonical palette (9 statuses)

Source of truth: `_CLAIM_PALETTE` in `src/scitex_clew/_claim/_model.py`.
Bare 6-hex, no `#`, no light/dark variants:

| Status | Hex | Hue |
|---|---|---|
| `verified` | `2da44e` | green |
| `suspect` | `d29922` | amber |
| `mismatch` | `cf222e` | red |
| `missing` | `a40e26` | dark red |
| `registered` | `6e7781` | grey |
| `exception` | `8250df` | violet |
| `frozen` | `0072b2` | blue (Okabe-Ito) |
| `unsourced` | `b26a00` | burnt amber ([13](13_registered-source-gate.md)) |
| `unrecorded` | `fae17d` | pale yellow |

4-bucket display collapse (`_DISPLAY_GROUPS` / `_DISPLAY_PALETTE`):
`verified`+`frozen` → **verified** `2da44e`;
`suspect`+`registered`+`unsourced`+`unrecorded` → **suspect** `d29922`; `mismatch`+`missing` → **failed** `cf222e`;
`exception` → **exception** `8250df`.

Do not hardcode these tables: read `palette` / `display_palette` /
`display_groups` from the exported claims.json.

## 6. Store selection — two steps, one switch

`scitex_dev.store.host_store()` answers "which store does this host use":

1. **`SCITEX_STORE_DSN`** if set — an explicit override wins outright.
2. Otherwise the **per-user local PostgreSQL** (`~/.scitex/store/local`)
   over a private UNIX socket, created and started on first connect.

There is deliberately no third step, no remote-host default and no
local-file fallback: a set but unreachable `SCITEX_STORE_DSN` fails loudly. clew has no
database file, no `db_path` argument anywhere, and no `SCITEX_CLEW_DB_PATH`
(retired).

Host-side re-verify recipe (the pattern live-paper needed):

```python
# HOST owns git: check out the pinned commit, then re-verify.
subprocess.run(["git", "-C", bundle_root, "checkout", pinned_commit], check=True)
result = clew.verify_claim(claim_id)          # re-hashes files as now on disk
status = result.get("status")                  # only "not_found" appears here
claim_status = result.get("claim", {}).get("status")  # the real per-claim status
```

> **Note — a capability this recipe lost.** Before the Postgres migration a
> bundle carried its OWN `clew.db`, so a host could re-verify a bundle
> produced elsewhere by pointing clew at the bundle's file. Provenance now
> lives in the host store and a bundle carries none, so the claims being
> re-verified are the ones recorded on the host doing the verifying. The
> file re-hashing above is unaffected.

## 7. Keep these vocabularies apart

- **Client-side transient UI states** (`verifying`, `error`, spinners)
  are NOT clew statuses — never write them into the claims DB or
  claims.json; keep them in the consumer's own view layer.
- **Paper-level badge vocabularies** (e.g. the unified feed's
  `badge_state`: `all_verified` / `partial` / `failing`) are a separate,
  aggregate vocabulary — not per-claim statuses.
- `suspect` is the ONE term intentionally shared across the run/file
  enum and the claim vocabulary (same semantics at both levels).
