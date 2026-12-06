---
description: |
  [TOPIC] Provenance marks in a LaTeX manuscript, and provisioning Clew's stores
  [DETAILS] `clew export-tex` (`scitex_clew.export_manuscript_tex`) re-verifies the claims and writes `00_shared/clew_rendered.tex`: palette, counts, per-claim value/status/colour/source and the reader's explanation `\clewExplainerBody`. scitex-writer runs it at every compile and renders the "Provenance marks" box, badge and wavy underlines. `clew store provision` creates all eight Clew stores in one database (needed on a managed database, where a missing `runs` store leaves claims without lineage).
tags: [scitex-clew-manuscript-provenance-marks]
---

# Provenance marks in a manuscript

Clew owns WHAT the marks say; scitex-writer owns HOW they look.

```bash
clew export-tex                                   # <project>/00_shared/clew_rendered.tex
clew export-tex --path paper/00_shared/clew_rendered.tex
clew export-tex --no-verify                       # last stored statuses
```

```python
import scitex_clew as clew
clew.export_manuscript_tex("paper/00_shared/clew_rendered.tex")   # verify=True
```

The file defines (claim ids reduced to `[a-zA-Z0-9]`, as `\clewval{id}` does):

| Macro | Content |
|---|---|
| `\definecolor{clewVerified/Suspect/Unverified/Exception}` | reader palette (`clewUnverified` = red, `failed`) |
| `\clew@total`, `\clew@verified`, `\clew@allverified` | counts after verification |
| `\clew@version` | the scitex-clew version that wrote it |
| `\clewExplainerBody` | the explanation shown in the box (provenance, not correctness) |
| `\clew@val@<id>`, `\clew@hex@<id>`, `\clew@status@<id>`, `\clew@link@<id>` | per claim |

Statuses are Clew's four reader buckets: verified / suspect / failed /
exception. scitex-writer calls `clew export-tex` in its compile pipeline when
`clew` is on PATH; with `clew_presentation: on` (the default for new writer
projects) the box, badge and underlines appear.

## Claims show "unverified" with no lineage

Claims verify only when their runs are in the SAME database:

* set `SCITEX_STORE_DSN` identically in every process (analysis scripts,
  claim registration, compile);
* on a database with scitex-dev's managed roles (`scitex_store_owner` /
  `scitex_rw`), provision every Clew store once as the migration identity:

```bash
clew store provision --dry-run
clew store provision --dsn "$ADMIN_DSN"
clew store provision --dsn "$ADMIN_DSN" --owner-role paper_owner --writer-role paper_rw
```

A store that is missing raises `ClewStoreNotProvisioned` (a
`scitex_dev.store.StoreProvisionError`) naming the store, the database and
this command.
