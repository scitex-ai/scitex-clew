---
description: |
  [TOPIC] The supplementary PDF in a Live Paper bundle
  [DETAILS] export_live_paper_bundle / clew export-live-paper bundles a scitex-writer project's 02_supplementary/supplementary.pdf with its anchors and citation sidecars; --supplementary PATH, --no-supplementary; live-paper 0.5.48+ shows a Main / Supplementary switch.
tags: [scitex-clew-live-paper-supplement]
---

# The supplement in a Live Paper bundle

```python
import scitex_clew as clew

clew.export_live_paper_bundle(
    "bundle", manuscript="paper/01_manuscript/manuscript.pdf"
)  # also bundles paper/02_supplementary/supplementary.pdf when it exists
```

```bash
clew export-live-paper --manuscript paper/01_manuscript/manuscript.pdf --out bundle
clew export-live-paper --manuscript m.pdf --supplementary appendix.pdf --out bundle
clew export-live-paper --manuscript paper/01_manuscript/manuscript.pdf --no-supplementary --out bundle
```

When the manuscript is a scitex-writer project's `01_manuscript/*.pdf` and
`02_supplementary/supplementary.pdf` exists, the bundle also carries:

| Bundle file | What it is |
|---|---|
| `supplementary.pdf` | the compiled supplement |
| `supplementary.pdf-anchors.json` | where claims are printed in it |
| `supplementary.pdf-citation-verification.json` | the references it cites |

Each sidecar is carried only when its `pdf_sha256` is the bundled
supplement's. With citation claims, each reference the supplement cites takes
its claim's verdict (the keys stay the supplement's), so the Citations tab and
the supplement's marks agree.

`supplementary=PATH` (`--supplementary PATH`) names another PDF;
`supplementary=False` (`--no-supplementary`) leaves it out. A `.tex`
manuscript gets none. The claims are the registered claims already in
`claims.json`; no claim is added for the supplement.

scitex-live-paper 0.5.48+ then shows a Main / Supplementary switch, marks
claims in both PDFs and checks coverage in both. The result dict reports
`supplementary`, `supplementary_anchors` and
`supplementary_citation_verification`.
