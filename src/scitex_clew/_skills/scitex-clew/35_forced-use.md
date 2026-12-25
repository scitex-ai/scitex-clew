---
description: |
  [TOPIC] Forced use
  [DETAILS] Clew vouches only for what went through recorded sessions, so an AI agent must be forced to compute there, not asked. Three levels (asked / checked at the end / forced), what each one leaves open, how to set up the finish check and the CI check today, what a forced setup needs, and how to report which level a project used.
tags: [scitex-clew-forced-use]
---

# Forced use: asking an agent is not enough

**Clew can vouch only for what passed through a recorded session.** An agent
that is merely *asked* to use SciTeX still types commands in its shell, reads
files there and copies numbers by hand. None of that leaves a record, and the
finished project looks complete. So: **make the recorded way the only way.**

## Three levels

| Level | What the agent gets | What stays open |
|---|---|---|
| 1 Asked | a project rule, these skills, a linter | anything done outside a session is not recorded, and nobody is told |
| 2 Checked at the end | level 1, and it cannot finish or merge while `clew verify --strict` fails | registered claims are covered; work and numbers that were never registered are not |
| 3 Forced | the data can be reached only from recorded runs, and an answer is read from a recorded result file, never typed | see "What forcing does not do" |

Level 1 alone is not a basis for the statement "this result is traceable".
Use level 2 at least, and level 3 when an agent works without a person watching.

## Level 2 today

Clew brings the check, **not the hook that calls it**: installing the package
forces nothing. Put the check where the agent cannot leave it out.

* **When the agent wants to finish.** For Claude Code, a `Stop` hook in
  `.claude/settings.json`; exit code 2 sends the reason back to the agent:

  ```json
  {"hooks": {"Stop": [{"hooks": [{"type": "command",
    "command": "clew verify --strict >&2 || exit 2"}]}]}}
  ```

* **Before a merge.** Run `clew verify --strict` as a required check, on a
  machine that can reach the project's Clew store.
* **Name the original data.** `clew register-source` (run by a person) lets the
  check refuse a claim that reaches no original file
  ([registered-source gate](13_registered-source-gate.md)).

Keep the hook, the CI file and the source list where the agent cannot change
them. No claims at all also fails (exit `20`), so "nothing registered" does not
pass as "nothing wrong".

## Level 3: what a forced setup needs

Clew has no single command for this yet. Build it from what the agent can
*reach*; a list of forbidden commands always has gaps.

1. The agent's own shell sees names and sizes of the data files, not their content.
2. One command runs a script where the data are, as a session, with Clew
   recording. A script without a session is refused, with the reason.
3. Looking at a file is a run too.
4. An answer names a result file and the place in it. The value is read there.
5. The agent may leave a question open and say why. Otherwise forcing invites
   invented numbers.
6. The agent cannot write to the Clew store.

## What forcing does not do

* It does not make a result correct. It makes it traceable.
* A script can still save a constant that it did not compute. Change the input
  data and re-run the claim graph: a value that does not move needs a look.
* Data that ship inside an installed library (example data sets, for instance)
  are not in the record, so the graph shows the script but not these data. Save
  a copy as a project file first and read that.
* It has a price: more steps, and some questions stay open.

## Say which level was used

A reader cannot see it in a finished project. State it with the results:
*asked*, *checked at the end* or *forced*. Do not compare numbers from
different levels as if they were the same setup.
