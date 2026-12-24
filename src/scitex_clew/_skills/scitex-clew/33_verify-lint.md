---
description: |
  [TOPIC] `clew verify --lint`: the SciTeX linter next to the claims
  [DETAILS] Runs the project's own linter configuration over all Python files and notebooks, splits the findings into files behind a claim and the rest, and names the claims each error touches. With `--strict` an error behind a claim, or a project that was not checked, exits 33 `LINT_ERROR`. Python: `clew.lint_project()`.
tags: [scitex-clew-verify-lint]
---

# `clew verify --lint`

Clew says that a number came from this script and this data. The linter says
whether the scripts follow the rules that make this record possible: a session
around the run, `stx.io` for files, no hand-typed numbers. `--lint` checks both.

```bash
clew verify --lint            # findings are reported, the exit code stays
clew verify --strict --lint   # an error in a file behind a claim exits 33
```

```
lint (scitex-dev 0.74.0)
  behind claims: 1 file(s) checked, 1 error(s), 0 warning(s)
  other files:   1 file(s) checked, 1 error(s), 0 warning(s)
  [!!] scripts/rows/count_rows.py:14 STX-PA002 `open()` detected — ... (claim count)
  all findings: scitex-dev linter validate-files /path/to/study
```

- **Behind claims**: the scripts of the runs in a claim's graph, and the
  project modules those runs loaded. Their errors are listed.
- **Other files** are counts; the last line is the command that lists them.
- Files, rules, severities and exclusions are the linter's own
  (`[tool.scitex-dev.linter]`, `project-type`). Clew adds none.
- Warnings never fail.

## Waived is allowed, and visible

```
  [ex] scripts/rows/count_rows.py:14 STX-PA002 waived: a lock file (claim count)
  [ex] scripts/rows/plot_rows.py:9 STX-S008 waived: NO REASON GIVEN (claim plot)
  [ex] waived in other files: 3
  [ex] by configuration: 1 rule(s) switched off (STX-S006); excluded: drafts
```

Every `# stx-allow` or `# stx-allow-file` that hides a finding behind a claim is
listed with its reason (the text after the rule ids); in other files they are
counted. One line names what the configuration takes out: rules switched off or
lowered in severity, excluded folders, and files or folders not held to the
rules for scripts. None of this is an error, also under `--strict`. A comment
that hides nothing is not listed.

## Not checked is not clean

With `--strict` these exit 33 as well, and the section says which it was:

- the linter cannot run: not importable, a rule package missing or broken, an
  unusable configuration (`NOT CHECKED`);
- there is no Python file or notebook in the project;
- a file does not parse, anywhere in the project (`INCOMPLETE`);
- a notebook behind a claim has a cell that mixes Python and IPython syntax
  (`%matplotlib inline`): the linter skips such a cell. Move the magic to a
  cell of its own;
- no file behind a claim was checked.

Listed, without failing: a file behind a claim that was left out while others
were checked (excluded, outside the project, a shell script), and rules that
did not run because a package they need is absent.

## Severity, JSON, Python

`verify.severity.lint_error` in `.scitex/clew/config.yaml` (`error` / `warning` /
`ignore`) works as for the other patterns; `error` also fails without
`--strict`. A finding on a claim itself keeps its own exit code.

`--json` adds one key, `lint`, which is what Python returns:

```python
report = clew.lint_project(project_root="/path/to/study")
report["ok"], report["status"]   # status: checked / incomplete / not_checked
report["errors"]                 # file, line, rule, message, source_line, claims
report["waived"]                 # behind_claims, other_files, configuration
```

In a notebook, `line` counts within its cell; `source_line` shows the code.
`--lint` cannot be combined with a session id or `--level`.
