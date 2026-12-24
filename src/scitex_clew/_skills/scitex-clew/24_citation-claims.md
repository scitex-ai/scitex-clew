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
| verified | `matched` | the DOI resolves and title, first author and year match (years may differ by one). An entry with no `doi` field but an arXiv identifier (`eprint` + `archivePrefix = {arXiv}`, an arxiv.org link, or `arXiv:<id>` in `journal`/`note`) is looked up by its arXiv DOI `10.48550/arXiv.<id>` |
| exception | `manual` | no DOI or arXiv identifier; an author vouched for it by hand (`manually_verified = {reason}`, the reason shown). The author's word, never "verified" |
| suspect | `no_doi`, `unchecked`, `incomplete` | no DOI and no arXiv identifier; no resolver could answer; the title could not be compared |
| failed | `unresolved`, `mismatch`, `missing`, `changed` | the DOI does not resolve; a field differs; the key has no entry, or the entry was removed or edited after the check |

The reader wording lives in `scitex_clew._claim._legend` (`CITATION_MEANINGS`,
`CITATION_OUTCOME_REASONS`, `citation_summary_text`), like the claim statuses.

## Resolvers

`SCITEX_CLEW_CITATION_RESOLVER` picks the resolver: `auto` (default: the
installed offline corpora `crossref-local`, then `openalex-local`, then the
online sources `crossref`, `pubmed`, `datacite`), `offline` (the corpora
only), `off`, a comma list of resolver names, or the path of a JSON snapshot
(`{"<doi>": {"title", "authors", "year"}}`, a frozen record of what each DOI
resolved to; also what tests use). A resolver that cannot answer leaves the
citation `suspect` (`unchecked`), never `failed`.

**Offline first, online for what the corpora lack.** The offline corpora are
snapshots, so a DOI minted after the snapshot is missing there. `auto` then
asks, in order:

| name | source | authoritative miss |
|---|---|---|
| `crossref` | Crossref REST API (`$SCITEX_CLEW_CROSSREF_API`, default `https://api.crossref.org`, no key) | yes (registration agency) |
| `pubmed` | NCBI E-utilities (`$SCITEX_CLEW_PUBMED_API`), second source for biomedical DOIs | no (an index) |
| `datacite` | DataCite (`$SCITEX_CLEW_DATACITE_API`): arXiv, Zenodo, Figshare, Dryad | yes (registration agency) |

A DOI verified this way is `matched` with `resolver` naming the source and
`resolver_kind: online`; its reason says it is not in the offline corpus.
A miss is "does not resolve" (`unresolved`) only when a registry answered it
and no registry failed: an offline-corpus or PubMed miss alone, or the
network down, is `unchecked`, never `unresolved`. So `offline` mode can no
longer fail a real, recent DOI.

Polite use: a generic client name (`scitex-clew/<version>` and the project
URL) in `User-Agent`, never an e-mail; at most ~4 requests/s per host (3/s for
NCBI); one retry after `Retry-After` on 429/503; answers (records and 404s)
cached for 7 days under `$SCITEX_CLEW_DOI_CACHE` (default
`~/.scitex/clew/cache/doi`; `off` disables), failures never cached.

## Title comparison: one normaliser

`scitex_clew.title_similarity(a, b)` / `normalize_title(text)` are the single
title normaliser of the ecosystem: clew's check uses it (match at >= 0.9) and
scitex-writer's citation-trust check passes it to scitex-scholar (>= 0.8). It
reads LaTeX braces, text commands, accents, math mode (Greek letters kept),
`--`/`---`, HTML entities and tags (Crossref's `<i>`, MathML), NFKC, case,
diacritics and an omitted subtitle as the same title.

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
  Citations tab with its own verified/total. The bundle's
  `citation-verification.json` (the PDF bibliography marks) is written from
  the same citation claims (checker `scitex-clew`), so the tab and the PDF
  marks show one verdict per citation; only a bundle without citation claims
  carries the compile's own sidecar.
* `clew verify-citations` (the compile gate) reads the check when one exists.
