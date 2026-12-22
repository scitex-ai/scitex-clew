---
description: |
  [TOPIC] Programs a run starts, and `CHILD_PROCESS_UNRECORDED`
  [DETAILS] What a child process reads (`subprocess`, `os.system`, multiprocessing / joblib workers) is not recorded; `clew verify` reports it (exit 31; warning, error under `--strict`). Settle it with `stx.io.load`, `clew.record_input(path, read_by=PROGRAM)`, `capture.child_processes.ignore`, or `clew declare-exception`.
tags: [scitex-clew-child-processes]
---

# Child processes

clew records the files the run's OWN process opens. What a child process reads
is not recorded: a program started with `subprocess` / `os.system`, and also
every `multiprocessing` / `joblib` worker, forked or spawned. That it was
started is recorded (`metadata["capture"]["child_processes"]`: program, short
argv with credentials masked, count; never its environment), and `clew verify`
reports `CHILD_PROCESS_UNRECORDED` (31) for claims resting on the run: a
warning, an error under `--strict`. The claim's status is `suspect`, never
`verified`, so the manuscript does not mark it green. To settle it, in order
of preference:

1. Read the file in the run itself: `stx.io.load("b.csv")`.
2. Declare each file the program reads, naming the program as the report does:

   ```python
   clew.record_input("data/b.csv", read_by="tail")
   subprocess.run(["tail", "-n", "+2", "data/b.csv"])
   ```

   The file becomes an input (a change to it is `STALE_LINEAGE`) and the
   declaration stays in the run's metadata. It covers every start of that
   program in the run; clew takes the author's word that the list is complete.
3. A program that reads no project data: name it in `.scitex/clew/config.yaml`
   (`capture: {child_processes: {ignore: [hostname]}}`). It stays listed in
   the run's metadata, marked `ignored`. Built in: `uname`, `ldconfig`,
   `fc-list`, `lscpu`, `nproc`, `nvidia-smi`.
4. A run already recorded that cannot be repeated: `clew declare-exception
   SESSION --reason "..."`; the claim then reads `exception` with the reason
   ([23_offline-runs.md](23_offline-runs.md)).

Runs recorded before this field existed, or without the audit hook, are not
reported: nothing is known about their child processes.

Not seen at all: a C extension that starts a process without Python's audit
events. A program that could not be started (not installed) is still listed.
