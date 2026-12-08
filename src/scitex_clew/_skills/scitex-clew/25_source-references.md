---
description: |
  [TOPIC] Located source references
  [DETAILS] Attach hash-pinned spatial rectangles and temporal intervals inside project artifacts to Clew claims.
tags: [scitex-clew-source-references]
---

# Located source references

Supply a list of source references to `clew.add_claim(source_references=...)`.
Each item pairs a project-relative artifact path with a tagged selector.

```python
import scitex_clew as clew

references = [
    {
        "artifact": {"path": "sources/form.pdf"},
        "selector": {
            "kind": "spatial",
            "page": 2,
            "bbox": [40, 180, 96, 208],
            "unit": "point",
            "origin": "bottom-left",
        },
    },
    {
        "artifact": {"path": "sources/interview.wav"},
        "selector": {
            "kind": "temporal",
            "start": 134.0,
            "end": 158.2,
            "unit": "second",
        },
    },
]

claim = clew.add_claim(
    "report.md",
    "text",
    source_references=references,
    project_root=".",
)
result = clew.verify_claim(claim.claim_id, project_root=".")
print(result["source_references"])
```

Spatial rectangles use `[x_min, y_min, x_max, y_max]` in an explicit
`pixel` or `point` coordinate system, with a `top-left` or `bottom-left`
origin. A paged source can specify a one-based `page`. Temporal ranges are
half-open, `[start, end)`, in seconds from the beginning of the artifact.

On capture, Clew stores a full SHA-256 of each file. A supplied
`artifact.sha256` must match the file. Each verification reports whether
the artifact still matches, changed, or is missing. The caller is responsible
for selecting the correct region, checking its media bounds, and evaluating
what the source says. These references can accompany `source_keys`, which
continues to compare structured claim values to JSON/YAML or CSV/TSV.

For a standalone workflow use `clew.capture_source_references(refs, root)`
and `clew.verify_source_references(captured, root)`.

For CLI registration, pass the same list as JSON using `clew claim add
--source-references`. The `clew_add_claim` MCP tool accepts the same field.
To share the references in a portable evidence bundle, use
`clew bundle export --include-source-references`. This records paths,
selectors, and hashes. Recipients use the referenced artifacts in their
project tree to check the hashes.
