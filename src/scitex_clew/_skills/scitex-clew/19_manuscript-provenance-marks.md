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
| `\clew@total`, `\clew@verified`, `\clew@allverified` | claim counts after verification (claims only, never citations) |
| `\clew@citations` | number of citations, counted on their own |
| `\clew@citationschecked` | of those, how many were looked up and compared with their source |
| `\clewCitationSummary` | the citation line under the statuses ("K citations, M checked against their source"; empty when nothing is cited), see [24_citation-claims.md](24_citation-claims.md) |
| `\clew@version` | the scitex-clew version that wrote it |
| `\clewExplainerBody` | the explanation shown in the box (provenance, not correctness) |
| `\clew@meaning@<status>` | one line per status: what it means to a reader |
| `\clewAttributionText`, `\clewAttributionURL` | the small credit line at the foot of the box ("Provenance marks provided by SciTeX Clew vX.Y.Z") and its project page |
| `\clewAttributionAddress` | the project page's short address (`github.com/scitex-ai/scitex-clew`), printed beside the credit so it reads on paper |
| `\clewAttributionIcon` | file name of Clew's mark (`clew.pdf`, vector) that export-tex places beside the file; the line starts with it |
| `\clew@val@<id>`, `\clew@hex@<id>`, `\clew@status@<id>`, `\clew@link@<id>` | per claim |

`\clew@val@<id>` is the claim's value as a display-ready LaTeX string,
written verbatim (`$p < 0.05$` stays math). A claim registered with
`metadata={"claim_value_format": "plain"}` holds reader text instead (a
sentence as the PDF shows it); its `% # & _ { } \ ~ ^ $` are escaped. The
unified feed (`claims.json`, `--unified`) carries that flag per entry as
`claim_value_format` (`"plain"` or `null`).

Statuses are Clew's four reader buckets. Their wording is defined once
(`scitex_clew._claim._legend.STATUS_MEANINGS`) and used both here and in the
`legend.statuses` of `claims.json` (each entry has `meaning` and `label` =
"status — meaning"), which a Live Paper bundle carries to the reader's Key:

| Status | Meaning |
|---|---|
| verified | matches its source; the runs that produced it are unchanged. |
| suspect | not confirmed: never checked, or its analysis trail is broken. |
| failed | differs from its source, or the source changed or is gone. |
| exception | matches its source, but a hand-declared step is not checked. |

The same credit line is in `claims.json` as `legend.attribution` (`text`,
`url`, `icon` (inline SVG data URI), `tool`, `version`; `scitex_clew._claim._legend.legend_attribution`), so
a Live Paper Key can show it in small text. It is generic: the tool, its
version and its project page, nothing about the manuscript.

scitex-writer calls `clew export-tex` in its compile pipeline when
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
