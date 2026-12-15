---
description: |
  [TOPIC] clew as an evidence provider for scitex-live-paper
  [DETAILS] Implements contract scitex-live-paper.evidence-report 1.6.0 (schema vendored; no host paths, project_name; shared graphs map + per-claim ref; graph data only, SVG opt-in); entry points scitex.livepaper.renderers -> clew (port "evidence") and clew-graph (port "graph-render"); clew supplies claim-graph data, figrecipe draws it (figrecipe.diagram.render_graph); `clew export-evidence --out report.json`; outcome -> state/reason table; level-1 pruned graph -> graph nodes/edges.
tags: [scitex-clew-evidence-provider]
---

# Evidence provider (scitex-live-paper contract 1.6.0)

clew supplies the per-claim evidence that scitex-live-paper renders. The two
are coupled **only** through live-paper's published, provider-neutral
contract `scitex-live-paper.evidence-report` **1.6.0**. clew does not import
live-paper, and live-paper does not import clew. The schema is vendored
version-pinned at
`src/scitex_clew/_evidence_provider/evidence-report.schema.1.6.0.json`, and
clew's own tests validate every report against it.

## Connecting

In process, live-paper discovers the entry point (no configuration needed
once both are installed):

```toml
[project.entry-points."scitex.livepaper.renderers"]
clew = "scitex_clew._evidence_provider:EvidenceEntry"   # port = "evidence", name = "clew"
```

```bash
scitex-live-paper render bundle/ --out site/ --evidence-provider clew --evidence-root /path/to/project
```

Out of process, write the report file and hand it over:

```bash
clew export-evidence --out report.json                  # all registered claims of ./
clew export-evidence --project-root ../paper --claim auc --out -   # stdout
scitex-live-paper render bundle/ --out site/ --evidence-report report.json --evidence-root ../paper
```

The report names no host path, so `--evidence-root` tells live-paper where
the manuscript text lives.

`export-evidence` exits 0 when the report was written, whatever the claims'
states. It is an export, not a gate (`clew verify --strict` is the gate).

Python: `scitex_clew._evidence_provider.build_evidence_report(root, claim_ids, options)`
and `build_evidence_graph(root, claim_id, options)`. Option
`with_graphs=False` omits each `graph` key, so the consumer fetches graphs on
demand.

## What the report holds

It holds one entry per **registered** claim. Unregistered text never appears.
Verification is always `verify_all_claims(strict=True)`, scoped to
`project_root`. A value counts as supported only when its source also has a
recorded computation behind it.

| clew outcome (code) | state | reason |
|---|---|---|
| OK (0) | supported | value and sources check out against the recorded run |
| VALUE_MISMATCH (21) | not_supported | value in source differs: `<src>` in source vs `<stated>` stated |
| HASH_MISMATCH (12) | not_supported | source changed after the claim was registered |
| STALE_LINEAGE (18) | not_supported | source changed after the run (an input, script or run changed) |
| EXTERNAL_MISSING (22) | not_supported | an input from outside the project is absent here, … |
| ENV_NOT_REPRODUCIBLE (23) | not_supported | the recorded software environment cannot be reproduced … |
| SOURCE_MISSING (11) / VERIFY_ERROR (19) / UNSOURCED (17) | not_supported | plain reason |
| VALUE_UNCHECKED (24) | not_checkable | no locator, value not checked |
| NO_LINEAGE (13) | no_evidence_graph | no evidence graph: the source has no recorded computation behind it |
| UNVERIFIED (10) | no_evidence_graph | no evidence graph: no source is linked to the claim |
| anything else | not_supported | clew reported `<NAME>` (never supported) |

`provider_status` is `{name, code}` and `details` is clew's per-claim
details list.

**The software environment is not part of the verdict.** The report verifies
strictly but with `env_not_reproducible` at WARNING
(`ENVIRONMENT_AS_NOTE`): an editable/local build or a distribution edited
after install is a replay caveat ("nothing recorded is false"), not evidence
against the claim. A claim whose value, hashes and lineage check out stays
`supported`; its reason gains "its software environment cannot be
re-installed from a package index as recorded", `details` lists one
`environment: <dist>==<ver> (<kind>): …` line per finding, and the entry
carries `environment: {reproducible_from_index: false, findings: [...]}`.
`clew verify --strict` (the DONE gate) still fails with 23 unless the
project config sets `env_not_reproducible` explicitly. The
ENV_NOT_REPRODUCIBLE row above applies only to a caller that verifies with
that pattern at ERROR.

**Paths (contract 1.3.0).** Live Paper readers see the report, so it never
names where the project lives on the build host. `project_root` is omitted;
`project_name` is the root's basename. `location.file`, `source.file` and
graph labels are relative to the project root. Every absolute path inside a
`details` line, `reason`, `graph_error` or `failure.detail` that lies in the
root is rewritten the same way (`source changed: data/a.json`). A path
outside the root stays absolute. `location` and `source` then carry
`external: true`, like a graph node. `source.locator` is the claim's
`source_keys`. `source.value` (contract 1.2.0) is what the source holds NOW at
that locator: a scalar for a `"."` locator, else `{field: value}`. It is
omitted when the claim has no locator or nothing could be read there (clew's
details say why), so a VALUE_MISMATCH shows the differing source value.

**Graph:** the claim's level-1 pruned graph is converted as follows.

- Each run becomes a `process` node, labelled with its session id.
- Each file becomes an `output` node if a kept run wrote it, otherwise an
  `input` node. Its label is the path relative to the project root, it
  carries its `hash`, and an input from outside the project has
  `external: true`.
- The claim gets a `claim` node with `supports` edges from the pruned graph targets.
- The summary reads `level-1 pruned graph: N run(s), M file(s)`.

A claim with no source file has `graph: null` and a `graph_error`.

**Where the evidence broke (contract 1.1.0 `node.failure`).** The graph
marks the nodes clew's own verification failed on, as
`failure: {kind, detail}`, so a reviewer sees the break on the graph page:

| clew outcome | marked node | `failure.kind` |
|---|---|---|
| SOURCE_MISSING | source file | `missing` |
| HASH_MISMATCH | source file | `changed` (differs from the hash recorded at registration) |
| VALUE_MISMATCH | source file (located value differs; detail `<src> in source vs <stated> stated`), else the claim node | `mismatched` |
| STALE_LINEAGE / EXTERNAL_MISSING | every file the re-verified minimal chain reports MISMATCH (`changed`) or MISSING (`missing`); a run whose execution failed (`failed`). A recorded file pruned from the drawn pruned graph is reported on its run's node, naming the file. | as listed |
| any other | nothing (no node broke: no locator, no lineage, environment) | — |

When Clew has an in-project script path and hash for a producing run, the
process node includes `script.file` and `script.hash`. The label remains the
recorded run ID. A reader can use the metadata to locate and verify the
script through its own authorized project file access.


## Drawing the graph (contract 1.4.0): who does what

One owner per job (operator decisions 2026-12-02 and 2026-12-03):

| Job | Owner | Where |
|---|---|---|
| Graph data and wording (nodes, edges, failures, kind lines, states) | clew | `graph` in the report; `scitex_clew._viz._graph_render.build_scene` |
| Graph-rendering engine (layout, Graphviz `dot` when installed, SVG, SciTeX styling, fast path) | **figrecipe** | `figrecipe.diagram.render_graph(nodes, edges)` |
| Display slot | **live-paper** | `graph.rendering`, else its `graph-render` port, else a node list |
| Hub | nothing | serves live-paper's pages; no graph engine |

clew has no layout or drawing code and no Graphviz dependency.
`scitex_clew.render_graph(graph, state=..., claim_type=...)` turns the graph
into figrecipe's node/edge form and returns a contract `rendering`
(`media_type` `image/svg+xml`, `data` = SVG text, `width`, `height`, `nodes` =
node id -> `[x, y, w, h]`, `engine`). Install the drawing with
`pip install 'scitex-clew[graph]'` (figrecipe>=0.47.2). Without figrecipe it raises
`GraphRendererMissing` ("install figrecipe"): the report then carries no
`rendering`, and live-paper lists the nodes. `renderer=` (or the report option
`graph_renderer`) injects another callable in figrecipe's `render_graph` form.

Graphs are data only by default (the reader draws). `render_graphs=True`
(`--with-drawings`) adds `rendering` to each claim's own graph; a failed
drawing is omitted, never failing the report. Shared graphs (1.5.0): `graphs`
maps an id (`"g"` + 16 hex of sha256(canonical JSON)) to the graph minus its
claim node and that node's edges; a claim's `graph` is `{"ref": id, "nodes":
[claim node], "edges": [...], "summary"}`. `resolve_graph(graph, graphs)`
gives the inline graph back; `shared_graphs=False` keeps them inline.

Supports (1.6.0): see 27_claim-supports.md.

## A whole bundle in one call

`scitex_clew.export_live_paper_bundle(out_dir, manuscript=pdf)` (CLI
`clew export-live-paper --manuscript PDF --out DIR`) writes everything
live-paper renders: the manuscript copy, `claims.json`, this evidence report
and `figz/` for figure claims, plus scitex-writer's sidecars of that PDF
(`pdf-anchors.json`: where each claim and figure is printed;
`citation-verification.json`: the per-citation verdicts), each copied only
when its `pdf_sha256` is the bundled PDF's. It swaps the directory in whole. With
`claims=False` (`--no-claims`) it writes the manuscript and an empty claim list
and touches no store: the Hub uses that for a project without a claim store.
A figure source in a format no reader shows (anything but `.svg`, `.png`,
`.jpg`, `.jpeg`; `FIGURE_SUFFIXES`) is not copied; its claim is listed in
`figures_missing` (as is a claim whose source is missing, a link or outside
the project). `--strict` exits 1 when that list is not empty. Use it in a
Makefile so a bundle whose figures read "Figure unavailable" never ships.

The supplement: when the manuscript is a scitex-writer project's
`01_manuscript/*.pdf` and `02_supplementary/supplementary.pdf` exists, the
bundle also carries it as `supplementary.pdf`, with its
`supplementary.pdf-anchors.json` (where claims are printed in it) and
`supplementary.pdf-citation-verification.json` (the references it cites; each
one with a citation claim takes that claim's verdict), each only when bound
to those exact bytes. live-paper (0.5.48+) then shows a Main / Supplementary
switch and checks coverage in both. `supplementary=PATH` (`--supplementary
PATH`) names another PDF; `supplementary=False` (`--no-supplementary`) leaves
it out. The claims are the same registered claims in `claims.json`; no
claim is added for the supplement.
