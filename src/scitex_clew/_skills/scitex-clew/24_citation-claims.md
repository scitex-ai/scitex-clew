---
description: |
  [TOPIC] Citation claims
  [DETAILS] A citation is its own kind of claim: its source is the cited work. `register_citations` records the bib entry (file + SHA-256) and a DOI resolution record (offline resolver, field-by-field match); readers count citations apart from data claims.
tags: [scitex-clew-citation-claims]
---

# Citation claims

A citation is its own kind of claim (`claim_type: "citation"`). Its source is
the cited work, so its evidence is not an analysis run but:

1. **the bib entry**: which file holds it and a SHA-256 over its fields
   (whitespace and field order do not change the hash);
2. **a resolution record**: the entry's DOI looked up in an offline resolver,
   and the record's title, first author and year compared with the entry,
   field by field.

Identity is the bib key (plus the DOI when the entry has one).

```python
import scitex_clew as clew

checks = clew.register_citations(
    [{"key": "kucsko2013", "file": "intro.tex", "line_number": 12}, "doe2020"],
    ["00_shared/bib_files/refs.bib"],
    manuscript_file="01_manuscript/manuscript.tex",
)
for c in checks:
    print(c.cite_key, c.group, c.reason)      # verified / suspect / failed
clew.check_citations(keys, bibs, resolver)    # the same check, nothing stored
```

```bash
clew citation register --bib refs.bib --keys kucsko2013,doe2020 --manuscript paper.tex
clew citation register --bib refs.bib --keys kucsko2013 --resolver off --dry-run
```

scitex-writer calls `register_citations` at every compile for the keys the
document cites; a key no longer cited is withdrawn (hidden, never deleted).

## States

| State | Outcomes | Meaning |
|---|---|---|
| verified | `matched`, `manual` | the DOI resolves and title, first author and year match (years may differ by one); or, with no DOI, an author verified it by hand (shown as "manually verified", with the reason) |
| suspect | `no_doi`, `unchecked`, `incomplete` | no DOI; no offline resolver could answer; the title could not be compared |
| failed | `unresolved`, `mismatch`, `missing`, `changed` | the DOI does not resolve; a field differs; the key has no entry, or the entry was removed or edited after the check |

The reader wording lives in `scitex_clew._claim._legend` (`CITATION_MEANINGS`,
`CITATION_OUTCOME_REASONS`, `citation_summary_text`), like the claim statuses.

## Resolvers

`SCITEX_CLEW_CITATION_RESOLVER` picks the resolver: `auto` (default: the
installed offline corpora `crossref-local`, then `openalex-local`, then
`datacite`), `offline` (the corpora only), `off`, a comma list of resolver
names, or the path of a JSON snapshot (`{"<doi>": {"title", "authors",
"year"}}`, a frozen record of what each DOI resolved to; also what tests use).
A resolver that cannot answer leaves the citation `suspect` (`unchecked`),
never `failed`.

`datacite` asks the DataCite registry (`$SCITEX_CLEW_DATACITE_API`, default
`https://api.datacite.org`) for DOIs registered with DataCite rather than
Crossref: arXiv preprints (`10.48550/arXiv.<id>`), Zenodo, Figshare, Dryad.
The Crossref-derived corpora do not hold them. It is the only resolver that
uses the network, and `auto` asks it only for DOIs no corpus holds.

## A real reference with no DOI

A conference paper missing from Crossref, a book or a report has no DOI to
look up. Vouch for it in its bib entry, with the reason:

```bibtex
@inproceedings{Doe2019,
  author = {Doe, Jane}, title = {...}, booktitle = {...}, year = {2019},
  manually_verified = {Checked against the proceedings table of contents},
}
```

The check reports outcome `manual` ("manually verified", group `verified`,
the reason shown), never `matched`: nothing was resolved and no metadata is
invented. The reason is required (an empty one stays `no_doi`); the field is
part of the entry hash, so any edit re-opens the check. A DOI, when present,
is always looked up instead.

## Where citations appear

* `claims.json` (schema 1.7): a `citations` list apart from `claims`, with
  `citations_count`, `attestation.citation_counts` (`total`, `verified`,
  `suspect`, `failed`, `checked`, `unverified`, `text`) and
  `legend.citations`. Each entry: `cite_key`, `doi`, `link`, `status`,
  `outcome`, `reason`, `reference` (formatted), `file_path`/`line_number`,
  `bib_file`/`bib_entry_sha256` and `check` (`resolver`, `checked_at`,
  `fields`, `source`). `claims_count` and every claim count stay data claims.
* `clew_rendered.tex`: `\clew@citations{K}`, `\clew@citationschecked{M}` and
  `\clewCitationSummary` ("K citations, M checked against their source").
* The Live Paper bundle carries `claims.json` as is; the reader shows a
  Citations tab with its own verified/total.
* `clew verify-citations` (the compile gate) reads the check when one exists.
