# Changelog

All notable changes to `scitex-clew` are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.77.4] - 2027-01-03

### Fixed

- `clew verify --strict`: a settings file (`verify.severity`) can no longer
  lower a finding that is an error by default, and neither can
  `severity_overrides`. `value_mismatch: ignore` let a wrong number end with exit 0.
- `clew verify`: what a claim says beyond its checked value is now reported as
  `VALUE_UNCHECKED` (a warning; an error under `--strict`). `"10.9 (99 upland)"`
  with the value 10.9 used to pass, and so did `"10.9 ± 99"`, a value in words, a
  stated field without `source_keys`, a number in a `text` / `figure` / `table` claim,
  a number that rests on `supports` although none of them registers it, and a value that agrees only because of
  a declared tolerance wider than 1 %. Such a claim is `suspect`, no longer
  `verified`. To mend it, register the number in `value` or take it out of the
  text.
  Numbers a reader does not take for a result are left out (`Figures 3 and 4`,
  `95% CI`, `COVID-19`, `type 2`, `m^2`, `per 1,000`, `In 2024,`), and can no longer
  stand for the result (`VALUE_UNCHECKED`). A value of `register_intermediate` names no
  source file, so `--strict` refuses it unless a claim it rests on registers the
  same number.
- A bound needs a registered number of its own: `"-0.52 (p < 0.001)"` with only
  -0.52 registered used to pass, because -0.52 is below 0.001.
- A number from ten up in words (`ninety-nine`, `九十九人`) is listed in every claim;
  one to nine in words are left alone. Not seen: a kanji number before a counter
  Clew does not know.
- Numbers after a kana or kanji (`上流は99`), in full-width digits, as `½`, and with
  a LaTeX thousands separator (`12{,}345`, `12\,345`) are read. Units and scales
  are not (`3.2万人`, `約3割`, `令和8年`): a text that holds only such numbers and
  differs from the registered one is `VALUE_UNCHECKED`, not `VALUE_MISMATCH`. That
  includes a wrong `約1,234人`. A dash after a counter, `%` or `℃` (`20歳-65歳`) is no sign.
- A number beyond the range of a float (`1e999`) no longer ends the whole
  verification with an `OverflowError`.

### Changed

- A dict `value` may hold the number after `±`:
  `value={"auc": 0.91, "sd": 0.02}` for `"0.91 ± 0.02"`.

## [0.77.3] - 2027-01-02

### Added

- Lint rule `STX-C001`: no number is typed in a file of the calculation graph;
  every one stands in `config/*.yaml`. The strict form of `STX-S008`, also for
  numbers in tables, in texts (`"mean\n10.9\n"`, `"p = 0.03"` in a figure) and in
  helpers. Only 0, 1, 2 and -1 pass, and only as an index, a bound, a step, an
  axis, a shape, a counter's start or the exit code of `main`. Off until a project
  asks for it: `"STX-C001" = "error"` under
  `[tool.scitex-dev.linter.per-rule-severity]`. With `waivers = false` in
  `[tool.scitex-dev.linter]` (scitex-dev 0.77.2) no comment excuses a line.
- `clew register-source --every-start`: EVERY data file a claim's chain starts
  from must be in the source list and unchanged. Before, one good source was
  enough: a file made by hand passed when the real data were read beside it, and
  a shortened source passed when another one was unchanged. The rule stands in
  the list itself, so a signature protects it. Lists without it keep their
  meaning. Settings
  (YAML, TOML below `config/`) are not asked for; `clew grounding` names them. A
  run that read no data counts as a start that is not listed. A clew older than
  this one does not know the rule and checks such a list the weaker way.

## [0.77.2] - 2027-01-02

### Changed
- Verification pages no longer load files from other hosts.

### Fixed
- Register scitex-io hooks only once when Clew starts during the first save.
- Save claim verification results in one transaction per pass to speed up TeX export for large manuscripts (#463).
- Prevent verification from marking a claim that was replaced while the check was running.
- Save verification results through the CLI and REST API with the tenant's existing database permissions.
- Check the requested project's registered sources when the REST API verifies a claim.
- Keep generated signing keys and session environment snapshots out of Git without changing project-wide ignore rules.
- Compare an explicitly cited subtitle with the registry subtitle when the main titles match (#462).
- Link a Live Paper commit only when the project declares its repository public and a locally known origin branch contains the commit.

## [0.77.1] - 2027-01-02

### Fixed
- Keep temporary symlink names out of new run records when an atomic save
  renames them. The bug affects Clew 0.24.3 through 0.77.0 when scitex-io
  0.16.8 or later creates the link this way. A run that already recorded a
  temporary name needs to be recorded again.
  The saved values stayed correct, and rerunning the script records a new
  result that can be verified while preserving the old records.

## [0.77.0] - 2027-01-01

### Added
- **A project can have several public keys.** `clew change-key --reason '...'` makes a new signing key, puts its public
  key into `signed/signing.pub` and writes the end of the old one into `signed/keys.json`. A list signed with a key that
  ended no longer counts: check it and sign it again with `clew sign`. `--use FILE` takes the same new key in another
  project. A project without `keys.json` works as before; an older Clew reads `signing.pub` only.
- `clew verify-signatures` says whose signature it is: of a current key, of a key that ended (with the date), or of no
  known key. In a git repository it also names the first commit that holds exactly this list, for information.
- `clew keygen --use FILE` writes the public key of an existing private key into a new project, so that one key can sign
  several projects.
- `clew keygen --passphrase` and `clew change-key --passphrase` protect the private key file with a passphrase, typed at
  the terminal; `clew sign` asks for it.

### Changed
- `clew sign` uses the private key that belongs to a current key of the project, refuses a key that ended, and writes
  the id of the key into the signature.
- `clew keygen` no longer replaces the public key a project already has, not even with `--force`; it names
  `clew change-key`. `--force` no longer destroys a private key: it keeps the one it replaces beside it, as
  `signing-<id>.key`.
- Python 3.10 is no longer supported. The web view could not start its worker there.

### Fixed
- Keep the original signing key private when saving a backup.
- Record ordinary `open()` reads of project files when the project is under `/dev/shm`.
- Report lint as not checked when its configuration cannot be used, so `clew verify --lint --strict` fails.

## [0.76.0] — 2026-12-25

### Fixed
- **Running a script again clears `STALE_LINEAGE` also after the time zone changed.** Records carry local time
  without its zone, and the newest run was found by comparing these texts. After a change of the zone, at
  the end of summer time, between machines or containers in different zones, or after the clock was set back, an older
  run could count as the newest: a claim stayed stale however often the script ran, or a run was linked to the
  wrong source run. The order now comes from moments: each run also records its start in UTC and the offset of its
  clock (`clew_clock` in the metadata of the run), and for records of older versions the store knows when each
  was written (#464).
- **A right reference "Title: Subtitle" is no longer reported as differing when the local copy of Crossref answers.**
  Crossref keeps the subtitle apart from the title, and the local copy does not have it. When the title before the subtitle
  is the whole title of the record, and first author and year match, the reference matches now. The check then says
  "subtitle not confirmed: the record has none", so that nobody reads the subtitle as checked. Titles such as
  "Introduction" or "Editorial" are not enough for that. Where a local copy has the subtitle, it is compared.
  Nobody has to do anything; the next citation check clears an old wrong result.
- The list of runs works with a run whose start is empty or unreadable (such a run stands last).
- The length of a run is right when the zone changed while it ran.
- A file's time is compared with a run's start as a moment, not as local time.
- The skill page on agentic reasoning said that a hook enforces `clew verify --strict` and that it cannot be
  skipped. Clew does not install such a hook. The page now says that the project has to set it, and how.

### Added
- Skill page "Forced use": Clew vouches only for what went through recorded sessions, so an AI agent has to be
  forced to compute there, not asked. It describes three levels (asked, checked at the end, forced), how to set up
  the check at the end today, what a forced setup needs, and what forcing does not do.
- Where the order of two old records cannot be known, Clew says so and names the runs, instead of choosing
  silently: a warning, and `order_not_certain` in the result of a claim check. This concerns runs of older versions
  that were copied from another store or declared by hand, and lie within about a day of each other. Running
  the script again settles it. The order of runs adopted from a worktree is known: their originals are in the same store.
- Reading an offline manifest warns when a time in it names no zone; it is taken as local time of the reading machine.

### Changed
- Times shown to people are local time with the zone named (`2026-12-25 18:03:11 JST`), where it is known.
- The start and end of a run in the evidence bundle and in the list for scitex-dataset are in UTC with the offset.

Nobody has to do anything. The time columns of the store keep their form, no table changes and no record is
rewritten, so older versions of Clew can go on using the same store. They still order runs by local time: where a store is
used from several zones, set `TZ` to one zone for the older versions, or update them.

## [0.75.1] — 2026-12-25

### Fixed
- **Where the list of original data is signed, an unsourced claim is no longer answered with "register it".**
  Registering removes the signature, and then every claim is unsourced. The message names the file the chain
  starts from and says to compute the value from a listed file; the list is changed by its author only.
- `clew register-source` says when the list has lost its signature by the change.
- `is_claim_grounded` gives the advice of the check itself, with the name of the file.

## [0.75.0] — 2026-12-25

### Changed
- When no store can be reached, a run says so once, in one line, with what to set. Before, every hook
  of the run repeated the whole reason. Each failure is still kept, and files saved meanwhile
  still count as unverified.
- A project with a `signing.pub` but without a list of its original data is told why every claim is unsourced
  and what the author does about it. Before, the warning only named a file that does not exist.

### Added
- Evidence report 1.7.0: a claim with a step declared by hand carries `declared_exception` with
  the author's reason and the steps, and so does every claim that rests on it. Its `reason` says that the step was not re-run. Before,
  it read "value and sources check out against the recorded run", which is more than was checked.

### Fixed
- The evidence report says when the script of a run is not known or lies outside the project
  (`"script": {"file": null, "hash": null}`), so that Live Paper shows the number as not checked.
  Before, the field was missing, and the run read as a step that never had a script.

## [0.74.0] — 2026-12-25

### Added
- `clew verify` names the files that changed: `changed since the record: data/heights.csv`.
  Before, a claim whose raw data or script had changed was refused with "a file or script
  changed", and the author had to search for it. `changed_files` in `--json` and in the Python
  result holds the same (`path`, `role`, `change`).
- The evidence report for Live Paper has `checked_at`, the UTC time at which the files were
  compared with their record. A reader that does not have the files can then say as of which
  day a number was unchanged.

### Fixed
- On Python 3.10, 13 modules could not be imported, among them the evidence report, the
  citation check and the export: they used a name that came with Python 3.11.

## [0.73.0] — 2026-12-25

### Added
- A claim check says apart whether the value is right and whether anyone knows how its file was
  made. `facts` in `--json` of `clew verify` and `clew claim verify`, in the Web API, the Python
  results and the MCP tools has `value` (`matches`, `differs`, `not checked`), `record`
  (`found`, `none known`) and one `sentence` saying what holds and what to do; the text output
  shows the sentence. A right value whose file came from no recorded run ended as `NO_LINEAGE`
  and read as wrong. No outcome, severity or exit code changed.
- The setting `git.public_url` in `.scitex/clew/config.yaml` names the public address of a Git
  service whose remote has a host name without a dot.

### Changed
- With registered sources (`clew register-source`), `clew verify` now fails a claim that reaches
  none of them also when nothing checked its value. Before, such a claim ended as
  `VALUE_UNCHECKED`, a warning, and the question for its source was never asked: exit 0. Now it
  is `UNSOURCED`, exit 17, and the unchecked value stays among the warnings; `clew claim verify`,
  the Web API and the MCP tool `clew_verify_claim` (new: `outcome`, `passes`) say the same. **If a
  project starts to fail here**, the message names the files to register, and how to give the
  reason for a step done by hand. A project without registered sources sees no difference. In
  general a finding that is only a warning, by default or by `verify.severity`, no longer ends
  the check of its claim: `--fail-on-exception`, `--require-support` and `--strict` also reach
  what stood behind it, an input withheld on this machine no longer hides that a run read files
  nobody recorded, and `clew claim verify` asks for the supports that `verify.require_support`
  demands. `clew verify` can therefore list more warnings than before.
- The Web API describes what a strict check asks for that a caller may not have: a recorded run
  that made the claim's file.
- Exit codes: `clew chain`, `clew dag` (also with `--target` and `--claims`), `clew rerun-dag`
  and `clew rerun-claims` exit 0 only when the check passed. Except for `clew dag` alone, they
  exited 0 whatever they found.
  Now 10 (`UNVERIFIED`) means that the check failed, or that nothing was checked or run (no
  recorded run wrote the file), and 20 (`NO_CLAIMS`) that `dag --claims` or `rerun-claims` found
  no claim. **A script that relied on 0** must read the code: under `set -e` add `|| code=$?` and
  test it, or read `is_verified` and `message` from `--json`, which is printed complete before
  the exit. A file that does not exist keeps exit 1 in `clew chain`.
- Exit codes: these exited 0 and now exit 10 as well. `clew claim verify` when `clew verify`
  would fail the claim (its source changed or is missing, its lineage is stale, ...);
  `clew check-stamp` when the runs are no longer as stamped; `clew git verify` without a run or
  without a git record; `clew bundle verify` and `clew bundle rerun` on a bundle that holds no
  run (the latter said `REPRODUCED`); `clew gate-completeness` with neither an answer nor a
  grounded claim; `clew mcp doctor` when a dependency is missing or the server does not load.
  **A script that relied on 0** must read the code, as above. Failures that already exited 1
  still do. `grounding`, `list-sources` and `prune` are queries and stay at 0; their help
  names the command that checks. All codes per command are in the skill page `34_exit-codes`.
- `--json` of `git verify`, `bundle verify`, `bundle rerun` and `gate-completeness` has
  `message` (a sentence when nothing was checked or run, else `null`), of `claim verify`
  `outcome`, of `dag` and `rerun-dag` `superseded`.
- `--json` of these commands has `message`, a sentence when something was not checked or run
  (else `null`), and `reason` for a run that could not be re-run or whose script failed (not in
  `chain`). No key was removed. The Python API and the MCP tools return results as before.
- A `--target` that no recorded run wrote fails `clew dag` and `clew rerun-dag` also when the
  other targets pass; it was left out in silence.

### Fixed
- An exported bundle names files relative to the project. A file outside the project appears by
  its name and is marked as outside (`external`, `<field>_external`); its folder on the machine
  that made the bundle no longer appears, neither in the reasons and details nor in a claim's
  metadata. The store keeps the full path, and a bundle made earlier opens as before.
- No web link for a remote whose host has no dot, such as `http://gitea:3000/...` or `localhost`,
  also with a port; only `https` without a port was left out. Nobody outside that network
  could open these links.
- A script that was changed and run again no longer fails the whole project for ever because of
  its older run. `clew rerun-dag` without `--target` leaves out the files that only the older
  run wrote, `clew dag` does so when they are gone, and both name it. It counts as older only
  when the later run ended well, had the same arguments and working directory, and used another
  version of the script; runs of one unchanged script (an array job) all count.
- `clew dag --claims` and `clew rerun-claims` cover every claim; they stopped after 100.
- `clew rerun-claims` without a matching claim runs nothing; it re-ran the whole project.
- A re-run leaves the project's links as they were. For a script that saves with
  `symlink_from_cwd=True` or `symlink_to=`, `clew rerun`, `rerun-dag` and `rerun-claims` left
  the link pointing into the removed sandbox.
- A run that saves outside its `<script>_out/` is still not re-run, because that would write
  over the original; the command now names the files and how to repair it.

## [0.72.0] — 2026-12-25

### Added
- `clew claim sync` (`scitex_clew.sync_claims`, MCP `clew_sync_claims`) makes a claims file
  the current claim set of one registrar and document: it adds and updates the listed claims
  and withdraws those that the same registrar no longer lists. Until now a claim removed from
  the spec stayed in the store and in `claims.json`. A withdrawn claim keeps its row and
  comes back when it is listed again; claims of others are never changed; an unchanged claim
  keeps its verification status. `--dry-run` writes nothing.
- A reader can tell a sentence from a checked value. A sentence is linked to its evidence by
  its author, so it carries the author's mark even when everything it rests on is verified:
  `legend.kinds.sentence` in `claims.json`, `\clewAuthorMark` and `\clewSentenceLine` in
  `clew_rendered.tex`, and `evidence_relation: author_interpretation` in
  `clew export-evidence`, on the claim and on the edges into it.
- `clew export-evidence` marks a file as `author_registered` when its recorded bytes match a
  source the author registered with `clew register-source`.
- `scitex-clew verify --lint` (`scitex_clew.lint_project`) runs the SciTeX linter over the whole
  project next to the claims. Errors in files behind a claim are listed with the claims that
  depend on them, the rest as counts. With `--strict` such an error, or a project that could
  not be checked, exits with the new code 33 `LINT_ERROR` (`verify.severity.lint_error`).
  What the project waives is shown: each `# stx-allow` behind a claim with its reason, and
  the rules and folders that its linter configuration takes out.

### Fixed
- The release build runs on every CI runner. It needed Apptainer and the build image at
  configured paths that exist on some runners only; it now also takes Apptainer from
  `PATH` and the image from the runner's own store. The image's digest is checked as before.
- `add_claim` with a source file that does not exist says so, and names the recorded files of
  the same name. It asked whether the file had been written inside a session.
- `clew.init_examples` and "Add examples" in the browser work from an installed wheel:
  the example scripts are now part of it (#240).
- In `clew export-evidence`, a graph node for a file outside the project no longer shows
  where the file lies on the build machine. It is named by the link inside the project it
  was read through, else `<external>/<file name>`; its hash is unchanged and the store
  keeps the full path (#277).
- The source manifest is found from any directory: its sources and `signing.pub` belong to the
  project the manifest lies in, also in `signed/`. `scitex_clew.grounded_claim_ids` and the
  submission gate read `signed/sources.json` too, and `clew register-source` stores the paths
  relative to that project.
- A source manifest that is asked for but cannot be used (missing, or none of its sources can be
  read) grounds no claim, and `clew verify`, `clew grounding` and `clew list-sources` say why.
- `resolved_status` in claims.json keeps `unrecorded` (the source was saved while the store was
  unavailable); it was exported as `registered`. It has its own entry in `palette` and is in the
  reader bucket `suspect`.
- `clew.dag()` and `clew dag` without a target check the whole project, as documented: the runs
  behind every recorded output. They looked at nothing. The command exits non-zero when that
  check fails or nothing is recorded; `clew dag --claims` says when no claim leads to a run.
- `clew.status()` counts every run once: new are `suspect_count` and `unknown_count`, with the
  lists `suspect` and `unknown`.
- `failed_runs` of `clew.stats()` and `list_runs(status="failed")` include runs recorded as
  `error`, `killed` or `incomplete`.
- The `grouper` setting is read from the user scope and `config/*.yaml` too, like every other key.
- The examples print existing keys and commands, and `clew dev skills --help` names itself.

### Docs
- The skill pages, the README files and the Sphinx pages describe the calls, commands, return values and defaults of this version. New: how to sign the source manifest and how to ask why a claim is not grounded.

## [0.71.0] — 2026-12-24

### Added
- `scitex_clew.origin("31.9")`, `scitex-clew show-origin 31.9` and the tool `clew_origin` say where
  a number in the text comes from: each registered claim that holds it, its source file, the
  script that computed it and its state. A number that no claim holds is "not known".

### Fixed
- A citation used in the main text and in the supplement stays while one of them cites it.
  Only the document compiled last was remembered, so compiling the supplement alone after
  it dropped the reference hid the citation of the main text until that was compiled again.
- The evidence report says "value and sources check out" only of a claim whose value was
  read from its source again. It said so of figures too, where only the files are checked;
  the reason is now "the source and the run behind it are as recorded".
- `source_keys={"pointer": "/auc"}`, as the documentation shows it, is accepted from Python and
  the web API too, not only on the command line: one place alone is the place of the whole
  value. A field that the value does not have is refused at registration; it was stored and
  failed at every check.
- The web API's claim check gives the same verdict as the evidence report. It called a
  claim unsupported when a package on the server was installed from a folder. Files
  outside the project are named without their folders.

## [0.70.1] — 2026-12-24

### Fixed
- Looking at a project writes nothing into it. Listing the claims or runs of a project that
  never used clew created `.scitex/clew/project-id` and a note of the project's location in
  it (#440). A project without an id now gets both with its first record; until then every
  reader finds it empty. `clew store adopt` accepts a main checkout that has no
  records yet.
- Recording a run no longer loads packages that the script did not ask for. The search for
  the project's own modules touched every lazily imported module, and that alone loads
  one: with the umbrella package installed, each recorded script pulled in the browser
  tools and pandas. A lazily imported module of the project is recorded once it is used.

## [0.70.0] — 2026-12-24

### Added
- `clew verify` says when the value of a claim comes from another script than before:
  "source changed: until <date> the value of this claim came from A (hash); since then it
  comes from B (hash)".
  Registering a claim again used to replace its source without a word, so a value taken
  from an edited copy of the script went unnoticed when both gave the same value. The
  notice stays until the author confirms the source (`clew claim confirm-source`,
  `scitex_clew.confirm_source`) or the claim returns to the earlier script. It changes no
  outcome, and an edited script under the same path is not reported.
- `clew claim diff <claim> [--against claims.json]` (`scitex_clew.claim_diff`): which
  scripts and files were added, removed or changed between an earlier claim graph and
  the one of today, for example since the first submission of a paper. It compares
  recorded hashes and runs nothing.

## [0.69.1] — 2026-12-24

### Fixed
- `source-version.json`: the sentence for readers no longer says "including
  uncommitted changes" when every source file of the claims is as committed and only
  another tracked file differs, such as a recompiled PDF. It now says which of the two
  is the case. The fields are unchanged.
- A Python file that a run copies with `shutil` (`copy`, `copy2`, `copytree`) is
  recorded: the source as an input, the copy as an output. Before, neither was, so
  code staged for another program was missing from the claim graph.

## [0.69.0] — 2026-12-23

### Added
- Files opened by compiled code are recorded on Linux 5.13 or later: Parquet,
  HDF5, SQLite, OpenCV, `soundfile`, `lxml` and `pyarrow.csv`. They open files
  without Python's `open`, so such inputs were missing from the record and a
  change to one went unnoticed. `metadata["capture"]["compiled_code"]` says
  whether the watch was active; `SCITEX_CLEW_NATIVE_CAPTURE=0` turns it off.
  A file above 10 GiB is named there (`too_large`) and warned about, not hashed;
  a file changed in the run but opened before it is named under `changed_only`.
- `clew verify` reports `READ_UNRECORDED` (exit code 32) when a run behind a
  claim read a file that could not be recorded: too large, or the system dropped
  events. A warning; an error under `--strict`. Before, the claim read as
  verified, although nobody would have noticed a change to that file.

### Changed
- The table of file checksums has an index for the run and one for the file path. Every
  step of a lineage searches by one of them and used to read the whole table: registering
  the 451 claims of a paper took 58 s instead of 186 s. A role that owns the tables adds
  them the first time it opens the store with this version, also on a shared database:
  its owner should know before upgrading. Other roles work as before until then, with one
  warning. On a managed database only `scitex-dev store migrate` adds them.
- Registering many claims at once (`add_claims`, `claims_batch`) opens the
  claims store once per project, not once per claim.
- `clew export-tex` gives the number of claims that rest on a hand-declared step
  (`\clew@exceptions`), so that a manuscript can name them instead of counting them as
  unverified.

## [0.68.0] — 2026-12-23

### Changed
- The "Provenance marks" box says what a mark on a sentence means: the values
  and references it rests on passed their checks, not that the sentence is
  true. A reviewer could not know this from the old text.
- Registering many claims at once (`add_claims`, `claims_batch`) asks for the
  lineage and the git version of a source file once per file, not once per
  claim. The hundreds of values of a manuscript come from a few dozen files.
- A passed check is labelled by what agreed instead of by its level's number:
  記録一致 / Record match, 元資料一致 / Source match, 再計算一致 / Re-run match,
  隔離環境一致 / Clean-room match (`LEVELS[n]["title_en"]` / `["title_ja"]`).
  The numbers and the keys `link`, `value`, `rerun`, `rebuild` are unchanged.
- A claim without a source of its own, such as a sentence that rests on other
  claims, now gets the reason "the claims it rests on were verified; the
  statement itself was not judged". It read like a check of the sentence.

## [0.67.0] — 2026-12-23

### Added
- `clew prune --all-claims` prunes to every current claim of the project at
  once: one graph for the whole paper, in which shared runs and files appear
  once. Claims that rest on nothing traceable are named.
- `clew prune` selects claims by pattern (`'e1_*'`, or `'*'` for all) and
  leaves claims out with `--exclude`. A pattern that matches nothing is an
  error.
- `clew prune --timeout` stops after 600 seconds unless told otherwise; `0`
  means no limit.

### Fixed
- `clew prune` and `clew.prune()` stopped with "has no source_file to prune" on
  a claim that rests on other claims, such as a sentence. The claim is now
  followed to the sources of the claims it rests on.

## [0.66.0] — 2026-12-23

### Added
- `clew export-live-paper` says when it leaves out a PDF's claim positions or
  citation verdicts because they were written for another build of that PDF
  (`sidecars_ignored` in the Python and JSON result). Until now the reader
  showed no marks and nothing said why. `--strict` exits 1 in that case.

### Fixed
- `clew store adopt --rebind-by-disk` now carries a claim's value along with its
  run. A claim re-bound to a worktree's new bytes kept the value registered for
  the old ones. The value the worktree registered for those bytes is used, and
  the report shows `old -> new`. When none was registered (`store rebase`), the
  report says `VALUE NOT UPDATED` and asks to register the claim again.

## [0.65.1] — 2026-12-23

### Fixed
- An output overwritten through an open that empties the file first and may read
  it back (`"w+b"`, which Pillow's `Image.save` uses) is no longer recorded as an
  input of the same run. The old bytes were hashed as an input, so a re-run got
  its own previous run as a parent, and claims on a figure turned stale when the
  figure changed. `"r+b"` and `"a+b"` still record the file as an input. Runs
  recorded before this version keep the wrong input until the script is run again.

## [0.65.0] — 2026-12-22

### Added
- `clew verify` reports `CHILD_PROCESS_UNRECORDED` (exit 31, severity key
  `child_process_unrecorded`): a run behind the claim started another program
  (`subprocess`, `os.system`, `os.posix_spawn`, a multiprocessing or joblib worker), and
  clew does not record what that program reads. Until now this was a documented
  limitation, and such a claim verified even after the program's input changed. A warning
  by default, an error under `--strict` unless the config sets it. The claim's stored status
  becomes `suspect`, so a manuscript no longer marks it as verified. Each run now records
  the programs it starts in `metadata["capture"]["child_processes"]` (name, short argv
  with credentials masked, count; never the environment).
  **`--strict` can newly fail for runs recorded from this version on.** Runs recorded
  earlier have no such field and verify as before: nothing is known about them.
- `clew.record_input(path, read_by="tail")` declares a file read by a program the run
  starts, which settles the finding for that program. Programs that read no project data
  can be listed in `capture.child_processes.ignore`.
- `source_keys` accepts `{"page": n}` (1-based) for a PDF source: it records where a
  reader finds the value. No value is read from the page, which may be a scan, so the
  claim is `VALUE_UNCHECKED` (an error under `--strict`), never verified; the file hash is
  checked as before. The evidence report gives the reason "cites page n; the value was not
  read from the page".

### Fixed
- A config file the program opens itself (`open("config/c.yaml")`, `yaml.safe_load`)
  stays in the pruned graph. scitex-session reports config files not used through
  `CONFIG` as unread, clew left them out, and a claim verified (also under `--strict`)
  after such a file changed. The run's capture now lists the config files the program
  opened (`metadata["capture"]["config_read_directly"]`). **Runs recorded before this
  keep all their config files**, because it is not known whether the program opened them:
  their claims can newly be `STALE_LINEAGE` if such a file has changed since.
- Docs: a forked worker's reads are not recorded either (the text named only spawned
  subprocesses).
- Citation check: a record from an aggregator (openalex-local) or an index (PubMed) no
  longer settles a DOI on its own. The chain asks the registries too: a registry's record
  replaces it (an arXiv DOI whose OpenAlex first author is "Jimenez-Gomez" now matches
  DataCite's "Jimenez, Carlos E."), and a DOI every registry asked reports as absent does
  not resolve (10.2307/4615733 was "matched" from OpenAlex although doi.org and Crossref
  return 404). When no registry can be reached the aggregator's record is kept, marked
  `registration_confirmed = False`, and the check says so in its reason. New `registry`
  attribute on resolvers (True for Crossref, DataCite, crossref-local and snapshots).

## [0.64.1] — 2026-12-22

### Fixed
- Claim legend: "verified" now reads "matches its source; the runs that produced it are
  unchanged." It used to say "the analysis behind it still checks out", which claimed
  correctness that a hash check cannot establish (#399). The manuscript-provenance-marks
  skill table carries the same wording; a test keeps it a provenance statement.

## [0.64.0] — 2026-12-17

### Added
- `scitex_clew.verdict_of(claim, outcome)` and
  `scitex_clew.write_source_version(bundle_dir, project_root, entries,
  repository_url=None)` are public: an app that assembles its own Live Paper
  bundle writes each claim's honest verdict (`verified` / `unverifiable` /
  `contradicted`; unverifiable = the link cannot be proven, not that the
  result is wrong) and `source-version.json` through the top-level package.
  Python-only building blocks; the CLI/MCP surfaces for the same output are
  `clew verify --level N --json` / `clew_verify_levels` and
  `clew export-live-paper` / `clew_export_live_paper_bundle`.
- Git version facts in the record. Inside a git work tree a run records the
  repository (root, HEAD, branch, committed_at, dirty, untracked, remote URL
  without credentials) and, at close, each input/output/script's last commit
  and state (`runs.metadata["clew_git"]`); a claim records the same for its
  document and source (`Claim.git`); a stamp names the commit
  (`metadata["git"]`). Plain `git` with timeouts; nothing changes outside git;
  `SCITEX_CLEW_GIT=0` turns it off.
- `scitex_clew.verify_git()` / `clew git verify` / MCP `clew_git_verify`: per
  file `unchanged`, `recommitted` (same bytes, the commit moved: rebased,
  amended or committed after the run), `content_changed`, `missing` or
  `not_recorded`. `scitex_clew.git_state()` / `clew git state` /
  `clew_git_state` show the repository as clew records it.
- Live Paper bundles carry `source-version.json` (the commit the sources were
  at, with commit/history links for Gitea, GitHub and GitLab remotes and a
  ready-to-show `summary.ja` / `summary.en`); `export-live-paper
  --repository-url` / `repository_url=` set the web address.
- Verification levels and honest verdicts. `scitex_clew.verify_levels(level)`
  / `clew verify --level N` / MCP `clew_verify_levels` check every claim up to
  level 1 (link: hash + lineage), 2 (value re-read from the source), 3 (the
  computation re-run in a sandbox; costly, premium) or 4 (rebuild in an
  isolated environment; premium, reported `unavailable` for now), and give
  each claim one verdict: `verified` (proven at `achieved_level`),
  `unverifiable` (the link cannot be proven -- the source changed, is missing
  or has no recorded computation; the result may still be right) or
  `contradicted` (a re-read value or a re-run differs), with English and
  Japanese labels (「つながりを確認できません（元資料が変わった）。結果が誤りとは限りません」).
  Each verdict is recorded with its level and time
  (`scitex_clew.claim_level_history`). The evidence report adds
  `verification` per claim; its contract `state` is unchanged. Level mode is
  never more lenient than plain `clew verify` with the same options
  (`--strict`, `--fail-on-exception`, `--require-support`, `--config`): a
  failing gate keeps its own exit code.

## [0.63.1] — 2026-12-16

### Fixed
- A hosted tenant store now holds every Clew store. `scitex_clew.tenant.tenant_schemas()`
  returned only the five lineage/claims stores, so a host never provisioned
  `citations`, `stamps` or `environments` for a tenant, and the tenant login
  (which may not create tables) failed the first write with "permission denied
  for schema scitex_u_...". A Writer compile on the Hub therefore stored no
  citation verdicts for a new user. `tenant_schemas()` is now Clew's full store
  list, and `provision_tenant` run again for an existing tenant creates the
  stores it lacks (the host's backfill; for the Hub,
  `manage.py provision_project_stores`).

## [0.63.0] — 2026-12-15

### Added
- `export-live-paper` bundles the paper's supplementary PDF: a scitex-writer
  project's `02_supplementary/supplementary.pdf` (found beside
  `01_manuscript/`), or `--supplementary PATH` / `supplementary=PATH`, with
  its `supplementary.pdf-anchors.json` and
  `supplementary.pdf-citation-verification.json` when bound to those bytes.
  The supplement's citation verdicts follow the citation claims, as the
  manuscript's do. `--no-supplementary` leaves it out. scitex-live-paper
  0.5.48+ shows it behind a Main / Supplementary switch.

## [0.62.1] — 2026-12-15

### Fixed
- Installed-package metadata is no longer recorded as run data. With an
  editable install (`pip install -e`), `importlib.metadata` reads the
  package's `*.egg-info/PKG-INFO` / `top_level.txt` from its source tree,
  outside `site-packages`, and the capture recorded those files as external
  inputs of every run. Anything under a `*.dist-info/` or `*.egg-info/`
  directory is now the software environment, inside the project or out.
- Hub Clew app: a project whose runs were recorded on such a host showed an
  empty graph and a 422 ("explicit project-path migration") on the Project
  and Claims tabs, because the read worker refuses records outside the
  project. The worker now reads past package-metadata input rows already in a
  store; any other path outside the project still fails closed, now with a
  plain-language message (also the detail of the claims API's
  `clew.path_outside_project`).

## [0.62.0] — 2026-12-15

### Added
- Claims on a SciTeX host: the `clew` Web API (`scitex.apis` entry point),
  served at `/api/v1/clew/` and as the MCP tools `clew_claims_list`,
  `clew_claims_get`, `clew_claims_create` and `clew_claims_validate` (and so
  through `scitex-sdk api call` and `ApiClient`). The host hands each call an
  authorized project and its private store and never imports Clew; Clew runs
  each request in its own process. `validate` (Clew's verify) answers each claim's outcome and
  exit code plus the provider-neutral state Live Paper shows. Every path is
  project-relative: a path, link or `file:` support that resolves outside the
  project is refused (422), and answers never show host paths.

## [0.61.1] — 2026-12-15

### Fixed
- Claims with no source of their own (a sentence, or a table resting only
  on its supports) get their status recomputed from their supports on every
  verify: all supports verify -> `verified`, any fails -> `suspect`. Before,
  a `suspect` set while a support was failing or not yet registered (for
  example mid-compile) stayed `suspect` after the supports recovered, so the
  stored status and every export of it (`claims.json`, the Live Paper
  summary) disagreed with `clew verify`, which reported the claim OK.

## [0.61.0] — 2026-12-15

### Fixed
- Citation check: an entry with an arXiv identifier and no `doi` field
  (`eprint` + `archivePrefix = {arXiv}`, an arxiv.org link, `arXiv:<id>`) is
  looked up by its arXiv DOI `10.48550/arXiv.<id>` instead of being reported
  `no_doi` ("could not be looked up"). A reference with an identifier is
  always looked up.

### Changed
- Live Paper bundle: when it carries citation claims, its
  `citation-verification.json` (the PDF bibliography marks) is written from
  those claims, so the reader's Citations tab and its PDF marks show one
  verdict per citation. Without citation claims the compile's sidecar is
  carried as before.

## [0.60.1] — 2026-12-15

### Fixed

- **`store adopt` and `store rebase` keep history instead of dropping it.**
  0.60.0 treated several byte versions of one path, recorded by different
  runs, as a conflict, and `--resolve-by-disk` HID every row whose bytes
  were not on disk; a real dry run would have dropped about 408 rows of
  ordinary re-recording history. Now:
  - Rows from other runs at the same path are history and are kept side by
    side. Verify and registration pick the producer by content.
  - Only identity clashes refuse, writing nothing: the same session and
    path with other bytes; for adopt also the same session with another
    script, and one cite key with two DOIs.
  - No operation hides or deletes a provenance row.
  - `--resolve-by-disk` is now `--rebind-by-disk` (the old name still
    works). It only re-binds claims on touched paths to the run that
    recorded the bytes on disk, and lists every change and every claim it
    left alone.
  - `adopt` no longer overwrites a claim the main checkout already has; it
    reports it in `claims_kept`. The report's `moved` is now `copied`, and
    `dropped` is always empty.

## [0.60.0] — 2026-12-15

### Added

- **`clew store adopt --from-worktree <path> [--into <main>]`** (Python
  `adopt_worktree`, MCP `clew_adopt_worktree`). Since 0.58 a linked git
  worktree has its own scope, and `store rebase` works within one scope, so
  a main checkout could not take over the records a merged worktree
  re-recorded and kept resolving its claims to its own older runs. Adopt
  copies the worktree scope's runs, file hashes, session parents,
  environments, claims and citations into the main checkout's scope, paths
  re-keyed from the worktree root to the main root; the worktree's scope is
  left untouched. It refuses, writing nothing, on any row that cannot
  coexist (one claim id or output file with two producers, one session id
  with two scripts, one cite key with two DOIs), listing both sides'
  sessions, timestamps and hashes. `--dry-run` shows the moves and the
  conflicts; `--resolve-by-disk` keeps, for claim and file conflicts, the
  side that recorded the bytes on disk and reports every dropped row.

### Fixed

- **`clew store rebase` refuses to merge two producers of one file.** When
  `--to` already recorded an output that the rows moved from `--from`
  record with different bytes (a copy or worktree re-run after the
  original), the rebase silently left both, and claims resolved to whichever
  run was recorded last — on a real project 179 of 254 claims then failed
  verify. It now refuses and writes nothing, listing each conflict: the
  file, the claims resting on it, and every row's session, timestamp and
  recorded hash (`--dry-run` lists them too; `--json` exits 1 with
  `conflicts`). `--resolve-by-disk` (`rebase_store(...,
  resolve_by_disk_bytes=True)`, MCP `resolve_by_disk`) keeps the side whose
  recorded hash is the bytes on disk at `--to`, hides the other side's rows,
  re-binds claims that rested on them, and reports every `dropped` row and
  `rebound` claim; a conflict the disk does not decide (neither or both
  sides recorded those bytes) is refused. Only output rows conflict; a
  rebase without conflicts is unchanged. The report gains `conflicts`,
  `dropped` and `rebound`.

## [0.59.0] — 2026-12-15

### Fixed

- **Recent DOIs are verified online instead of reported unresolved.** The
  offline corpora (crossref-local, openalex-local) are snapshots, so a DOI
  published after the snapshot was "does not resolve" and authors marked
  real papers `manually_verified` to get past it. `auto` now asks the
  Crossref REST API (no key), then PubMed (NCBI E-utilities), then DataCite
  for DOIs no offline corpus holds. Such a citation is `matched` with
  `resolver_kind: online` and a reason saying the offline corpus lacked it;
  the bundle re-check reports it as the new state `present_online` (rerun
  report schema 1.3.0), never as `present`. A miss is `unresolved` /
  `absent` only when a registry (Crossref, DataCite, a snapshot) answered
  it and no registry failed: an offline-corpus or PubMed miss alone, or the
  network down, is `unchecked` / `unavailable`. Requests send a generic
  client name and no e-mail, are rate-limited per host, retried once after
  `Retry-After` on 429/503, and answers are cached for 7 days
  (`$SCITEX_CLEW_DOI_CACHE`, `off` disables).

- **One title normaliser.** `scitex_clew.title_similarity` /
  `normalize_title` (new public API) replace clew's private title folding
  and are what scitex-writer's citation-trust check now scores with, so the
  two checks can no longer disagree on a title. Fixed on the way: `\textbf`,
  `\url`, `\ldots`, `\omega` were read as accent / special-letter commands
  (`\t`, `\u`, `\l`, `\o`); an accent swallowed the space after its letter
  (`caf\'e d\'ej\`a` became `cafedeja`); math-mode Greek letters were
  dropped; HTML entities and tags in registry titles were compared as text;
  non-Latin letters were removed; `ß` did not fold to `ss`.

- **External capture excludes the interpreter even under a temp root.** A
  path under a temp root was judged only by the temp rule, which skipped the
  interpreter's own prefixes; a venv under `$TMPDIR` (`uv run --with`,
  tox/nox, pipx, CI scratch dirs, a `TMPDIR` under `$HOME`) could have its
  stdlib / site-packages reads recorded as external inputs. Only the coarse
  system roots now yield to the temp rule.

## [0.58.0] — 2026-12-15

### Changed

- **A linked git worktree has its own provenance scope.** clew 0.41-0.57
  resolved a `git worktree add` checkout to its main checkout's project id,
  so every worktree and the main checkout wrote one pool of records: two
  worktrees running the same pipeline concurrently picked up each other's
  session runs when registering claims. A worktree now mints its own
  `.scitex/clew/project-id` like any other checkout; the main checkout's id
  is unchanged and never minted from a worktree. Sharing is explicit only
  (`SCITEX_CLEW_PROJECT=<main id>`, or the main id file copied into the
  worktree) and a worktree that resolves to its main checkout's scope warns
  on every run. A worktree minting its own id beside a main id warns once,
  naming both ids. Records older clew wrote from a worktree stay in the main
  checkout's scope (`clew store rebase --from <repo>/.worktrees/<name> --to
  <repo>` still adopts them there).

## [0.57.2] — 2026-12-15

### Fixed

- **`clew export-tex` escapes a `claim_value_format: plain` claim.** The
  flag lives in the claim's `metadata`, but the manuscript feed never carried
  it, so the TeX renderer wrote reader text verbatim: a `%` in a sentence
  commented out the closing brace of `\@namedef{clew@val@<id>}` and the
  manuscript failed to compile. Each value/figure entry of the feed (and of
  `clew export-claims --unified`, schema still `1.7-unified`) now has
  `claim_value_format`: `"plain"` or `null` (a display-ready LaTeX string,
  written verbatim as before). Only this key travels; the rest of the
  metadata stays out of the feed.

## [0.57.1] — 2026-12-15

### Added

- **`clew bundle rerun --strict` fails on an absent citation.** With
  `--strict` (Python: `rerun_bundle(..., strict=True)`), a cited reference
  the resolver answered for but no longer holds (removed, moved to another
  DOI, or changed) exits **30 `CITATION_ABSENT`**, a new code in the exit-code
  registry. `unavailable` never fails — an unreachable resolver is not
  evidence of absence — and neither do `exception` and `no_doi`. Without
  `--strict` the re-check stays report-only. A project can lower it with
  `verify.severity.citation_absent` in `.scitex/clew/config.yaml`. A run that
  did not reproduce still exits 1 first. The rerun report (1.2.0) records
  `strict`, `exit_code` and `exit_name`; `executable` is unchanged.


## [0.57.0] — 2026-12-15

### Added

- **`clew bundle rerun` re-checks every cited reference.** The re-run mode now
  asks the DOI resolver again whether each cited work is STILL in the
  database, not only whether it was found once: `present` (still resolves,
  same DOI, same record), `absent` (the resolver answered but the record is
  gone, moved to another DOI, or changed), `unavailable` (the resolver could
  not answer — never counted as absent), `exception` (declared by hand, kept
  with its reason, not looked up) and `no_doi`. It uses the resolver clew's
  citation check is configured with and names the source that answered, with
  its version or date when the resolver can tell. `--resolver` chooses
  another; `--no-recheck-citations` turns it off. The result never changes
  `executable` or the exit code; the text output adds a one-line summary.
  Plain `clew verify` still makes no lookups. Formats (additive):
  evidence-bundle **1.1.0** carries the project's `citations` (1.0.0 bundles
  still load, verify and rerun); rerun-report **1.2.0** adds `citations`,
  `citation_summary` and `citation_resolver`. Python:
  `rerun_bundle(..., recheck_citations=True, resolver=None)`.


## [0.56.3] — 2026-12-15

### Changed

- **A citation verified by hand is a declared exception, not verified.** A bib entry without a DOI that an author vouches for (`manually_verified = {reason}`) was shown as verified; only a lookup verifies. It is now in the exception state (the same state as a hand-declared analysis step), with the reason shown, and the evidence report gives it `not_checkable`. Citations are now shown in all four states. A DOI, when present, is still always looked up.


## [0.56.2] — 2026-12-13

### Added

- **A real reference with no DOI can be verified by hand.** A bib entry with
  no DOI (a conference paper missing from Crossref, a book, a report) may
  carry `manually_verified = {<reason>}`. The citation check then reports
  outcome `manual`, shown as "manually verified" with the reason, and the
  citation passes `clew verify-citations` instead of failing with exit 15.
  The reason is required; nothing is resolved and no metadata is invented;
  a DOI, when present, is always looked up instead.
- **`claim_value_format: plain`.** A claim whose `metadata` says so has
  reader text as its `claim_value` (a sentence as the PDF shows it);
  `clew export-tex` escapes it before writing it into `clew_rendered.tex`.

### Fixed

- **arXiv and other DataCite DOIs resolve.** `10.48550/arXiv.<id>` and other
  DOIs registered with DataCite (Zenodo, Figshare, Dryad, ...) were reported
  as "the DOI does not resolve to any record", because the offline corpora
  are Crossref-derived. The new `datacite` resolver asks the DataCite
  registry; `auto` asks it after the offline corpora, only for DOIs they do
  not hold. `SCITEX_CLEW_CITATION_RESOLVER=offline` keeps the check offline.
- **`clew store rebase` moves a citation's checked bib file.** A citation
  claim records the bib entry it was checked against (`check_json.bib_file`
  plus the entry's hash), but the rebase moved only `manuscript_file`. After
  re-keying a worktree onto its parent, every citation still named the
  worktree's bib file, and the Live Paper bundle listed it as
  `.worktrees/<name>/...bib`; once the worktree was deleted the entry could
  not be re-read. The bib file inside the check now moves with the project
  (a bib file outside the old root is kept as recorded).

## [0.56.1] — 2026-12-13

### Fixed

- **A sentence resting on grounded claims is no longer UNSOURCED.** With a
  registered-source manifest active (`clew register-source`), `clew verify
  --strict` failed every sentence claim (`\sclaim`, a text claim with
  `supports` and no source of its own) as UNSOURCED (exit 17), because the
  gate walked the provenance chain of a source file the sentence does not
  have. A claim with supports and no source of its own is now grounded
  through them: iff every claim it rests on is grounded, recursively.
  `cite:` and `file:` entries carry no data lineage and are checked by the
  support pass as before; an unknown entry or a cycle is not grounded.

## [0.56.0] — 2026-12-13

### Added

- **Claims can rest on other claims (`supports`).** A sentence such as a
  conclusion rests on statistics, figures, tables and values, a cited
  reference, or (a methods sentence) the code or config it describes, rather
  than on a file of its own. `add_claim(..., supports=[...])` (also
  `register_intermediate`, `clew claim add --supports`, the MCP
  `clew_add_claim`) takes claim ids, `cite:<key>` and `file:<path>` entries
  (files are SHA-256 pinned at registration). Self-support, a text claim as
  evidence and cycles are refused at registration. `clew verify` checks the
  supports upstream first, each once per pass, and reports the worse of the
  claim's own check and its supports': new codes `SUPPORT_FAILED` (26, names
  the failing upstream and the path to it), `SUPPORT_MISSING` (27) and
  `CLAIM_CYCLE` (28). A claim with supports and no source of its own now
  verifies when all its supports verify (it used to be `UNVERIFIED`).
  Opt-in `clew verify --require-support text` (config
  `verify.require_support`) fails a text claim with no supports as
  `UNSUPPORTED` (29); off by default. Clew checks the chain of evidence, not
  whether the inference holds.
- **Evidence report contract 1.6.0** (minor, additive): a claim's graph holds
  the claims it rests on as `claim` nodes (files as `input` nodes), each with
  an optional per-node `state`, joined by `supports` edges. scitex-live-paper's
  master schema is the vendored 1.6.0 file, copied verbatim.

### Fixed

- **Hosted tenant stores created by an older Clew open again after an upgrade.**
  0.55 declared `claims_rows.source_references`; the tenant login (SELECT /
  INSERT / UPDATE only) then failed every open with `must be owner of table
  claims_rows`, because the store tried to add the column itself.
  scitex-dev 0.72 refuses that open with `StoreSchemaOutdatedError` and no
  DDL, and `scitex_clew.tenant.provision_tenant()` now applies the new fields
  to existing stores as the owner (`scitex_dev.store.migrate_store`). A host
  migrates every tenant at deploy time with `scitex-dev store migrate --dsn
  <owner DSN> --schema scitex_clew.tenant:tenant_schemas --owner-role <owner>
  --all-namespaces`. A refused open names both commands. Requires
  scitex-dev >= 0.72.0.

### Changed

- **No schema change for supports.** They are stored in the claims' existing
  `metadata` column under reserved keys (no new column in `claims_rows`, so
  no owner migration and no `StoreSchemaOutdatedError` for tenant roles), so existing stores keep working
  without any `ALTER TABLE` at open (which a least-privilege role cannot run);
  `Claim.metadata` still returns the caller's keys only. Legacy supports that
  `register_intermediate` packed into `claim_value` still read back;
  `clew claim migrate-supports` stores them natively.
- `register_intermediate` uses `name` as the claim id, so other claims can
  name it in their supports.

## [0.55.0] — 2026-12-12

### Changed

- **The evidence report carries graph data only, with shared provenance stored
  once (contract `scitex-live-paper.evidence-report` 1.5.0).** A manuscript's
  claims mostly rest on a few provenance graphs that differ only in the claim
  node, yet every claim carried its whole graph plus a pre-drawn SVG: one
  900-claim paper's `evidence-report.json` was 55 MB, most of it drawings;
  it is now 1.7 MB (17 shared graphs). The report has a top-level `graphs`
  map (graph id -> the graph without its claim node and the edges touching
  it; id = `"g"` + the first 16 hex digits of the SHA-256 of its canonical
  JSON), and each
  claim's `graph` is `{"ref": id, "nodes": [claim node], "edges": [its
  edges], "summary": ...}`. `scitex_clew._evidence_provider.resolve_graph`
  implements the reader's rule and gives back exactly the old inline graph.
  `render_graphs` now defaults to False (the reader draws); opt in with
  `render_graphs=True` or `--with-drawings` on `clew export-evidence` and
  `clew export-live-paper` (`export_live_paper_bundle(with_drawings=True)`),
  which puts the drawing on the claim's own object. `shared_graphs=False`
  keeps graphs inline (the 1.4.0 form); clew's own signed evidence bundle
  keeps them inline. The vendored schema is now 1.5.0. A pruned graph also
  no longer repeats an identical edge, and lists its claim node last.

## [0.54.1] — 2026-12-12

### Fixed

- **Verifying every claim no longer re-reads the provenance-gap ledger per
  claim.** `verify_claim` asked the gap ledger once per claim and each ask read
  and parsed the whole ledger, so `verify_all_claims` (and `clew export-tex`,
  which a manuscript compile runs) spent most of its time there: 34 s for 900
  claims. The parsed ledger is now kept until a ledger file changes (size or
  mtime): 4.4 s for the same 900 claims.

## [0.54.0] — 2026-12-12

### Fixed

- **Registering claims no longer slows down as the store grows.** Every
  `add_claim` rebuilt `claims.json` by re-walking the lineage of EVERY stored
  claim, so registering a manuscript's claims was quadratic: about 37 s per
  claim with 885 claims stored, more than 7 h for 900. Now only the added
  claim's entry is re-enriched and the other entries are kept from the
  current file (the whole file is still rebuilt whenever it cannot be trusted
  to match the store, e.g. after claims were added with the export off), and
  the file is written without re-encoding unchanged entries.
  `SCITEX_CLEW_AUTO_EXPORT_CLAIMS=full` keeps the old rebuild-every-time
  behaviour. New `clew.add_claims([...])` and `with clew.claims_batch():`
  defer the export to one rebuild at the end and log progress (count, rate,
  ETA) at INFO; a full export of many claims logs its progress too.

## [0.53.0] — 2026-12-12

### Fixed

- **The evidence report draws each graph once, and never an unreadable
  one.** One paper's `evidence-report.json` was 167 MB, because about 30
  claims each carried a multi-MB drawing of the same 794-node graph. The
  report now draws each distinct graph once per export (a content-hash
  memo shared by every claim), stacks sibling files (figrecipe >= 0.51.0
  groups one file name across run directories: that graph draws as 12
  boxes), and leaves out a drawing that still has more than
  `max_drawn_boxes` boxes after stacking (default 300; the reader lists
  the graph's nodes). On that paper the report is 19 MB, every graph is
  drawn, and the export takes 46 s instead of 404 s.

## [0.52.0] — 2026-12-12

Two separate rules: (1) minimality -- unread inputs leave the pruned graph;
(2) readability -- sibling files are drawn as one box.

### Changed

- **(1) The pruned graph leaves out config files a run loaded but never
  read.** A `@stx.session` loads every `./config/*.yaml` at start, so each
  was a run input and every pruned graph listed them all, read or not (one
  paper's running-example claim: 9 config files, 2 read). scitex-session >=
  0.8.0 reports, per run, the config files the program never touched
  (`metadata["config_access"]["unread_files"]`: never named through
  `CONFIG`, `CONFIG` never exposed whole, never loaded again). Levels 1 and
  2 now leave those inputs out and list them in `PrunedGraph.unread_config`
  (`to_dict()["unread_config"]`). `keep_unread_config=True`
  (`clew prune --keep-unread-config`, `prune(..., keep_unread_config=True)`,
  `compare_levels(...)`) gives the conservative graph; level 0 keeps every
  input; runs without the report keep every input.

### Added

- **(2) Claim-graph drawings stack sibling files, by a general rule.** Each
  file node carries its parent directory as a stacking hint and its role as
  `kind`, so figrecipe draws sibling files -- same directory, same role,
  same state, identical producers and consumers -- as one box such as
  `data/raw/*.csv (12)` or `figures/*.png (5)`. No directory or file type
  is special. The rendering maps every member id to that box and lists
  `stacks` (stacked box -> member ids). Failing files are never stacked.
  `render_graph(..., stack=False)` and the `graph-render` port's
  `{"stack": false}` option draw the expanded view.

## [0.51.2] — 2026-12-12

### Fixed

- **The evidence bundle no longer carries graph drawings.** `clew bundle
  export` built its claims from the evidence report with each graph's
  pre-rendered SVG drawing (contract 1.4.0 `rendering`), which the bundle,
  a verification record, never uses. One paper's bundle grew from 9 MB to
  161 MB (over GitHub's 100 MB file limit) and took minutes to export. The
  bundle keeps each claim's graph; a reader draws it.

- **Re-running a script that reads back its own output no longer chains the
  runs.** A run that saves a file and reads it back (a figure composed from
  panels it just drew) bound that input to the newest OTHER run that had
  written the same bytes, so a second run of the script made the first run
  its parent; once the first run's other outputs were overwritten, the claim
  failed as `STALE_LINEAGE`. An input whose bytes the run itself wrote no
  later than it read them now has no upstream producer
  (`_chain._routes.self_produced`, used by every binding path: recording,
  verify, prune and journal recovery). A run that reads a parent's file and
  then rewrites the same bytes keeps that parent.

- **A JPEG figure reaches the Live Paper reader, and a figure it cannot show
  is reported.** The bundle carries the file a figure claim verifies, so a
  figure saved as JPEG ships as `figz/<figure_id>.jpg`; scitex-live-paper
  0.5.23 shows it (earlier readers showed only SVG and PNG and said "Figure
  unavailable"). A source in a format no reader shows (TIFF, PDF, ...) is no
  longer copied in silently: its claim is listed in `figures_missing`.
  `FIGURE_SUFFIXES` names the formats.

### Added

- `clew export-live-paper --strict` exits 1 when a figure claim is left
  without its image, so a Makefile step fails instead of shipping a bundle
  whose figures read "Figure unavailable".

## [0.51.1] — 2026-12-09

### Added

- Include a figure's working recipe path in Live Paper bundles when the claim
  declares it and the recipe exists inside the project.

## [0.51.0] — 2026-12-08

### Added

- Attach located evidence to a claim. Store a hash-pinned project file with a
  rectangle, coordinate system and optional page, or a time interval in seconds.
  Python, CLI and MCP registration accept the same representation. Verification
  reports modified and missing source files.
- Share source references explicitly in signed, portable evidence bundles.
  Public Live Paper exports omit the reference paths, hashes and selectors.

### Fixed

- Preserve recorded figure IDs in exported Live Paper bundles.

## [0.50.1] — 2026-12-07

### Changed

- **The project page is `github.com/scitex-ai/scitex-clew`.** The attribution
  link (`\clewAttributionURL`, `legend.attribution.url`), the attestation
  URL in `claims.json` and pyproject's Homepage / Repository / Issues pointed at
  the old personal location.

### Added

- **The short address beside the credit line.** `legend.attribution.address`
  and `\clewAttributionAddress` carry `github.com/scitex-ai/scitex-clew`, so
  a host can print it in small grey type where a link cannot be followed (paper).

## [0.50.0] — 2026-12-07

### Added

- **The Live Paper bundle reports figure claims left without an image.**
  `export_live_paper_bundle` returns `figures_missing` (the ids of figure
  claims with no `figz/` blob: source missing, outside the project or a
  link), and `clew export-live-paper` warns about them. Tests pin that every
  `figure_id` in the bundle's `claims.json` has its blob, named from the same
  record, and that the blob is the file the claim verifies even when the
  manuscript embeds a copy under another name.

- **Citations are their own kind of claim, checked against the cited work.**
  `clew.register_citations(keys, bib_files, manuscript_file=...)` (and
  `clew citation register`) records, for every cited key, the bib entry (file
  and a SHA-256 over its fields) and a resolution record: the DOI looked up in
  an offline resolver (`crossref-local`, then `openalex-local` where
  installed, or a JSON snapshot; `SCITEX_CLEW_CITATION_RESOLVER`) and the
  record's title, first author and year compared with the entry, field by
  field. States: verified (resolves and matches), suspect (no DOI, or not
  checkable offline), failed (does not resolve, differs, or the entry is gone
  or changed). A key no longer cited is withdrawn. `clew.check_citations`
  runs the same check without storing.
- **`claims.json` 1.7 lists citations apart from claims.** A `citations` list
  (each entry `claim_type: "citation"` with the formatted reference, DOI link,
  reason and the field-by-field comparison), `citations_count`,
  `attestation.citation_counts` (now also `checked` and the summary `text`)
  and `legend.citations`. `claims_count` and every claim count are unchanged.
- **The manuscript's citation line.** `clew export-tex` writes
  `\clew@citationschecked{M}` and `\clewCitationSummary` ("K citations, M
  checked against their source"), worded in `_legend` like the statuses.

## [0.49.1] — 2026-12-07

### Fixed

- **The manuscript's "N claims" no longer counts citations.** The unified
  render feed counted every entry, citations included, as a claim, so a
  project with references showed a larger total in the PDF's Provenance marks
  box than in `claims.json` and the Live Paper viewer (e.g. 98 against 96).
  `attestation.total`, `verified_count`, `unverified_count` and `counts` now
  count claims only, matching `claims_count`; citations get their own
  `attestation.citation_counts` (`total`, `verified`, `suspect`, `failed`,
  `unverified`) and `clew export-tex` writes `\clew@citations{K}`.
  `badge_state` still covers every mark, so a stub citation keeps it
  `failing`.

## [0.49.0] — 2026-12-07

### Added

- **Clew's mark on the attribution line.** The line "Provenance marks provided
  by SciTeX Clew vX.Y.Z" now starts with Clew's official icon (the ball of yarn from
  the SciTeX package icon set, an original SciTeX drawing, vendored unchanged
  as `_claim/_assets/clew.svg`). `clew export-tex` places a vector
  PDF of it, in SciTeX navy, beside `clew_rendered.tex` and names it
  `\clewAttributionIcon`; scitex-writer draws it at text height. The PDF is
  shipped, converted once from the SVG, and a test checks that it was made from
  the current SVG. Nothing is converted or fetched at compile time.
  `claims.json` `legend.attribution` gains `icon`: the same SVG as an inline
  data URI, for a Live Paper Key.

## [0.48.0] — 2026-12-07

### Added

- **Offline-run manifests in the shape cluster jobs write.** A `files.csv`
  row whose `kind` is not input/output (e.g. `sidecar` for SQLite -shm/-wal
  files) is counted and reported as non-provenance instead of refused; a
  `counts: [{role_kind, n}]` block is checked exactly (a disagreeing legacy
  `n_<x>` is then a warning); `missing_inputs` / `missing_inputs.txt` names
  inputs absent at run time, reported and stated in the exception reason;
  unquoted YAML timestamps in the header no longer break ingest. Checked
  end to end on a 20,478-row cluster manifest: ingest 24 s, verify 5 s,
  peak RSS 145 MB.
- **Offline runs: steps computed where no store was reachable join the claim
  graph as `exception` nodes.** A GPU job on an HPC cluster (or any run on
  another machine) is described on its host by a manifest — `manifest.yaml`
  (step, reason, code identity incl. git commit and dirty flag, config files,
  `n_*` counts) + `files.csv` (`role, kind, path, size, mtime, sha256`,
  project-relative paths, tens of thousands of rows) — written by
  `clew offline-run write` (`scitex_clew.write_offline_manifest`) or by the
  job itself, checked by `clew offline-run validate`
  (`read_offline_manifest`), and recorded here by `clew offline-run ingest`
  (`ingest_offline_run`). The lineage becomes raw data -> offline step ->
  local sessions -> claims instead of the step's outputs posing as root
  inputs. Verification hash-checks the declared files present here (an input
  without sha256 by size, reported as weaker), takes files not on this host
  as declared, and never re-runs the step (`clew rerun` hash-checks it
  instead). Claims downstream read `exception` — the existing status for "a
  hand-declared step is not checked" — never `verified`, and carry the
  declared reason. MCP: `clew_read_offline_manifest`,
  `clew_ingest_offline_run`, `clew_write_offline_manifest`. Skill leaf
  `23_offline-runs.md`; worked example `examples/offline_run/`.
- **`clew declare-exception SESSION --reason "..."`
  (`scitex_clew.declare_exception`): declare a recorded run a step that is
  not re-run.** For computation on other machines recorded into the same
  store (a Postgres DSN reachable from the cluster) or merged in with
  `clew records import --rebase CLUSTER_ROOT=LOCAL_ROOT` — the preferred
  routes; the manifest is the fallback when no store is reachable. The run
  becomes an `exception` node with the reason (e.g. "GPU computation is
  heavy; rerunning it under Clew is impractical"): files present here are
  still hash-checked, files not on this host stand as declared, `clew rerun`
  never executes it, and claims downstream read `exception`. A run marked
  `exception` without this declaration keeps the strict missing-file rule.
  MCP: `clew_declare_exception`.
- **`clew declare-withheld PATH --reason "..."`
  (`scitex_clew.declare_withheld`): an input whose real content stays
  private while a redacted stand-in is published.** Every recorded run that
  read exactly those bytes records the path, the sha256 of the real content
  and the reason. Where the real file is present it is hash-checked as usual;
  where it is absent or a stand-in, the input stands as declared and the run
  reads as an exception ("<file> withheld: <reason>"), so claims downstream
  read `exception` instead of failing — in `clew verify` and in
  `claims.json`. MCP: `clew_declare_withheld`.
- **`clew verify` reports exceptions: new pattern `25 EXCEPTION`.** A claim
  whose lineage passes through a hand-declared step is listed with the
  step's reason. It is a warning by default and also under `--strict`
  (allowed, always reported); `clew verify --fail-on-exception`, or
  `verify.severity.exception: error` in `.scitex/clew/config.yaml`, makes it
  fail with exit 25. `ClaimVerification.exceptions` carries the nodes.
- **`pyyaml` is a declared dependency** (it was imported for config files
  without being declared).

## [0.47.0] — 2026-12-07

### Added

- **The provenance marks say what provided them.** One short, generic line,
  "Provenance marks provided by SciTeX Clew vX.Y.Z", linked to the project
  page (the package's declared Homepage, no tracking), defined once in
  `scitex_clew._claim._legend` (`attribution_text`, `legend_attribution`).
  `clew export-tex` writes it as `\clewAttributionText` / `\clewAttributionURL`
  (scitex-writer draws it as a small grey line at the foot of the box), and
  `claims.json` carries it as `legend.attribution` (`text`, `url`, `tool`,
  `version`) for a Live Paper Key. Without a known version the line ends at
  "SciTeX Clew".

## [0.46.0] — 2026-12-07

### Changed

- **One wording for the four reader statuses, owned by Clew.** The manuscript
  box and the Live Paper Key described the same colours differently (the PDF
  said an exception was "verification could not be run", which is not what
  Clew decides: an exception claim passed verification through a step the
  author declared by hand). The meanings are now defined once
  (`scitex_clew._claim._legend.STATUS_MEANINGS`), checked against what
  `clew verify` decides, and used by both outputs: `clew export-tex` writes
  them as `\clew@meaning@<status>`, and `claims.json` `legend.statuses`
  entries carry them as `meaning` (with `label` = "status — meaning", the
  field readers already show).

## [0.45.0] — 2026-12-07

### Added

- **`export_live_paper_bundle` carries the compile's citation verdicts.**
  scitex-writer now writes `manuscript.pdf-citation-verification.json` beside
  the compiled PDF (scitex-scholar's verdict per cited key, or "unchecked"
  with the reason). The bundle carries it as `citation-verification.json`,
  which scitex-live-paper reads to colour each citation; before, every
  citation in a bundle showed "not yet confirmed". Like `pdf-anchors.json`,
  it is copied only when its `pdf_sha256` is the bundled PDF's and it is a
  regular file with a `citations` map. The result reports
  `citation_verification: true|false`.

## [0.44.1] — 2026-12-07

### Fixed

- **`clew store rebase` adopts a nested checkout into the checkout that
  contains it.** A git worktree kept inside its main checkout
  (`<repo>/.worktrees/<name>`) shares the main checkout's scope, so its
  records are keyed under the worktree and every claim turned
  `SOURCE_MISSING` once the worktree was deleted. The repair,
  `clew store rebase --from <repo>/.worktrees/<name> --to <repo>`, was
  refused ("contain one another"). OLD inside NEW is now allowed: only paths
  under OLD move (OLD prefix -> NEW prefix, matched by whole path
  components); the parent's own records and sibling worktrees are untouched,
  and a second run changes nothing. NEW inside OLD is still refused (it would
  rewrite paths already in place), as is the filesystem root. The automatic
  marker check still never rebases a nested pair; when the marker names a
  directory inside the current root, its warning now gives the command.

## [0.44.0] — 2026-12-07

### Added

- **`clew export-tex` (`scitex_clew.export_manuscript_tex()`): Clew writes the
  manuscript's provenance marks itself.** Re-verifies every claim (unless
  `--no-verify`), then writes `00_shared/clew_rendered.tex` for
  scitex-writer's "Provenance marks" box: the palette, the counts
  (`\clew@total` / `\clew@verified` / `\clew@allverified`), each claim's
  value, status, colour and source, and, new, the reader's explanation
  `\clewExplainerBody` (what a mark means, and that it records provenance,
  not correctness). Until now the TeX was produced by writer code and the
  box read "Provenance wording pending from SciTeX Clew". Clew owns the data
  and the wording; Writer keeps the rendering. `render_manuscript_tex(feed)`
  renders a feed without touching the store; `build_manuscript_feed()` returns
  the unified feed `export-claims --unified` writes.
- **`clew store provision` (`scitex_clew._db._stores.provision_stores`) and
  one list of Clew's stores (`store_schemas()`).** Creates all eight stores
  (runs, file_hashes, verification_results, session_parents, environments,
  claims, citations, stamps) in one database: through
  `scitex_dev.store.provision_store_acl` on a database with the managed
  owner/writer roles (or with `--owner-role` / `--writer-role`), by opening
  each store otherwise. Idempotent; `--dry-run` lists them.

### Fixed

- **A store missing from a managed database now says what to run.** A project
  whose `claims` store had been provisioned but whose `runs` store had not
  recorded claims with no lineage: every session failed with a bare
  `StoreProvisionError: Store 'runs' needs PostgreSQL DDL` and every claim
  showed as unverified. Clew published neither the list of its stores nor a
  command to create them, so whoever provisioned a database created only the
  stores they had hit. Opening any Clew store now raises
  `ClewStoreNotProvisioned` (a `StoreProvisionError`, so existing handlers are
  unchanged) naming the store, the database without credentials, the command
  `clew store provision --dsn <migration-identity DSN>`, and the other cause
  of claims without lineage: `SCITEX_STORE_DSN` differing between the process
  that registered the claims and the one that ran the analysis.

## [0.43.0] — 2026-12-07

### Fixed

- **Recorded lineage now moves with the project directory.** Copying,
  moving or mounting a project somewhere else (or deleting the run directory
  it was recorded in, e.g. a container's work dir) left every record pointing
  at the old absolute paths: `clew verify` / `export-evidence` from the copy
  reported `SOURCE_MISSING`, and reaching it through a symlink gave
  `NO_LINEAGE`. Each checkout now keeps a project-root marker
  (`.scitex/clew/runtime/project-root.json`); when clew opens a project whose
  marker names an old root that is gone, or is a symlink/mount to the current
  one, it re-keys every run, file-hash, claim and citation record under that
  root onto the current root (hashes and statuses kept; verify re-hashes the
  files in place). Paths outside the old root stay absolute and are reported
  as external. A copy whose original still exists is left alone with a
  warning naming the command below. Nothing to change for callers.

### Added

- **`clew store list-roots` and `clew store rebase --from OLD [--to NEW]
  [--dry-run]`** (`scitex_clew.recorded_roots()`,
  `scitex_clew.rebase_store(old_root, new_root=None, dry_run=False)`): list
  the roots a project's runs were recorded at, and point the records under
  one of them at another root explicitly — for a copy beside its original, or
  a store written before the marker existed whose project already moved.

## [0.42.5] — 2026-12-06

### Changed

- **The evidence report states the software environment beside a claim's
  verdict instead of as it.** A claim whose value, hashes and lineage check
  out stayed `not_supported` (ENV_NOT_REPRODUCIBLE) in the Live Paper when
  its run imported an editable/local build or a distribution edited after
  install, although clew defines that pattern as "nothing recorded is
  false", a replay caveat. `build_evidence_report` / `build_evidence_graph`
  now verify strictly with `env_not_reproducible` at WARNING: such a claim is
  `supported`, its reason notes that the environment cannot be re-installed
  from a package index as recorded, `details` lists each finding, and the
  entry carries `environment: {reproducible_from_index: false, findings}`.
  `clew verify --strict` (the DONE gate) is unchanged.
- `verify_all_claims(..., severity_overrides=)` applies a `{pattern: severity}`
  map over the config; a pattern set there keeps its severity under `strict`.

## [0.42.4] — 2026-12-06

### Added

- **`export_live_paper_bundle` carries the compile's claim positions.** When
  scitex-writer left `manuscript.pdf-anchors.json` beside the compiled PDF
  and its `pdf_sha256` is that PDF's, the bundle gets it as
  `pdf-anchors.json`, the sidecar scitex-live-paper reads to make each
  `\vclaim` number clickable on the page. Positions of another compile, or a
  symlinked sidecar, are left out. The result reports `pdf_anchors`.

## [0.42.3] — 2026-12-06

### Added

- **`scitex_clew.export_live_paper_bundle(out_dir, *, manuscript)` and
  `clew export-live-paper --manuscript PDF --out DIR`: a compiled manuscript
  and its claims as a Live Paper bundle in one call.** Writes the directory
  scitex-live-paper renders: `manuscript.pdf` (or `.tex`), `claims.json`,
  `evidence-report.json` and `figz/<figure_id>.<ext>` for figure claims. It is
  built in a sibling directory and swapped in, so a viewer never reads half a
  bundle. `claims=False` (`--no-claims`) writes the manuscript with an empty,
  labelled claim list and touches no store, for a host without a claim store.
  A host (the SciTeX Hub) uses it to show any compiled project as a Live Paper.
  Also exposed as the MCP tool `clew_export_live_paper_bundle`.

## [0.42.2] — 2026-12-04

### Added

- **`scitex_clew.project_store(dsn, *, project_scope)`: run clew calls against
  an explicit store for a block.** For a host that owns one private store per
  project and serves many projects in one process (the SciTeX Hub editor):
  inside the `with` block every clew store (claims, runs, file hashes,
  citations, stamps, records) targets `dsn` and every record carries
  `project_scope`, whatever `SCITEX_STORE_DSN`, `SCITEX_CLEW_PROJECT` or the
  working tree say. Built on context variables, never `os.environ`, so
  concurrent blocks in different threads see only their own store (enter the
  block inside the worker thread; threads do not inherit it). `get_db()` inside
  the block returns the block's own instance, closed on exit. Outside a block
  nothing changes.
- **`scitex_clew.store_target(name)`**: the `scitex_dev.store.StoreTarget`
  clew's `name` store uses here (the block's DSN, else `host_store()`). Inert;
  `store_target("claims").describe()` names it for a log line.

## [0.42.1] — 2026-12-03

### Packaging

- **`[graph]` extra: `pip install scitex-clew[graph]`** pulls
  `figrecipe>=0.47.2`, so claim graphs are drawn (`figrecipe.diagram.render_graph`
  arrived in 0.47.0; 0.47.2 fixes fan-in arrow tails and label fit). Also
  in `[all]`, and in `[dev]` so CI runs the drawing tests instead of
  skipping them.

## [0.42.0] — 2026-12-03

### Fixed

- **Store setup can no longer hold a save indefinitely.** `get_db()` runs
  inside `stx.io.save`/`stx.io.load`. When the io hooks open the database,
  each store now opens with scitex-dev's `Store(open_timeout=)` (requires
  `scitex-dev>=0.70.1`), set to `SCITEX_CLEW_STORE_OPEN_TIMEOUT_S` (default
  10 s). `get_db(open_timeout=)` and `VerificationDB(open_timeout=)` are new;
  other callers keep scitex-dev's 60 s default. The deadline starts after
  the connection is made, so a first-run local-cluster bootstrap is not cut
  short. At the deadline the setup statement is cancelled; a backend stuck
  in fsync has its connection cut on the client side. The hook fails open (one WARNING, a provenance-gap record) and the
  circuit breaker skips the store for `SCITEX_CLEW_STORE_RETRY_SECONDS`.
  scitex-python CI (2026-12-02) held a save 60 s inside one `file_hashes`
  setup DDL statement although the 15 s `lock_timeout` was in force. A
  failed `file_hashes` open no longer leaks the `runs` connection.

### Added

- **Claim graphs as drawings, drawn by figrecipe.** clew supplies the graph
  data and its wording (kind lines, states, failure lines);
  `scitex_clew.render_graph(graph, state=..., claim_type=...)` hands them to
  `figrecipe.diagram.render_graph`, which owns layout (Graphviz `dot` when
  installed), SVG and styling, and returns a contract 1.4.0 `rendering` (SVG
  text, size, each node's box). Install figrecipe (with `render_graph`) to draw.
  Without figrecipe, `GraphRendererMissing` says to install it. `renderer=`
  injects another callable. clew carries no layout or drawing code.
- **Evidence report contract 1.4.0.** With figrecipe installed, every report
  graph (and every on-demand `evidence_graph`) carries `rendering`, so
  `clew export-evidence` writes the drawing into the bundle and Live Paper
  displays it without drawing code. `render_graphs=False` omits it;
  `graph_renderer` injects a renderer; a drawing that fails is logged and
  omitted, never failing the report.
- **`graph-render` port for Live Paper** (`clew-graph` entry point in
  `scitex.livepaper.renderers`): Live Paper asks clew to draw a graph that
  arrived without a rendering.

## [0.41.0] — 2026-12-03

### Fixed

- **A linked git worktree shares its main checkout's project scope.** The
  project id is gitignored, so `git worktree add` produced a checkout
  without one and clew minted a fresh, empty scope there: a paper built
  from a worktree saw none of its claims. A checkout whose `git rev-parse
  --git-dir` differs from `--git-common-dir` now resolves to the main
  worktree's id (minted there if it has none). A separate clone, a fork or
  a template copy still gets its own id. A worktree that already holds its
  own id keeps it, with a warning naming both ids and the `rm` that joins
  them.

### Added

- `clew.relocate_claims(old_prefix, new_prefix, project_root=...)`: point a
  project's claims at a checkout that moved. Rewrites `file_path` and
  `source_file` under the old prefix and keeps `status`, `verified_at`,
  hashes and locators; re-registering with `add_claim` would reset every
  claim to `registered`. Idempotent.

### Changed

- The vendored evidence-report schema is pinned to scitex-live-paper's
  `evidence-report` 1.3.0 master (#264).

## [0.40.0] — 2026-12-03

### Changed

- **`slice` is renamed `prune`.** The operation that cuts the provenance
  graph down to the runs and files on a path to a target is now
  `clew.prune(...)` / `clew prune ...`, and its result is a `PrunedGraph`
  (the literature calls this provenance/program slicing; Weiser 1981,
  noWorkflow). Level 1 is now `LEVEL_ON_PATH`: the old `LEVEL_PATH_PRUNED`
  read as "the pruned level of prune". Internal modules follow:
  `_chain/_slice*.py` -> `_chain/_prune.py`, `_prune_records.py`,
  `_prune_walk.py` (`build_slice` -> `build_pruned_graph`, `SliceEdge` ->
  `PrunedEdge`, `resolve_slice_target` -> `resolve_prune_target`).
  `ChainVerification` / `DAGVerification` carry the graph as `.pruned`, and
  `verify_run` takes `pruned_files=`. Docs, skills, CLI help and the
  evidence graph's summary text ("level-1 pruned graph: ...") say "pruned
  graph". `print-mermaid`'s `--target/--grouper/--no-files/--max-depth`
  are now called DAG-scoping options.

### Deprecated

- Every old name keeps working and emits a `DeprecationWarning` naming its
  replacement; none is removed before 1.0.0: `clew.slice`,
  `clew.ProvenanceSlice`, `clew slice` (hidden CLI alias, warns once per
  shell), `ChainVerification.slice` / `DAGVerification.slice`,
  `verify_run(slice_files=...)`, `LEVEL_PATH_PRUNED`, and the module
  `scitex_clew._chain._slice` (`build_slice`, `ProvenanceSlice`,
  `SliceEdge`, `resolve_slice_target`).
- JSON output keeps its old keys beside the new ones: `chain/dag --minimal
  --json` emits `"pruned"` and the deprecated `"slice"`; the graph JSON
  emits `prune_level`/`prune_counts` and the deprecated
  `slice_level`/`slice_counts`. The evidence-report contract has no field
  named after the operation and is unchanged.

## [0.39.0] — 2026-12-03

### Added

- **A figure claim names its figure in `claims.json` (schema 1.6).** A claim
  of type `figure` registered with a `source_file` (the figure file itself,
  the way a value claim points at the file holding the value) is exported
  with `figure_path` (that file, project-relative like `source_file`) and
  `figure_id` (its stem). A Live Paper bundle that copies the figure to
  `figz/<figure_id>.<ext>` now lines up with scitex-live-paper, which reads
  `figure_id` from the claim's pass-through `extras` to open the figure and
  its provenance. Additive: other claims are unchanged.

## [0.38.2] — 2026-11-29

### Fixed

- **`stx.io.save` could hang forever.** clew's io observer opens the store
  on the first save, and scitex-dev's `Store()` waited on its schema lock
  without a bound. scitex-dev 0.68.3 bounds that wait (floor raised). As a
  second line of defence, `on_io_save`/`on_io_load` now fail OPEN: when the
  store cannot be opened they record one loud failure and skip the store
  for `SCITEX_CLEW_STORE_RETRY_SECONDS` (default 300), so later saves
  return immediately instead of retrying a dead store each time.
- **A skipped save is never a silent gap.** Each save the hooks could not
  record is appended, with its content hash, to a local, store-independent
  ledger (`<clew user root>/provenance_gaps/<machine>.jsonl`, override
  `SCITEX_CLEW_GAPS_DIR`). `verify_claim` reports a claim whose source
  still has exactly that content as `unrecorded` and classifies it
  UNVERIFIED in both modes, until a later recorded save of the same path
  resolves the gap. A save must never hang, and a claim must never verify
  without its record.

## [0.38.1] — 2026-11-28

### Fixed

- **False OK in `clew bundle verify`.** Without `--project-root` the tree
  checked was the working directory (`.`), whatever the bundle's location.
  Verifying a STALE bundle committed in a linked git worktree
  (`clew bundle verify <worktree>/.scitex/clew/evidence-bundle.json`) from a
  shell sitting in the MAIN checkout hashed the main checkout's files — the
  old outputs the stale bundle pinned — and printed `[OK] 69/69 match`, while a
  fresh clone of the same commit correctly failed. The tree is now the
  bundle's own project (`<root>/.scitex/clew/<file>` → `<root>`, else the git
  work tree holding the file via `rev-parse --show-toplevel`, never the git
  common dir), which must agree with the working directory's project; when
  they differ the command exits 2 (`ambiguous project root`, naming both trees)
  instead of picking one. `clew bundle rerun` had the same default and gets the
  same rule; `clew bundle export` now defaults to the working directory's
  project (git top level, not a subdirectory) and refuses an `--out` inside a
  different project. Every bundle verb prints `project root: <path> (<rule>)`;
  `verify --json` adds `project_root_source` and `bundle_home`.
  `verify_bundle(path, project_root=None)` resolves the same way
  (new `resolve_bundle_root`, `bundle_home`, `ProjectRootAmbiguous`).

## [0.38.0] — 2026-11-28

### Added

- `scitex_clew.tenant`, the public surface a Cloud host uses to give a
  project its private Clew store without re-typing Clew internals:
  `tenant_schemas()` (the five stores the hosted app's worker checks; the
  worker now reads this tuple), `provision_tenant(migration_target,
  tenant_dsn, scope, owner_role=...)` (creates them through a separate
  administration connection; idempotent, a repeat call creates nothing and a
  store that fails the worker's catalogue check raises
  `TenantProvisionError`), and `project_scope_for(root)` (the project's
  persisted `.scitex/clew/project-id`, minted once if absent, so records
  written later by runs inside the project share the host's scope). Creating
  the tenant login stays the host's job.

## [0.37.4] — 2026-11-27

### Fixed

- `clew records import` into a store provisioned for only some clew stores
  (a Hub tenant has the five its Clew app reads) failed mid-import with
  `permission denied for schema` when it opened a store whose tables did not
  exist (e.g. `citations`): `Store()` tried `CREATE TABLE` as the tenant
  login. Import now preflights the catalogue read-only before writing
  anything: a table with no rows is skipped without a connection; a missing
  table the login may not create refuses the WHOLE import, naming every such
  table and its row count, unless omitted on purpose with the new
  `--skip-table NAME` (repeatable); `--dry-run` never issues DDL. The report
  gains `skipped` (`{table: {rows, reason}}`). Tested against a tenant
  provisioned with exactly the Hub's five stores.

## [0.37.3] — 2026-11-27

### Changed

- The evidence report (`clew export-evidence`, the live-paper `evidence`
  port) speaks contract `scitex-live-paper.evidence-report` **1.3.0** and
  names no build-host path, since Live Paper readers see it. It omits the
  deprecated `project_root`, adds `project_name` (the root's basename), and
  rewrites each absolute in-project path inside `details`, `reason`,
  `graph_error` and a node's `failure.detail` to project-relative
  (`source changed: data/a.json`) with the same rule as the path fields
  (`portable_text`, a shared helper in `_exchange._relpaths`). Paths
  outside the root stay absolute, and `location` / `source` then carry
  `external: true`. The vendored schema is now
  `evidence-report.schema.1.3.0.json` (1.2.0 removed). A consumer that read
  `report["project_root"]` must take the root from its own input instead.
  Known limitation: a path inside `details`/`reason` is matched as a
  whitespace-free token, so an in-project path with a space AFTER the
  project root is only partly rewritten.

## [0.37.2] — 2026-11-27

### Added

- `clew records export --out FILE.json` / `clew records import FILE.json
  [--project-scope S] [--rebase SRC_ROOT=DST_ROOT]... [--dry-run]`: move a
  project's records between stores through a file, so the target never
  connects to the source. The document (`scitex-clew.project-records`
  1.0.0) carries every row of the project scope from all eight clew stores
  plus a SHA-256 of its canonical payload; import refuses a mismatching
  checksum or schema, rewrites the project scope, is idempotent (identical
  rows skipped, differing rows replaced, write-once conflicts refused before
  any write), rebases recorded paths to the target checkout (reporting
  external ones), and issues DML only — tested as a `provision_tenant_store`
  tenant login read back by the Hub Clew app's worker, and as a
  `provision_store_acl` DML-only login. Skill page
  `09_moving-records-between-stores.md`.

### Changed

- `clew export-claims` (`claims.json` schema `1.5`) and `--unified`
  (`1.7-unified`) name in-project files relative to the project root
  (`data/x/summary.json`, `.scitex/writer/01_manuscript/contents/abstract.tex`)
  instead of the build machine's absolute paths; a path outside the root
  stays absolute and is flagged `<field>_external: true`. A top-level
  `paths` block states the convention. Applies to `file_path`,
  `source_file`, the unified feed's `link` and a citation's
  `manuscript_file`; the store is unchanged. `clew export-evidence` uses the
  same rule (lexical before resolved, so an in-project symlink keeps its
  in-project name), marks every out-of-root graph file node `external`, and
  makes the `location.label` fallback project-relative — all within the
  evidence-report 1.2.0 contract, which already allows both forms.
- Subprocess coverage is now configured declaratively via `patch =
    ["subprocess"]` in `[tool.coverage.run]`; `tests/conftest.py` no longer
    writes a `.pth` shim into site-packages or overwrites `COVERAGE_PROCESS_START`
    / `COVERAGE_FILE`.

### Fixed

- The dataset provenance provider (contract `scitex-dataset.provenance-readers`)
  now speaks 1.1.0: `readers(project_root, paths, *, store=None)`. With the
  host's `store` routing (the `scitex_sdk.host.StoreAccess` fields) it reads the
  project's OWN tenant store through the isolated GUI worker (new
  `dataset_readers` operation) instead of the process's ambient store. A Hub
  project's "used by scripts" was empty for that reason: the Dataset app read
  the cards store while the project's runs live in its tenant store. Without
  `store` the behaviour is unchanged. `records_from_db` is the shared query.
- `clew slice` names each run's executable: the run line now reads
  `run <session_id>  script: <path> (sha256 <12 hex>)` (project-relative
  inside the run's project root, absolute otherwise; `script: not recorded`
  when absent), so the text view shows the input -> executable -> output
  triplet. `ProvenanceSlice.scripts` and a `"scripts"` key in `--json`
  (`{sid: {path, hash, project_root}}`) carry it. The script is a run
  attribute, not a node: slice counts are unchanged.

## [0.37.1] — 2026-11-27

### Fixed

- A fresh PyPI install records provenance and runs `clew verify` with no
  store configuration: require scitex-dev >= 0.67.0, whose `host_store()`
  resolves an unset `SCITEX_STORE_DSN` to a per-user local PostgreSQL store
  instead of a private fleet host (scitex-dev#1111). Docs and skills describe
  the new resolution, and `tests/integration/test_zero_config_local_store.py`
  runs a `@session` script, a claim and `clew verify --strict` in a clean
  environment.

## [0.37.0] — 2026-11-26

### Added

- Dataset provenance provider for scitex-dataset's provider-neutral contract
  (`scitex-dataset.provenance-readers` 1.0.0; entry point
  `scitex.dataset.provenance` → `scitex_clew._dataset_readers:ReadersEntry`,
  schema vendored): for each project-relative dataset path, the scripts clew
  recorded as reading it (run id, start time, status). Read-only: a project
  clew never scoped is answered without opening the store, so no project id
  is minted into a project the caller may only read.

## [0.36.4] — 2026-11-22

- Report the recorded in-project script path and hash on claim graph process nodes.

## [0.36.3] — 2026-11-20

### Fixed

- Declare project scope support to the Hub's app-aware project provider so
  opening a selected project renders its graphs and enables its project picker.

## [0.36.2] — 2026-11-20

### Fixed

- Pin each GUI picker to the project displayed by its tab, including scoped
  hosts with a different global selection. API and file-preview reads no longer
  change the host's remembered navigation project.

- Preserve the Cloud renderer's sanitized, resource-free SVG and literal error
  text in the leaf GUI, including standalone mounts. Rebuild the packaged
  JavaScript from a DOMPurify-pinned frontend lockfile, retaining node clicks,
  status colors and project-bound file URLs. GUI dependencies now require the
  SDK[gui] 0.3.25 and Dev 0.66.0 tenant capability.

## [0.36.1] — 2026-11-20

### Fixed

- **A store failure in the io hooks is no longer silent.** `on_io_save` /
  `on_io_load` logged every store failure (unreachable host,
  `StoreProvisionError` under managed roles, a lost connection) at DEBUG, so
  a run whose outputs were never recorded looked complete. Each failure is now
  a WARNING naming the file and the reason, appended to `HOOK_FAILURES`, and
  attached to the active run's `metadata["hook_failures"]` — the session
  hooks' policy. One warning per distinct reason per session.

## [0.36.0] — 2026-11-19

Minor release: the evidence exchange format (`clew bundle`).

### Added

- **Evidence bundle: a portable, signed, versioned exchange format.** Runs
  and claims live in the host store, which a journal, reviewer or remote CI
  cannot reach. `clew bundle export` writes them to
  `<root>/.scitex/clew/evidence-bundle.json` (schema
  `scitex-clew.evidence-bundle` 1.0.0) to commit with the code; a third
  party then checks it from a checkout alone:
  - `clew bundle keygen --out KEY` — an Ed25519 private key file (0600);
  - `clew bundle export [--project-root] [--out] [--sign-key KEY] [--all-runs]`
    — runs (repo-relative script/argv/cwd, input/output sha256, external
    inputs named without host paths), parent→child edges, and claims with
    the evidence-provider state, reason, minimal graph, producing runs and
    `precision` (clew's own claim-check tolerance: declared, else implied
    by the written value);
  - `clew bundle verify PATH --json` — schema, signature (`signed: false`
    when absent; `--expect-key-id` pins a key) and every recorded file hash
    against the project tree; missing files are findings, not crashes;
  - `clew bundle rerun PATH --json` — STORE-FREE re-execution in a temporary
    copy (topological order, explicit child env with capture off and no
    reachable store), comparing outputs and recomputing each claim with its
    precision; emits `scitex-clew.rerun-report` 1.1.0. `--work-dir DIR`
    replays into DIR and keeps it, and the report gives `work_dir`, each
    run's `run_dir` and each output's `resolved_path`, so a verifier outside
    the sandbox can hash the replayed files. It executes project
    code and adds no sandbox: run it in an isolated container.
  Both JSON Schemas (draft 2020-12, `$id`
  `.../evidence-bundle/1.0.0`, `.../rerun-report/1.1.0`; the 1.0.0 rerun
  schema stays shipped)
  ship in the wheel under `scitex_clew/_exchange/`. Signing is pluggable
  (`Signer` / `Verifier`, `register_verifier`). New optional extra
  `scitex-clew[sign]` (cryptography + jsonschema); clew core stays
  stdlib-only and fails loudly with the install hint when it is missing.

## [0.35.0] — 2026-11-19

Minor release: claim text that states a bound is now checked correctly, the
project-scope resolver is public, and the evidence provider implements
contract `scitex-live-paper.evidence-report` **1.2.0**.

### Added

- **Evidence report `source.value` (contract 1.2.0, backwards compatible).**
  Each claim's `source` block now carries the value the source holds at
  the claim's declared locator: a scalar for a `"."` locator, else
  `{field: value}`. A VALUE_MISMATCH or HASH_MISMATCH claim therefore
  shows the value it differs from. The key is omitted when the claim has
  no locator, or when nothing could be read there. Clew's details give the
  reason. The vendored schema is now `evidence-report.schema.1.2.0.json`,
  copied verbatim from scitex-live-paper 0.5.0.

- **`scitex_clew.project_root_info(start=None)` and
  `scitex_clew.project_root(root)` are public.** A tool that works on a
  directory inside a research project, such as scitex-writer's manuscript
  workspace at `<project>/.scitex/writer`, can ask which project clew would
  scope to from that directory. It gets the same answer a `chdir` there
  would give (session root, env, git, marker), and can then pass it as
  `project_root=` without changing the process working directory.

### Fixed

- The default runtime export (`.scitex/clew/runtime/claims.json`) now
  writes a `*` `.gitignore` into `runtime/` (ecosystem rule PS-234), so that
  regenerable state is never committed, whatever the project's own ignore
  rules say. An existing `.gitignore` there is left alone, and an export to
  an explicit path writes none.
- **A bound is not a point value.** In claim text, a number written after
  a relation (`<`, `>`, `≤`, `≥`, `<=`, `>=`, or LaTeX `\lt`, `\le`,
  `\leq`, `\leqslant` and the matching `g` forms) is now read as a bound.
  A value agrees with a bound when it satisfies it, so `p < 0.001` agrees
  with 0.0002 and disagrees with 0.003 or 0.001. Before this, the text was
  compared as if it said p = 0.001: every correctly reported small p-value
  was a `VALUE_MISMATCH`, while a source holding exactly 0.001 was accepted.
  This affects the text-vs-value check, located-value checks against display
  text, and locator-free search. Search no longer looks for a bound as if it
  were a point value; it records a note, and the claim stays unchecked
  unless it states other numbers.

## [0.34.1] — 2026-11-19

Patch release: capture precision.

### Fixed

- **Claim verification inside a session no longer adds upstream inputs.**
  A script that ends with a validity gate (`add_claim` / `verify_claim` /
  `verify_all_claims` inside its `@stx.session`) made clew re-hash every
  file of the claim's upstream chain, and the open-capture recorded those
  re-hashes as inputs of the verifying session. A non-code upstream file
  (another script's raw data) became an invented edge that chained the
  verifying session to its whole upstream closure. Any open made from
  clew's own code is now clew's read, not the run's
  (`scitex_clew._capture._frames`), alongside the existing `scitex_io.save`
  self-check rule. Files the run's own code opens are recorded as before.
- Documented (no behaviour change): a file a session writes and then reads
  back stays an output only, with no self-edge; a second session in the
  same process records the project modules it uses; a script read as data
  and compiled (`ast.parse`) is an input.

## [0.34.0] — 2026-11-19

Minor release: the evidence provider implements contract
`scitex-live-paper.evidence-report` **1.1.0** (vendored schema
`evidence-report.schema.1.1.0.json`). Store and verification are unchanged.

### Added

- **Where the evidence broke.** Each claim's evidence graph marks the
  nodes clew's own verification failed on, as `failure: {kind, detail}`:
  SOURCE_MISSING -> source `missing`; HASH_MISMATCH -> source `changed`;
  VALUE_MISMATCH -> source `mismatched` (`<src> in source vs <stated>
  stated`), or the claim node when its text contradicts its value;
  STALE_LINEAGE / EXTERNAL_MISSING -> every file the re-verified minimal
  chain reports MISMATCH (`changed`) or MISSING (`missing`), and a run
  whose execution failed (`failed`). On-demand graphs
  (`evidence_graph`) carry the same marks as the report.

## [0.33.0] — 2026-11-19

Minor release: a new public integration surface and nothing else. clew
becomes an evidence provider for scitex-live-paper (entry point, adapter and
CLI verb). Store, verification and existing commands are unchanged.

### Added
- **Evidence provider for scitex-live-paper** (`scitex_clew._evidence_provider`),
  implementing live-paper's provider-neutral contract
  `scitex-live-paper.evidence-report` **1.0.0**. Neither package imports the
  other. The schema is vendored version-pinned
  (`evidence-report.schema.1.0.0.json`) and clew's tests validate the report
  against it.
  - Entry point `[project.entry-points."scitex.livepaper.renderers"] clew =
    "scitex_clew._evidence_provider:EvidenceEntry"` (`port = "evidence"`,
    `name = "clew"`). The adapter implements `evidence_report(project_root,
    claim_ids, options)` and `evidence_graph(project_root, claim_id, options)`.
  - Per registered claim, the report holds:
    - the `verify_all_claims(strict=True)` outcome, scoped to `project_root`
      and mapped to `supported` / `not_supported` / `not_checkable` /
      `no_evidence_graph`, with a plain reason and `provider_status {name,
      code}`;
    - the claim record (location, stated text and value, source file and
      locator), with paths relative to the project;
    - its level-1 slice as an evidence graph (process, input and output
      nodes, plus a claim node with `supports` edges).
  - An unknown outcome is never reported as supported.
  - New CLI verb `clew export-evidence --out report.json` writes the same
    report for out-of-process use.
  - Skill leaf `07_evidence-provider.md`.
  - `jsonschema` added to the `dev` extra (test-only).

## [0.32.0] — 2026-11-19

Minor release: the store gains a table set (`environments`) and the run-row
format changes (a run's package provenance becomes a reference). Additive
for existing stores — nothing is migrated or rewritten, and rows written by
older versions read unchanged. A clew older than 0.32.0 reading a run row
written by 0.32.0 sees its package provenance as not recorded (never as
"all fine"), hence minor, not patch.

### Changed
- **Package provenance is stored once per environment.** scitex-session
  (>= 0.5.0) hands each run's metadata a `package_provenance` mapping (install
  source, wheel fingerprint, edited files per imported distribution). It is
  the same for every run in one environment, yet it was repeated in every
  run row and in every oplog entry that wrote the metadata (the opening put
  and each `merge_run_metadata`). It now goes to the `environments` store:
  one row per distinct set per project, keyed by the SHA-256 of its
  canonical JSON (sorted keys, no whitespace, UTF-8 — scitex-session 0.6.0's
  scheme, so the key equals the session's
  `.scitex/session/environments/<sha256>.json` name for the same set). The
  run row holds `package_provenance_ref: {format, sha256, distributions}`.
  - Reads resolve it: `get_run` / `list_runs` put the hash-checked set back
    as `package_provenance`, so slices, `run_environment` and the
    `ENV_NOT_REPRODUCIBLE` check read what they always read.
  - A set already in the store is not rewritten (one row, one oplog entry).
  - If the environment row cannot be written, the set stays inline and
    `package_provenance_store_error` says why.
  - An unresolvable reference (missing row, content not matching its hash)
    reads as provenance NOT recorded, with `package_provenance_unresolved`
    naming the reason, and a warning — never silently as reproducible.
  - Measured with real scitex-session 0.6.0 records of a 54-distribution
    stack (12.3 KB of provenance JSON), 21 vs 1 sessions on private
    PostgreSQL: per extra session, run metadata in rows + oplog 49.1 KB →
    10.1 KB, total relation size ~50.0 KB → ~18.4 KB. One-time cost per
    environment: an 11.6 KB row (+ 13.1 KB oplog).

### Added
- `VerificationDB.store_environment(provenance)` → reference,
  `VerificationDB.get_environment(sha256)` → set (hash-checked).

## [0.31.0] — 2026-11-18

Minor release (new public API `recover_journals`, CLI
`recover-journals`, run statuses `killed` / `incomplete`, three env vars).
Fixes a 0.30.0 regression: a run killed before it closed lost its record.
0.30.0 queued a session's rows in memory and wrote them at close. A process
killed outright (`SIGKILL`, the OOM killer, a container or agent-harness
timeout, a dead kernel) never reached that write, so every row it had
recorded was lost and the run stayed `running`. Agent harnesses kill runs on
timeouts all the time.

### Added
- **Per-session recording journal** (`scitex_clew._journal`). Each queued
  row is also appended, as it is queued, to
  `$SCITEX_CLEW_JOURNAL_DIR` (default `~/.scitex/clew/journal`)
  `/<host>/<session>.<pid>.jsonl` (mode 0600). Each append is one `os.write`
  of one JSON line, with no `fsync`: the bytes are in the page cache and
  survive the process's death. Files the `open()` capture hashed at open
  (inputs, executed code) and files opened for writing are journaled too.
  When the OUTERMOST store transaction that wrote rows commits, a `flushed`
  marker is appended. A closed session deletes its journal. The owner holds
  an `flock` on the file, and the kernel releases it whatever kills the
  process. The header stores a SHA-256 fingerprint of the store DSN, never
  the DSN itself.
- **Recovery** (`scitex_clew.recover_journals()`,
  `clew recover-journals [--dry-run]`). It also runs quietly at every session
  start and every `clew` command. For each journal on this machine whose
  owner is dead and whose store fingerprint matches, it:
  - writes the rows queued after the last marker;
  - records the captured inputs a close would have recorded (first record
    wins);
  - re-binds every input to its producer;
  - closes a still-`running` run as **`killed`**, with `finished_at` set to
    the journal's last write and `metadata["clew_recovery"]` attached;
  - deletes the journal.

  Replay is idempotent (upserts on the row identity). It skips journals of
  live processes and journals written for other stores.
- **SIGTERM / SIGHUP handling.** Where the handler is the default and the
  code runs on the main thread, clew records the signal and replays the
  session's own journal, which closes the run as `killed` with
  `exit_code = -signum`. It then restores the default action and re-sends
  the signal, so the process still dies of it. If the signal interrupted a
  store write, the handler writes nothing and the next start replays the
  journal instead.
- **Time-bounded flush.** `SCITEX_CLEW_FLUSH_SECONDS` (default 30) is the
  longest the oldest queued row waits before a later recording writes the
  queue. This keeps a long run's rows visible to other processes.
- `VerificationDB(project=...)` pins the project scope, for replaying another
  project's journal.
- Env vars `SCITEX_CLEW_JOURNAL` (`0` turns the journal and the signal
  handlers off), `SCITEX_CLEW_JOURNAL_DIR`, `SCITEX_CLEW_FLUSH_SECONDS`.

### Changed
- An interpreter that exits with a session still open (the script returned
  without closing it, `sys.exit`, an uncaught `KeyboardInterrupt`) now
  records the capture and closes the run as **`incomplete`**. Before, it
  flushed the rows and left the run `running` forever.
- `killed` and `incomplete` join `failed` / `error` as failed run statuses
  for `verify`: such a run's files are not evidence.

### Not recorded for a killed run
- The bytes of files the run only opened for writing are not recorded. A
  clean close hashes them, but a killed run's output may be partial. They
  are listed in `clew_recovery.unhashed_writes`. Outputs recorded through
  `stx.io.save` / `record_output` are hashed when saved, so they are kept.
- Modules first imported after the session started, and symlink metadata.

### Measured (`bench_e5_cost.py`, private local Postgres, 2 interleaved rounds; 0.30.0 -> this)
- A journal append costs 6.8 µs per row (20k rows, in-process). That is
  about 0.4% of the ~1.6-2 ms a recorded input costs.
- One fresh process reading 1000 inputs, with hooks on minus no hooks:
  1.72 / 2.14 ms per input before, 2.08 / 1.81 ms per input after. The
  difference is within this shared host's run-to-run noise.
- N1000-K10 (11 sessions, 1010 inputs), recording CPU: 1.44 / 1.37 s
  before, 1.48 / 1.75 s after. Wall time: 2.89 / 3.08 s before, 3.36 /
  2.79 s after.

## [0.30.0] — 2026-11-18

Performance release driven by the paper's E5 cost measurement: `clew verify`
is now linear in the claim's slice and independent of the rest of the
project, and recording no longer pays a durable commit per file. Nothing
recorded changes — same rows, roles, hashes and lineage (asserted by
`tests/scitex_clew/test__tracker_batch.py`). Measured with the new
`tests/develop/bench_e5_cost.py` (real stx.io + session hooks + Postgres).

### Added
- **`SCITEX_CLEW_CAPTURE=0` — whole-capture off switch.** The
  `@stx.session` / `stx.io` hooks then open no run, record no file, install
  no audit hook and never connect to the store; one WARNING per process says
  recording is off. Explicit calls (`clew.session()`, `record_input`,
  `add_claim`, `verify`) still run. A no-recording baseline no longer needs a
  stub. Documented in README ("Turning Recording Off") and the
  `20_env-vars` / `16_unconscious-capture` skill leaves.
- `tests/develop/bench_e5_cost.py`: recording overhead (cold one-session
  processes: hooks on / no hooks / switch off) and per-claim verify cost on
  E5-shaped synthetic projects, with unrelated bulk in the same project and
  in a second project.

### Changed
- **verify reads each run once, in SQL.** Per-session reads
  (`get_file_hashes`, `get_frozen_files`, `get_external_files`,
  `get_file_records`) were each a scan of the WHOLE `file_hashes` table
  decoded in Python, and a verify made about eight of them per run of the
  slice — cost grew as (slice runs) x (project rows): 21 s for a
  101-run / 1101-file slice. They are now views over ONE SQL-filtered query
  per session (`session_file_records`), and a verify pass shares a read
  cache (`_chain/_pass_cache.PassRecords`: session rows, run rows, producer
  lookups) across the slice walk, every per-run check and every claim of the
  pass. Lookups by path / hash / parent (`find_session_by_file`,
  `find_sessions_by_files`, `find_sessions_by_hash`, `hosts_for_hash`,
  `get_children`, `get_parents`, `get_verification_history`, `list_runs`)
  filter (and page) in SQL too.
- **A project's reads no longer decode other projects' rows.**
  `ProjectScopedStore.rows()` filtered the project scope client-side, so
  every whole-project read decoded every project on the host; the scope is
  now a SQL predicate.
- **A verify pass opens the claims store once**, not three times per claim
  (~0.1 s each).
- **Recording batches its writes.** A session's file rows are queued and
  written in ONE transaction (`_db/_deferred.py`) at close, when the queue
  reaches 500 rows, when anything in the process reads the store
  (read-your-writes), at store close and at interpreter exit — instead of
  one durable commit (~4 ms of disk wait) per recorded file. Inputs' producer
  binding happens at flush in one lookup, with the lineage resolver's rule
  (newest producer of those bytes recorded no later than the input), which
  picks the producer a load-time lookup would have; `tracker.parent_session`
  reads through the queue. Rows carry the time they were recorded, not
  flushed. A process killed outright (`SIGKILL`) before close loses its
  queued rows; such a run never closed and stays `running`.
- **A file stx.io loads is hashed once.** The `open()` audit capture hashes
  the bytes at open; the load hook now reuses that hash when the file's
  `(size, mtime_ns, inode)` is unchanged, instead of reading it again.
- The verification-results and session-parent stores are opened on first
  use (a recording session rarely needs them); their target and project
  scope are still fixed when the database handle is created.

### Measured (`bench_e5_cost.py`, local Postgres; before -> after)
- `verify --strict` (in-process) of the claim on a 101-run / 1101-file
  slice: 21.1-23.4 s -> 0.34 s; 11-run / 1011-file slice: 2.09 s -> 0.23 s;
  a 1-run claim: 0.26 s -> 0.15 s.
- Same 11-run / 110-file slice with 40 unrelated runs (2000 rows) in the
  project and a second project in the store: 9.21 s -> 0.10 s (0.06 s
  without the bulk — the project's size no longer matters).
- One session reading 1000 inputs (whole fresh process): 5.61 s -> 2.02 s
  (0.41 s with no hooks; 0.38 s with `SCITEX_CLEW_CAPTURE=0`): ~5.2 ms ->
  ~1.6 ms per recorded input. The rest is `Store.put`'s per-row statements in
  scitex-dev (no bulk put yet). 101 sessions x 11 inputs in one process: CPU
  6.1-6.8 s -> 5.1 s (wall is dominated by disk waits on a shared host and
  varied 22-55 s before / 8-35 s after).

## [0.29.0] — 2026-11-18

Minor release: claim values are checked, not only their source files, plus
two slice/notebook fixes found by the paper's E2/E3 instruments. New exit
code **24 `VALUE_UNCHECKED`** (warning by default, error under `--strict`):
a value claim without `source_keys` that a search of its source cannot
justify. A claim text that disagrees with its registered `value` is now
`VALUE_MISMATCH` (21). Claims whose stated numbers are absent from their
sources may newly warn (default) or fail (`--strict`).

### Fixed
- **Slice no longer chains same-bytes reruns through a read-back.** When a
  run read a file `F` at hash `h` and rewrote `F` with the same `h` (a script
  run twice that reads its own previous output), the second run's input edge
  pulled the first run into the level-1/2 slice, so it held two producers of
  `h` where one suffices (paper E2 minimality run). A demanded output is now
  credited to its ORIGINATING producer: the slice follows such read-back
  rewrites back to the run that first produced `h` (whose `F` input had
  different bytes, or none), which is sufficient whatever the later
  rewriters did internally. Applies to `clew slice` levels 1-2,
  `chain/dag --minimal` and claim verification; a real chain (`F@h1 ->
  F@h2`), a rewriter kept for ANOTHER output (it keeps its `F` input and that
  input's producer), the level-0 closure and full-chain verification are
  unchanged. New `scitex_clew._chain._readback`; the level-1/2 walk moved to
  `_chain/_slice_walk.py`.
- **The claim text is checked against the registered value.** A claim that
  registered both a display string (`claim_value`, what the manuscript shows)
  and a structured `value` was verified on `value` alone, so a manuscript
  number that drifted from its registration passed (`claim_value="1.375"`,
  `value=0.25`, source 0.25 -> OK; the paper's planted-fault run caught 0/27).
  Every numeric leaf of `value` must now be written in the text, within the
  declared tolerance or the text's own precision; otherwise `VALUE_MISMATCH`
  (21). The parser reads `%`/`\%` (as a percent or a proportion), `1.2e-3`,
  `1.2 × 10^-3` / `\times 10^{-3}`, `10⁻³`, thousands separators, unicode
  minus, and treats a number after `±`/`\pm` as an uncertainty. The same
  parser lets a text-only claim such as `"p = 0.003"` or `"45.3%"` compare
  against its located source value (it used to be an exact string match).
- **A value claim without a locator is never verified silently.** With no
  `source_keys`, verify compared nothing and `--strict` passed on the source
  file's hash alone. A claim that states a value (a `value`, or a number in a
  `value`/`statistic` claim's text) is now searched for in its structured
  source (JSON/YAML leaves, CSV/TSV cells, `.npy` elements up to 100k). A
  match at exactly one location justifies it and is reported with that
  location; no match, several matches, or an unsearchable source leave it
  **`VALUE_UNCHECKED` (new exit 24)**: a warning by default, an error under
  `--strict` (the posture of `NO_LINEAGE`: absent evidence, not a
  contradiction — clew cannot prove a value wrong without a locator). The
  claim's status is `suspect`, not `verified`. (23 is
  `ENV_NOT_REPRODUCIBLE`, 0.28.0.)
- **A notebook run records its notebook in ONE role, as a `.py` run records
  its script.** An in-cell `@session` recorded the `.ipynb` as the run's
  `script` AND as an `input` row, filing the run's own code as data it read
  (the paper's E1 capture precision on notebook probes was 0.80 for that
  extra row alone); a `%run script.py` session likewise recorded the script
  as both `script` and `input`. Now the run's script — notebook or `.py` — is
  `script` only; a `%run` session's driving notebook (code the run did not
  start from) stays an `input` row (identity = code cells). Editing a code
  cell still stales the run (`STALE_LINEAGE`, 18) through the script check
  (`script_hash` is the `ipynb-code-v1:` code identity), and `clew slice`
  still lists the code a notebook run's recipe executes among its `files`.
  Rows recorded by 0.26.0–0.27.0 keep their extra input row.
- **`clew execute-notebook` (and `clew rerun` of a notebook run) no longer
  fails intermittently with `ZMQError: Address already in use`** when kernels
  start concurrently. jupyter_client's tcp transport picks the kernel's five
  ports in the launching process (bind to port 0, read, close) and the kernel
  binds them later in its own process; in between another starting kernel can
  be handed the same port (`LocalPortCache` only deduplicates within one
  process). The kernel now talks over Unix-domain (`ipc`) sockets in a fresh
  private directory per execution, so no two kernels can share an address
  (tcp is kept on Windows, which has no `ipc` kernels). The directory is made
  under the temp dir when the socket paths fit the OS limit (`sun_path`, 107
  bytes on Linux), else under `/tmp`, so a deep `$TMPDIR` (a CI work tree)
  still works. The notebook tests that
  launch kernels through `nbconvert` use the same transport.

## [0.28.0] — 2026-11-18

Minor release: non-reproducible environment requirements are flagged
(PR #204, exit code 23 `ENV_NOT_REPRODUCIBLE`; warning by default, error
under `--strict`). Reads scitex-session >= 0.5.0 `package_provenance`.

### Added

- **Non-reproducible environment requirements are flagged** (exit code
  `23 ENV_NOT_REPRODUCIBLE`). A run's record said `name==version` for a
  dependency the agent had patched and rebuilt locally; it looked identical
  to the index release, and a replay with the index release failed. With
  scitex-session >= 0.5.0 each run records `package_provenance` (PEP 610
  install source, a content fingerprint of the installed wheel, installed
  files edited since installation). Slices carry it
  (`requirements()["provenance"]`, `runs_without_provenance` for older
  records) and `ProvenanceSlice.environment_findings()` /
  `clew slice` / `clew verify` report each requirement that is not
  reproducible from the record:
  - `not_from_index` — installed from a local dir, local archive, editable
    source, VCS or remote archive;
  - `edited_after_install` — an index install whose files were edited,
    overwritten or deleted after installation;
  - `content_differs` — the same version installed here has another
    fingerprint (the E2 case: patched rebuild recorded, index release here);
  - `edited_here` — the same build installed here, edited after install.
  **Severity: warning by default, error under `--strict`.** Default `verify`
  answers "do the recorded hashes and lineage still hold here?" — a locally
  built dependency does not make any recorded hash false, so it is surfaced
  (`warnings`, per-claim `environment`) without failing. `--strict` is the
  reproducibility contract, so there it fails with exit 23 — unless the
  project sets `verify.severity.env_not_reproducible` explicitly (e.g. it
  accepts an editable sibling checkout as policy). It ranks just above
  `NO_LINEAGE`: every integrity / lineage failure outranks it. Version drift
  (another version, or not installed here) is not this finding.

## [0.27.0] — 2026-11-18

Minor release: temp-dir files that pre-existed the process are recorded as
external inputs (PR #203). Runs that read hand-staged temp state now verify
as `EXTERNAL_MISSING` (22) when it is gone instead of passing silently.

### Changed
- **Temp-dir files that pre-existed the process are external inputs.** The
  external-input boundary used to drop the temp dir wholesale, so a scratch
  dir (or symlink) a shell command staged under `/tmp` before a run, and that
  the run then read, left no trace: the minimal DAG looked complete and every
  replay failed (found in the paper's E2 replay of agent-written projects).
  The rule is now by ORIGIN, not by name: under a temp root (`$TMPDIR`,
  `/tmp`, `/var/tmp`) a regular file is recorded — hashed, listed as
  required-but-not-bundled, `EXTERNAL_MISSING` (22) when gone — iff its
  `max(mtime, ctime)` predates the process's start (`/proc/self/stat`;
  elsewhere clew's import time, erring towards recording). Files the run, its
  children, or the same process earlier made (scratch round-trips,
  matplotlib's fallback config dir, a Jupyter kernel's cell/runtime files)
  stay unrecorded. `metadata["capture"]["external"]["temp"]` records the
  roots and threshold. `SCITEX_CLEW_EXTERNAL_EXCLUDE=$TMPDIR` restores the old
  behaviour; an INCLUDE prefix under temp records everything there.

### Added
- **Pre-existing temp-dir symlinks are part of the record.** A symlink under
  a temp root that the run went through and that pre-existed the process is
  recorded in `metadata["links"]` with `"external": true` (its `recreate` is
  the absolute location it named). `verify` reports it gone as a missing
  external input (`EXTERNAL_MISSING`), not a stale lineage; slices list it in
  `required_links()`.

### Fixed
- The test suite's subprocess-coverage `.pth` shim no longer prints a
  traceback in every child interpreter when `coverage` is not installed.

## [0.26.0] — 2026-11-18

Minor release: notebook-produced claims (#199, PR #200). New slice field
(`reruns`), a new stored-hash scheme for notebook code inputs
(`ipynb-code-v1:`), and a new command (`clew execute-notebook`); existing rows
and behaviour unchanged. Pairs with scitex-session >= 0.4.0.

Notebook-produced claims (#199). Pairs with scitex-session >= 0.4.0, which
records a Jupyter kernel's notebook as `entry = {"kind": "notebook", "path",
"invocation", "code_sha256", ...}` (scitex-ai/scitex-session#77).

### Added
- **The notebook is a code input of the run.** For an in-cell `@session` (the
  notebook is the run's `script_path`) and a `%run script.py` session alike,
  the `.ipynb` is recorded as an `input` row, so `clew slice` lists it and
  `clew verify` flags an edited notebook. A `%run` script is also recorded as
  an input row (byte hash): code the notebook ran.
- **Notebook identity = its code cells** (`ipynb-code-v1:<sha256>`, the digest
  scitex-session records as `code_sha256`; shared conformance vector).
  Executing the notebook again or saving new outputs / execution counts /
  metadata does not stale its runs; editing a code cell does. The scheme
  travels with the stored value: every verifier re-hashes through
  `hash_like(path, recorded)` (bytes unless the recorded value carries the
  prefix), so an `.ipynb` recorded as data keeps its byte hash.
  `hash_code(path)` gives a run script's identity.
- **Explicit re-execution recipe** in slices: `to_dict()["reruns"][sid] =
  {"kind": "notebook", "path", "cwd", "python", "argv", "command", "env",
  "invocation", "script", "caveat"}` — run the notebook headless, top to
  bottom, from the recorded cwd; never a replay of the kernel's argv.
- **`clew execute-notebook NB [--cwd DIR]`** (`python -m scitex_clew execute-notebook`)
  executes a notebook headless with nbclient (kernel cwd = DIR, notebook file
  untouched, `$SCITEX_NOTEBOOK_PATH` set for the kernel). nbclient /
  nbformat / ipykernel are optional: without them it exits 3 and says what to
  install. clew still imports nothing beyond its own dependencies.
- **`clew rerun` of an in-cell notebook run** executes a sandbox copy of the
  notebook (kernel in the recorded cwd) and compares outputs as for scripts;
  refused with an install hint when the recorded interpreter has no notebook
  executor.

### Changed
- `dev` extra: `scitex-session>=0.4.0`, `ipykernel`, `nbclient`, `nbconvert`,
  `nbformat` (real-kernel tests).

## [0.25.0] — 2026-11-18

Minor release: clew's project root — store scope / project id, `claims.json`,
hints, and **project-scope config** — now follows the same rule as
scitex-session 0.3.7, and inside a session is the session's recorded root.
Config semantics change (a non-git project now HAS a project scope; a git
repository at `$HOME` no longer is one), hence a minor bump. No schema change.

### Changed
- **One project-root rule for clew and scitex-session.** Inside an
  `@stx.session` run clew adopts `metadata["project_root"]` for the whole run
  (set before the run record opens, cleared after close). Standalone, the new
  `scitex_clew._core._project_root.resolve_project_root` applies the session's
  order: explicit > `$SCITEX_SESSION_PROJECT_ROOT` > git root (not at
  `$HOME`) > nearest marker (`.git`/`.hg`/`.svn`, `pyproject.toml`,
  `setup.cfg`, `setup.py`, `scitex/.scitex-structure-version`,
  `scripts/`+`config/`) > cwd > script dir (warned). Never above `$HOME`/`/`,
  no mount crossing, `.scitex/` is not a marker. Previously clew walked up
  from cwd for `.git`/`pyproject.toml` only, with no `$HOME` stop, so a
  non-git project used from `scripts/` was scoped to `scripts/.scitex/clew/`.
- **Project-scope config** (`_core/_config`) uses the same root instead of
  git-only discovery.
- Capture's fallback for session managers that send no root uses the same
  rule (was: git root, else script dir).
- The root and the rule that chose it are reported by
  `scitex_clew._db._paths.project_root_info()` and recorded on every run as
  `metadata["clew_project_root"]` (`project_root`, `project_root_source`,
  `project_root_marker`, `via` = `argument`/`session`/`detected`).

### Added
- `tests/scitex_clew/conformance/project-root-vectors.json`: shared detection vectors,
  byte-identical in scitex-session, run by both suites.

### Migration
- A project id older clew left where the old rule pointed (e.g.
  `proj/scripts/.scitex/clew/project-id`) is detected: clew keeps using it
  (so history is not split), moves nothing, and warns with the exact
  `mkdir -p … && mv …` command. If both locations hold different ids, a
  TWO-ids warning names both and the command to keep the old one.

## [0.24.3] — 2026-11-18

Patch release: symlinks a run went through are recorded, sliced and verified
(#192); claims registered during a session follow its run-dir move (#191).
No schema change.

### Fixed
- **Symlinks a run went through are recorded, sliced and verified** (#192).
  An input opened through an in-project symlink (`alias -> data`,
  `sub/config -> ../config`, an absolute link, a chain `a -> b -> data`, a
  symlinked directory, imported/exec'd code under a linked dir, or a link to
  outside the project) was recorded by its resolved path only, so a re-run
  of the slice — which opens the LINK path — failed. Every symlink traversed
  to a recorded file whose link file lies inside the project is now kept in
  the run's `metadata["links"]` (`link`, verbatim `target`, `resolved`,
  `in_project`, `recreate`, `kind`, `files`; new `scitex_clew._links`). The
  walk is kernel-faithful (`link/..` climbs from the link's target; the
  capture no longer normalises `..` lexically before resolving). Slices carry
  them (`ProvenanceSlice.links`, `required_links()`, `to_dict()["links"]`;
  `clew slice` prints `SYMLINKS TO RECREATE`): `recreate` keeps a relative
  in-project target verbatim (chains stay chains), turns an absolute
  in-project target relative, and points an external one at its resolved
  path — whose file stays in `required_not_bundled`, now with the `links`
  reaching it. `verify` checks each link (exists, still resolves to the
  recorded target; `FileVerification.link`), besides the target's hash. No
  schema change.
- **Claims registered during a session follow its run-dir move** (#191).
  `relocations` at close now also rewrite every claim of the project whose
  `source_file` (or manuscript `file_path`) lies under the moved directory,
  in one store transaction, and bind a claim registered before its source
  was recorded to the closing session when the bytes match; `claims.json` is
  re-exported. Previously such claims kept the `RUNNING/` path and verified
  `SOURCE_MISSING`.

## [0.24.2] — 2026-11-17

Patch release: the scitex-session 0.3.6 close payload is applied —
relocations, `python -c` rerun, environment in slices (#188). No schema change.

### Added
- **scitex-session >= 0.3.6 close payload is applied** (#188) (clew needs no
  scitex-session at runtime; older sessions keep working):
  - `relocations` (run dir moved `RUNNING/<ID>` -> `FINISHED_*/<ID>` before
    the close hooks): recorded paths are re-keyed before the run is
    finalized — tracker maps and the session's `file_hashes` rows
    (`VerificationDB.relocate_session_paths`, old rows hidden), declared
    `derived_from` included — so run-dir outputs verify at their final path.
    An output absent at its new path is warned about.
  - `python -c` runs (`entry.kind == "command"`, no script) are re-run as
    `python -c <entry.command>` from a sandbox mirroring the recorded cwd;
    refused loudly when only the command hash was recorded or the text does
    not match it. Run-dir outputs are compared as `<run-dir>/<path>` (the
    dir name carries the run id), for script runs too.
  - Slices carry the software environment: `ProvenanceSlice.environment`,
    `requirements()` / `to_dict()["environment"]` (packages + versions,
    cross-run version conflicts, `unresolved_imports`, runs with no package
    record); `clew slice` prints them.
- dev extra: `scitex-session>=0.3.6` for the real-session integration tests.

### Changed
- `VerificationDB`: content-hash queries moved to `_db/_content_queries.py`,
  relocation to `_db/_relocate.py`; tracker helpers to `_tracker_batch.py`
  (imports unchanged).

## [0.24.1] — 2026-11-17

Patch release: project code executed without importing (runpy, exec,
exec_module, %run) is recorded as a code input (#185). No schema change.

### Added
- **Executed-not-imported project code is a code input** (#185). `runpy.run_path`,
  `exec(compile(open(p).read(), p, "exec"))`, `exec(open(p).read())`,
  `importlib.util.spec_from_file_location` + `exec_module` (not in
  `sys.modules`) and IPython `%run` left no module behind, so a claim's slice
  lacked that code. The `exec` audit event (`co_filename`) and, for
  `exec(<str>)`, the `compile` event (source matched by newline-normalised
  hash to a `.py` file the run read; exact match only) now record it, under
  the same project-root / external-input rules; library and stdlib code, the
  temp dir and the entry script are excluded. Run metadata
  `capture.exec_code_inputs`. No schema change.

### Changed
- `scitex_clew._capture` is split: `RunCapture` lives in `_capture/_run.py`,
  exec/compile capture in `_capture/_code.py` (imports unchanged).

## [0.24.0] — 2026-11-17

Minor release (new feature): external inputs — files read from outside the
project root and in-project symlinks to elsewhere are recorded, sliced as
required-but-not-bundled, verified, and warned about (#182). New exit code
22 `EXTERNAL_MISSING`.

### Added
- **External inputs** (#182) — files a run reads from OUTSIDE its project root
  (shared datasets on `/data` `/scratch` / a NAS mount / `~/datasets`,
  downloads, a sibling project's outputs) and in-project symlinks whose
  target lies outside (`data/raw -> /mnt/shared/raw`) were silently dropped
  by the 0.23.0 audit-hook capture. They are now recorded as input rows
  flagged by a new `file_hashes.external` column (`{via, size, mtime}`;
  `file_path` = resolved target, `hash` = bytes read). Precision: the
  interpreter/stdlib/site-packages, imported package directories, system
  trees, the temp dir, `$SCITEX_DIR`, hidden dot-paths, directories and
  non-regular files are never recorded (`scitex_clew._capture._external`).
  Configurable via `SCITEX_CLEW_EXTERNAL_INCLUDE` / `_EXCLUDE` /
  `SCITEX_CLEW_EXTERNAL_CAPTURE=0` or `capture.external` in
  `.scitex/clew/config.yaml`.
- `clew slice` marks external nodes at every level and lists them as
  `required_not_bundled` (path, hash, size, via, mtime, runs).
- `clew verify`: new exit code **22 `EXTERNAL_MISSING`** — a claim's
  lineage reads an outside file that is absent on this machine (and nothing
  else failed). A changed external file is `STALE_LINEAGE` as before.
- WARNING at session close and `RuntimeWarning` at `add_claim` when a
  run/claim depends on files outside the project.

## [0.23.0] — 2026-11-17

Minor release (new feature): unconscious file-I/O and project-code
capture inside `@stx.session` runs (#179). Pairs with scitex-session
0.3.5, which sends `metadata["project_root"]`; older sessions still
work (clew derives the root from `git.root` or the script directory).

### Added
- **Unconscious capture inside `@stx.session` runs** (`scitex_clew._capture`,
  activated by the session start/close hooks). Closes the two largest E1
  recall gaps measured on real agent runs:
  - *Files opened outside stx.io* — a `sys.addaudithook` handler on the
    `open` event records files read (→ input, hashed at open) or written
    (→ output, hashed at close; `os.replace` of a written temp file follows
    to its target) by ANY Python code — `pandas.read_csv`, `numpy.load`,
    `open()` — **under the project root only**. Session bookkeeping
    (`*_out/RUNNING|FINISHED*`), `.git`, `__pycache__`, `.py/.pyc`, the
    interpreter prefix, `site-/dist-packages`, `.scitex`, `/proc /dev /sys`
    and anything whose real path leaves the root are excluded. Deduped with
    the stx.io hooks (same resolved path → one edge).
  - *Imported project-local code* — modules whose file is under the project
    root (not installed, not the entry script) are recorded as run inputs at
    start (late imports at close), so `clew.slice` / `chain` include the
    helper code; a module changed on disk during the run is warned about.
  - Loud, never silent: an uninstallable hook or a failed record WARNS and is
    written to run metadata `capture` (`audit`, `code_inputs`,
    `code_changed`, `open_reads`, `open_writes`, `errors`).
  - Opt out with `SCITEX_CLEW_AUDIT_CAPTURE=0` (default on); code capture
    stays on. Benchmark: `tests/develop/bench_audit_capture.py`.
  - Project root: scitex-session's new `metadata["project_root"]`, else
    `git.root`, else the script's directory.
  - Overhead (10k `open()` loop, `tests/develop/bench_audit_capture.py`):
    +0.25 µs/open with no session active, +2.1 µs/open for a cached project
    file, +0.9 µs/open outside the root; 10k distinct project files: hashed
    at open (+94 µs/open) and recorded in one transaction at close (15.8 s).
- `SessionTracker.record_hashed_inputs` — bulk, pre-hashed input recording
  (one producer lookup, one store transaction).

### Fixed
- `find_producer_records` (called once per recorded input, including every
  `stx.io.load`) decoded the project's WHOLE `file_hashes` table and filtered
  in Python: 0.4 s per input at ~10k rows. It now filters in SQL
  (`ProjectScopedStore.search`) (#179).
- A file read inside `scitex_io.save` (e.g. a read-back check) is no
  longer recorded as a run input (#179).

## [0.22.2] — 2026-11-17

Patch release (bug fix only). Pairs with scitex-io 0.6.0, whose
`stx.io.save(..., derived_from=[...])` hands declarations to clew's io hook
and whose public `save_*` helpers now fire it.

### Fixed
- `record_output`: recording the same bytes of a path twice in one run no
  longer erases a `derived_from` declaration. figrecipe records a figure's
  image declared, then the `stx.io.save` that called it fires the io hook
  for the same file undeclared; last-writer-wins dropped the declaration
  and level 2 silently fell back to level 1. An undeclared re-record now
  keeps it, a second declaration is unioned, and new bytes replace it (#173).

## [0.22.1] — 2026-11-17

Packaging-fix release. **0.22.0 was tagged (`v0.22.0`) but never published to
PyPI**: its tag build stopped at the distribution check, so 0.22.1 is the
first published release carrying the 0.22.0 features — see the 0.22.0
notes below for the full list (minimal provenance
slice `clew.slice` / `clew slice`, claim value-vs-source `VALUE_MISMATCH`
(21), `STALE_LINEAGE` (18), `VERIFY_ERROR` (19), the `FAILED` run status,
additive claim-store columns).

### Fixed

- Packaged CLI-audit dictionary `src/scitex_clew/_cli_audit_dict.yaml` synced
  with its source `.scitex/dev/cli-audit-dict.yaml` (it lacked the `slice`
  verb), which had failed the release build's byte-identity check.
- New test `tests/develop/test_packaged_cli_audit_dict.py` asserts the two
  stay byte-identical, so PR CI catches this drift before tag time.

## [0.22.0] — 2026-11-16 (tagged, never published to PyPI)

Minor release: new exit codes `STALE_LINEAGE` (18), `VERIFY_ERROR` (19),
`VALUE_MISMATCH` (21), the `FAILED` run status, the `clew.slice` / `clew slice`
minimal-provenance API, and additive claim-store columns. (0.21.1 was never
published; its changes ship here.)

### Added — file-level minimal provenance slice

- **`clew.slice(target_or_claim, level=1)`** / `clew slice TARGET [--level]
  [--compare] [--json]` returns only the runs and files on paths that end at
  the target (`scitex_clew._chain._slice.ProvenanceSlice`: `.runs`, `.files`,
  `.edges`, `.counts()`, dropped/fallback diagnostics). Levels:
  0 = run-level closure (every input/output of every ancestor run, the
  historical view); 1 = path-pruned (default; drops sibling outputs, their
  consumers and anything on no path to the target — but keeps ALL inputs of a
  kept run, since Clew cannot see inside a run); 2 = additionally honours
  per-output `derived_from` declarations (`record_output(path,
  derived_from=[...])`, and `stx.io.save(..., derived_from=[...])` via the
  io hook once scitex-io forwards it), falling back to level 1 per undeclared
  run. `compare_levels()` reports node/edge counts per level.
- `verify_chain` / `verify_dag` / `verify_claims_dag` / `clew.chain` /
  `clew.dag` / `generate_dag_json` / `generate_mermaid_dag` take
  `minimal=True, level=...`; CLI `chain`/`dag`/`print-mermaid --minimal`.
  `verify_run(..., slice_files=...)` checks only the slice's files.
- **Claim verification checks only the claim's level-1 slice**: a changed
  sibling output elsewhere in a run no longer stales a claim.
- New nullable `file_hashes.derived_from` column (additive store migration).

### Added — claim value vs source, native claim fields

- Claims gain native `value`, `source_keys`, `tolerance`, `metadata` columns
  (additive store migration); `claim_value` stays the display string.
  `source_keys` uses scitex-writer's shape (RFC 6901 `pointer` for
  json/yaml; `row` index or `{column: value}` selector + `column` for
  csv/tsv; per-locator or claim-level `abs_tol`/`rel_tol`, else tolerance
  implied by the written precision). Verification compares claimed vs source
  value: new exit codes `VALUE_MISMATCH` (21) and `VERIFY_ERROR` (19).
  CLI: `clew claim add --source-keys/--tolerance/--structured-value/--metadata
  /--project-root` (JSON values) and `clew claim verify --project-root`.
- `project_root=` on `add_claim`, `list_claims`, `verify_claim`,
  `verify_all_claims`, `verify_claims_dag`, `remove_claim(s_by_prefix)`,
  `supersede_claim(s_by_prefix)` (and `scitex_clew._db._paths.project_root()`
  context manager): scope calls to a project without `chdir`.

### Fixed — session hooks, rerun, claim verify

- Session hooks were registered twice (the scitex_session module id was
  never remembered), so every start/close fired twice.
- `on_session_start` / `on_session_close` no longer swallow errors unless
  `verbose`: failures are warned, recorded (`HOOK_FAILURES`, run
  `metadata.hook_failures`) and re-raised for the session manager to record.
  Start-payload `capture_errors` are warned. The close hook accepts an
  optional `metadata` payload, merged into the run record.
- The "unrecorded outputs" warning now fires: it reads `sdir_out` from the
  scitex-session start payload, counts files newer than `started_at`, skips
  `RUNNING/` and `FINISHED*/`, and reports each unrecorded path.
- `rerun` replays the recorded `argv` from the recorded `cwd` (recorded
  python when present) into a SANDBOX copy (originals are never overwritten;
  runs with outputs outside `<script>_out/` are refused), compares outputs by
  full relative path + full hash, finds the replay by its unique sandbox
  script path (not "newest of the last 5 runs"), and cleans up (sandbox
  removed, replay records hidden). A failing replay is `FAILED`.
- A claim whose lineage walk raised was reported OK in non-strict mode; it is
  now `VERIFY_ERROR`.
- Re-adding a claim id after `remove_claim` left it hidden; it is visible
  again.

### Fixed — back-trace correctness (claim -> minimal, correct DAG)

- **Parents are bound by content hash, not path.** An input is linked to the
  producer that recorded the SAME hash for that path no later than the input
  was loaded (`_chain._routes.resolve_lineage` / `bind_input`). A later run
  overwriting a file no longer re-parents an earlier consumer; a
  byte-identical re-run after the load is not its parent either. Inputs whose
  bytes match no recorded output are reported as unbound (`external` /
  `unmatched`) instead of being guessed. `SessionTracker.record_input` now
  records only that hash-bound parent (not every producer of the path).
- **One resolver.** `rerun_dag`, `verify_dag_strict` claim invalidation,
  `generate_dag_json(session_id=...)` and `mermaid(session_id=...)` now walk
  the same hash-bound resolver as `verify_chain` / `verify_dag`, instead of
  the legacy `session_parents` table or `get_chain`. Leaf producers of a
  target/claim are chosen by content hash (`resolve_producer`).
- **A failed run is never verified.** New `VerificationStatus.FAILED` for runs
  whose recorded status is `failed`/`error`; consumers of their outputs are
  `SUSPECT`; `clew.status()` adds `failed_count` / `failed` (additive keys);
  Mermaid draws such runs and their outputs `failed`.
- **Full hash equality.** `scitex_clew._hash.hashes_match` replaces every
  prefix comparison; only the legacy 32-char truncated sha256 is tolerated.

### Changed

- **Stale lineage fails default claim verification.** New exit code
  `18 STALE_LINEAGE` (config key `stale_lineage`, default `error`): a claim
  whose source hashes fine but whose recorded lineage no longer verifies (an
  upstream input/output/script changed, or a run in it failed) is not
  verified, in default AND `--strict` mode. Previously default mode passed
  it (`OK`) and `--strict` mislabelled it `NO_LINEAGE`. Existing code names
  and integers are unchanged; `NO_LINEAGE` now means only "no lineage at
  all". Severity ranks above `UNVERIFIED`, below `SOURCE_MISSING`.

## [0.21.0] — pending release

### Added

- Leaf-owned GUI at `scitex_clew._django`, using the canonical SDK App/UI
  packages and the same standalone and plugin interfaces. Preserve the
  `clew_app` model label, registry table and initial migration.
- Project-scoped previews with descriptor-relative reads and symlink denial;
  frontend assertions cover project identity, custom mounts and safe rendering.

### Changed

- GUI and development installs require genuine `scitex-sdk>=0.3.0`. Release
  test gates must install all declared dependencies without falling back to
  a reduced environment. Normal GUI installation requires published SDK 0.3.0.
- Private provenance stays unavailable (503) with public Dev 0.62.0 and
  0.62.1, which lack tenant store APIs. No shared-store fallback
  or multiuser RLS qualification is claimed.

## [0.20.1] — 2026-08-31

### Fixed
- **The declared `scitex-dev` floor was too low to install a working clew.**
  0.20.0 shipped `scitex-dev>=0.17.8` while every store resolves through
  `scitex_dev.store.host_store()`. A consumer holding an older scitex-dev
  therefore RESOLVED CLEANLY and then failed at use — measured on
  scitex-python, which pins `scitex-dev==0.28.0`: `uv pip install`
  succeeded, then `ModuleNotFoundError: No module named 'scitex_dev.store'`
  and three clew integration tests failed on all three Python legs. The
  floor is now `scitex-dev>=0.49.2` in both the runtime and `dev`
  dependency sets, so the bad combination is refused at resolve time
  instead of failing silently later.

  The number is measured, and IMPORTING IS NOT THE TEST: 0.43.1 is the
  first release carrying the module and `host_store`, and it imports every
  symbol clew imports — yet a real write-then-read raises
  `TypeError: tuple indices must be integers or slices, not str` inside
  `Store.rows()`. Running an actual record-and-read-back against
  PostgreSQL with the published 0.20.0 wheel: 0.28.0 FAIL (no module),
  0.43.1 FAIL, 0.46.0 FAIL, 0.48.0 FAIL, 0.49.0 FAIL, **0.49.2 OK**,
  0.49.3 OK, 0.50.0 OK, 0.57.0 OK.

  No code change: 0.20.1 is 0.20.0 with honest metadata.

## [0.20.0] — 2026-08-31

### Added — carried forward from `main`
- **0.20.0 is the first PyPI release to contain everything below.** `main`
  had drifted ahead of `develop`: 0.18.0, 0.19.0 and 0.19.1 were tagged and
  published from `main` while the store migration was being built on
  `develop`, and 0.19.2 was version-bumped on `main` but never tagged or
  published at all. `main` was back-merged into `develop` for this release,
  so `export_manuscript_hints()`, `is_claim_grounded()`, the full-length
  sha256 fix and the stable-`claim_id` gate findings are all present here
  alongside the store migration — a release cut from the pre-merge
  `develop` would have silently DELETED them from the published package.
  Two `main`-only fixes were re-implemented against the store-backed
  code rather than merged verbatim, because the SQL they were written
  against no longer exists: the query-path normalization in
  `find_session_by_file()` / `find_sessions_by_files()`, and the stable
  `claim_id` reference in gate findings.

### Changed
- **clew's four stores moved off the retired embedded file engine onto
  the per-host PostgreSQL.**
  `_attest/_stamp.py` (`stamps`), `_db/_core.py` (`runs`, `file_hashes`,
  `verification_results`, `session_parents`), `_citation/_model.py`
  (`citations`) and `_claim/_store.py` (`claims`) now resolve their target
  through `scitex_dev.store.host_store(pkg="scitex_clew", name=...)`.
  Required by scitex-dev #762, which deletes the file-backed `StoreTarget`
  constructor, its `Backend` member, its path type and `DB_SUFFIX`;
  scitex-clew was the fleet's only production caller. No DSN is written
  in source: the one switch is `SCITEX_STORE_DSN`, owned by
  `host_store()`.

### Removed — BREAKING
- **clew has no database file.** `VerificationDB(db_path)` takes no
  arguments and has no `.db_path`; `set_db()`, `use_db()`,
  `get_active_db_path()` and `resolve_db_path()` are gone (`reset_db()`
  replaces them as a cache invalidator, not a store selector); the
  `SCITEX_CLEW_DB_PATH` environment variable is retired;
  `render_dag(db_path=)`, `clew print-mermaid --db` and
  `clew gate-completeness --db-path` are removed; `stats()` reports
  `"store"` instead of `"db_path"`. The legacy default-store auto-rename
  (`_db/_migrate_rename.py`) is deleted with the file notion it served.

### Capabilities lost by the above, recorded rather than papered over
- **Reading a foreign capsule's provenance.** The submission gate globbed
  `<workdir>/.scitex/clew/**/*.db` and judged a capsule on the provenance
  it carried. A capsule carries none now, so the run/claim half of the
  gate is answered by the store of the host running it. The manifest half
  is still read per-capsule from `<workdir>/.scitex/clew/sources.json`.
- **The chain being readable as a plain file by scitex-io.** Gone with the
  file. `claims.json` remains the file-shaped export.
Per-project key namespacing is NOT among them — see below.

### Preserved: per-project record scoping
- **Every store's identity gains a leading `project` field.** The
  per-project database file used to keep two manuscripts' author-chosen
  keys apart; one host database would have collapsed them, with
  `MergeRule.LAST_WRITER_WINS` silently picking a winner — data loss in
  the one system where it is least acceptable. Identities are now
  `(project, claim_id)`, `(project, cite_key)`, `(project, session_id)`,
  `(project, session_id, file_path, role)`, `(project, session_id,
  parent_session)`, `(project, verification_id)` and `(project,
  stamp_id)`.

  The scope is resolved in ONE place — `_db/_scope.py`'s
  `resolve_project_scope()` — and applied to reads and writes alike by
  `ProjectScopedStore`, so a lookup cannot miss a row it just wrote and no
  call site has to remember the scope. `SCITEX_CLEW_PROJECT` overrides it;
  unset, it is the absolute project-root path, which is what the old file
  location keyed on.

  Caveat: a project MOVED to a new path gets a new scope, where the old
  file travelled with the directory. Pin it with `SCITEX_CLEW_PROJECT`.

## [0.19.2] — 2026-07-18

### Changed
- **Pre-submission gate findings now reference a claim by its stable
  `claim_id`, not by `file:L42` alone** (scitex-todo card
  `clew-feat-gate-question-id-completeness`, part (a)). A finding read
  `claim paper.tex:L42 reaches no registered source (unsourced)`; the
  location shifts on every manuscript re-write (insert one paragraph and
  every downstream line number moves), so nothing could correlate findings
  across gate runs, or join them back to a submission keyed by
  `claim_id`/`question_id`. Findings now read
  `claim <claim_id> (<location>)` — clew's actual primary key first, with
  the location retained as a parenthesised locator so a human still has
  somewhere to go. Message text only; no change to which claims fail or to
  the gate's pass/fail verdict.

## [0.19.1] — 2026-07-14

### Fixed
- **Truncated sha256 hash silently broke every hash comparison
  (clew-fix-truncated-hash-comparison).** `hash_file()` / `combine_hashes()`
  (and the archive-hashing equivalents in `_chain/_archive_lookup.py`)
  truncated the sha256 hex digest to the first 32 of 64 characters at WRITE
  time, so the natural external check `get_file_hashes(session)[path] ==
  hashlib.sha256(open(path, "rb").read()).hexdigest()` was ALWAYS False —
  a confident-wrong-answer bug reporting "this session did not produce
  this file" when it did. Found by paper-scitex-clew dogfooding: their own
  registrar concluded 49 claims had zero session lineage when the lineage
  was there the whole time. Fix: return the full 64-char digest everywhere
  hashes are computed; every existing DB-record comparison site already
  compared prefix-tolerantly (or was made to, see below) for backward
  compatibility with pre-existing truncated rows.
- **`_chain/_freshness.py`'s skip-rerun check used exact hash equality**,
  which would have silently regressed to "always stale" for any
  pre-existing DB once truncation was removed (new full hashes never
  equal old truncated ones under `==`). Added a prefix-tolerant
  `_hashes_match` helper, matching the convention already used in
  `_sources/_gate.py`.
- **Inconsistent path normalization silently broke relative-path lookups
  (clew-fix-path-normalization-find-session).** `find_session_by_file()` /
  `find_sessions_by_files()` did not normalize the query path the way
  `verify_chain()` normalizes its own `target` argument
  (`str(Path(x).resolve())`), so a RELATIVE query path silently matched
  NOTHING even though the equivalent absolute path matched fine — same
  file, same DB, two different answers, no error. Fix: both functions now
  resolve the query path the same way `verify_chain` does before querying;
  `find_sessions_by_files` returns results keyed by the caller's original
  (un-resolved) spelling so existing callers see no shape change.

## [0.19.0] — 2026-07-14

### Added
- **`is_claim_grounded(claim_location, *, workdir=".")` — per-claim grounding
  verdict for a live inline editor.** Thin public wrapper around the pure
  `is_grounded` chain-walk gate, returning a richer `GroundingVerdict`
  instead of a bare bool: `{"grounded", "claim_id", "matched_source",
  "reason", "fix_hint"}`. `reason` distinguishes "nothing registered yet"
  (`no_manifest`, amber, fine) from "a manifest exists and this claim fails
  it" (`no_chain_match` / `manifest_untrusted`, red) — collapsing those into
  the same `False` would misreport a claim's actual provenance status.
  `grounded` is guaranteed to never disagree with `is_grounded` /
  `verify_all_claims` on the same claim (including the defensive-True
  no-valid-anchors edge case). Adds `claim_not_found` as a new reason for an
  unresolvable `claim_location`. Owns opening the sources manifest + DB
  internally via `workdir` — callers never construct a `SourcesManifest` or
  DB handle. New CLI `clew grounding <claim-location> [--workdir] [--json]`
  and MCP tool `clew_is_claim_grounded`. The reason set is exported as the
  stable constant `scitex_clew.GROUNDING_REASONS`. Implements
  scitex-writer's ADR 0001 §4 "Inline engine" (scitex-todo card
  `clew-per-claim-grounding-api`).

## [0.18.0] — 2026-07-14

### Added
- **Manuscript-hints producer: `export_manuscript_hints()` (scitex-todo
  card `clew-feat-manuscript-findings-producer`).** A NEW, SEPARATE export
  from `export_manuscript_claims()` — clew is the single producer of
  citation + claim + source-gate HINTS (prose-level "things wrong with
  this manuscript") into scitex-writer's `manuscript-hints/1` feed at
  `.scitex/writer/hints.json` (confirmed by contract with scitex-writer,
  2026-07-14). Each hint: `{id, kind, severity, message,
  location: {file, line, page}, claim_id, source: "scitex-clew"}`, `id`
  deterministic (`hint_<sha256(claim_id:kind)[:12]>` — same precedent as
  `_generate_claim_id`). Reads clew's claim ledger (full-8 resolved status)
  and clew's INGESTED citation ledger (populated from scholar's
  `citation_status`-schema artifact via the existing io-observer seam) —
  never scholar's raw artifact directly. Severity: claim
  mismatch/missing→error, suspect/registered→warning,
  unsourced/exception→advice, verified/frozen→silent (omitted); citation
  stub/unverified→warning, unknown→advice, verified→silent, any
  unrecognized future status→advice (forward-compatible with scholar's
  not-yet-shipped `semantic_mismatch`). MERGE-BY-SOURCE: rewrites only
  `source == "scitex-clew"` entries in `hints.json`, never touches entries
  from other producers (e.g. figrecipe, writer's own hints). New CLI verb
  `clew export-hints` and MCP tool `clew_export_manuscript_hints`.

## [0.17.0] — 2026-07-06

### Added
- **Hard question_id↔claim_id submission-completeness gate (#121).**
  `assert_submission_complete(submission)` (+ non-raising
  `check_submission_completeness`) enforces a strict 1:1 correspondence
  between a consumer submission (`question_id → claim_id`) and clew's
  GROUNDED claims: raises `SubmissionCompletenessError` on any missing
  (answer with no grounded provenance), orphan (grounded claim uncited),
  or non-1:1 cardinality. Builds on `grounded_claim_ids`; adds the
  `clew gate-completeness` CLI verb.
- **`NO_LINEAGE` warning at `add_claim` (#125).** When `source_file` is
  given but no owning `@stx.session` run produced it, `add_claim` now
  emits a `RuntimeWarning` at registration time (naming the file + the
  fix) instead of silently registering a claim that only fails later at
  `clew verify --strict`. Env-silenceable via
  `SCITEX_CLEW_WARN_NO_LINEAGE=0`. (Diagnosis: paper-scitex-clew.)

### Fixed
- **Optional `scitex_logging` import made failure-tolerant (#122).** The
  optional enhancement import was guarded only against `ImportError`, but
  `scitex_logging` does filesystem work at import time (file handlers
  under `~/.scitex/logs`); on a quota/inode-exhausted filesystem it raises
  `OSError`, which propagated and crashed `import scitex_clew` entirely.
  The fallback now tolerates any failure of the optional path, preserving
  the stdlib-logging fallback and clew's zero-dependency import.
- **WAL + `busy_timeout` on clew's store connections (#123).** All
  connections now open with `journal_mode=WAL` + `synchronous=NORMAL`
  (writable opens, best-effort) + `busy_timeout=300000` (always) via a
  single stdlib-only connect helper, mirroring scitex-db's proven PRAGMA
  set WITHOUT taking the dependency (clew stays zero-dep). Fixes the
  immediate "database is locked" failure under concurrent writers.

### Changed
- **Default DB renamed to `clew.db` (#124).** The default store
  is now `<project_root>/.scitex/clew/runtime/clew.db` (reference
  implementation of the fleet `.scitex/<pkg>/runtime/<pkg>.db` convention;
  `.db` is also `stx.io.load`-recognized). A transparent, WAL-safe
  auto-migration renames the legacy store file — the one under
  `runtime/`, or the older flat one beside it — on first open: it
  `wal_checkpoint(TRUNCATE)`s to fold the `-wal` back into the main file,
  then atomically `os.replace`s it — no data loss, even for multi-GB WAL
  DBs. The gate name-match accepts `clew.db` (falling back to the legacy
  name).

### Docs
- **`verify_claim` consumer contract** documented (new skill leaf
  `05_verify-claim-contract.md` + sphinx `verify-claim-contract.rst`),
  fixing the 4-axis contract mismatch a consumer (scitex-live-paper,
  2026-06-28) integrated against: single positional
  `claim_id_or_location` (no `against=`/`bundle_root=`/commit kwargs);
  clew is git-agnostic (host owns checkout; clew re-hashes
  `source_file` at its current on-disk state); the exact return shape
  (top-level `status` ONLY for `not_found`; otherwise
  `claim`/`source_verified`/`chain_verified`/`details`, with
  `status`/`verified_at` inside `claim`); the two status vocabularies
  (`VerificationStatus` enum vs claim statuses `{registered, verified,
  suspect, mismatch, missing}` after the 0.7.0 `partial`→`suspect`
  rename, with client-side transient UI states and paper-level badge
  vocabularies kept explicitly distinct); the claims.json v1.3
  enrichment fields (`resolved_status`/`color`/`display_group`/
  `display_color` + the no-false-green precedence rule); the three-tier
  DB selection precedence (explicit `db_path` incl. `render_dag`'s new
  kwarg → `SCITEX_CLEW_DB_PATH` → project-root walk); and the canonical
  full-7 palette + 4-bucket display collapse, superseding the stale
  pre-v1.3 table (`partial d29922` / `missing cf222e` / light-dark
  variants) some consumers still hold.

## [0.16.0] — 2026-07-04

### Added
- **Session-close provenance-completeness WARN (#45).** On a successful session
  close, if the run wrote output files but recorded ZERO provenance, clew logs a
  WARNING — the #44-class gap (`@stx.session` + `stx.io.save` but empty
  file_hashes). The saves signal is the session OUTPUT DIR (via
  `metadata["output_dir"]`, populated by the save itself), which is independent
  of `on_io_save` — so it catches exactly the case an on_io_save-derived counter
  is blind to. Predicate: `output_dir has ≥1 file AND recorded == 0 → WARN`;
  false-positive-free (read-only/zero-output sessions stay silent). Robust to the
  RUNNING→FINISHED dir move (globs sibling status subdirs for the session-id
  leaf) and DEFENSIVE — silently inert until `metadata["output_dir"]` is present,
  so it is safe today and auto-activates when scitex-session begins sending it.

## [0.15.0] — 2026-07-04

### Added
- **`register-source --from-list <file>`** — compile a human-editable path list
  (one path per line; `#` comments + blank lines skipped) straight into the
  signable JSON `sources.json`, and **`--sources-path`** to target an explicit
  manifest location. So `clew register-source --from-list CLEW_SOURCE_LIST.txt
  --sources-path signed/sources.json` → `clew sign signed/sources.json` is the
  turnkey list→manifest→sign flow.

### Changed
- **Resolver prefers `signed/`.** `resolve_sources_path` tier-3 now resolves
  `signed/sources.json` > `user_definitions/sources.json` (pre-rename) > legacy
  `.scitex/clew/sources.json`, and defaults NEW manifests to `signed/` — so
  register-source, sign, and the gate share one canonical location (no more
  `SCITEX_CLEW_SOURCES` env-var workaround to read a signed manifest).
- **Colored CLI output.** keygen/sign/verify-signatures + register-source now
  use `click.secho` — green `[OK]`, red `[FAIL]`, cyan hints — for readable
  terminal output (no new dependency; the bare install stays zero-dep).
- **Observer-registration warning deduped.** The peer-registration WARNING fires
  **once per peer per process** (not repeated), names the detected peer version
  as a skew hint, and appends "(does not affect keygen/sign/verify)".
- **Actionable "manifest not found".** `clew sign` on a missing manifest now
  points at `register-source` / `--from-list` (keygen only mints the keypair).

## [0.14.0] — 2026-07-04

### Added
- **`grounded_claim_ids` primitive.** A generic query —
  `scitex_clew.grounded_claim_ids(workdir=<capsule>) -> list[str]` — returning
  the sorted claim_ids whose claims are BOTH verified AND grounded (chain reaches
  a registered, and if signing is enforced a valid, source), reusing the gate's
  exact grounding rule. Lets a consumer (e.g. a cohort submission-completeness
  check) diff its own ids against the grounded set — `missing = ids − grounded`,
  `orphan = grounded − ids` — while clew stays generic (it knows nothing about
  the consumer's id semantics). Exposed lazily (accessible as
  `from scitex_clew import grounded_claim_ids`, not in `__all__`).

## [0.13.0] — 2026-07-04

### Added
- **Signature-aware ENFORCEMENT in the source-manifest gate.** Completing the
  `clew sign` trust layer: once a public key is committed at
  `<root>/.scitex/clew/signed/signing.pub`, the registered-source manifest MUST
  carry a valid Ed25519 signature (over the canonical form) or it is treated as
  UNTRUSTED — it anchors NOTHING, so every claim goes unsourced and the gate
  blocks. This is "without the key it can't be run/edited": editing the manifest
  (e.g. injecting a fabricated source to launder a claim) breaks the signature,
  and re-signing needs the private key the solver/agent doesn't have.
  - `SourcesManifest` gains `signing_enforced` + `signature_valid` and a
    `trusted` property; `active` / `anchor_paths()` / `pinned_for()` return
    empty/None for an untrusted manifest.
  - `load_sources_manifest` verifies the signature when a `signing.pub` is
    present (replacing the old no-op seam), logging a WARNING that names WHY a
    manifest is untrusted (unsigned vs tampered) so the failure is visible.
  - **Opt-in, zero behavior change without a committed pubkey**: absent a
    `signing.pub`, `signing_enforced` is False and the manifest is trusted
    exactly as before.
  - **Fails CLOSED**: if a `signing.pub` is committed but verification is
    unavailable (python-cryptography / `[all]` not installed in the verifying
    env), the manifest is untrusted — signing cannot be bypassed by dropping the
    crypto dependency.

## [0.12.0] — 2026-07-04

### Added
- **Manifest signing — the `clew sign` trust layer.** New `clew keygen`,
  `clew sign`, and `clew verify-signatures` verbs plus a
  `scitex_clew._sources._signing` core give source/exception manifests an
  Ed25519 signature, so "without the key it can't be run/edited":
  - `clew keygen` mints an Ed25519 keypair — the private key (mode 0600) stays
    OFF-tree (default `~/.scitex/clew/signing.key`; override via
    `--key` / `$SCITEX_CLEW_SIGNING_KEY`), the public key goes to
    `signed/signing.pub` to be committed. Refuses to overwrite an existing key
    without `--force` (overwriting would invalidate every prior signature).
  - `clew sign [MANIFEST]` signs the CANONICAL form — pretty-JSON of the
    manifest minus its `signature` field, `sort_keys=True`, `ensure_ascii=False`,
    no trailing newline — and writes the manifest back in that same canonical
    serialization, so the on-disk pretty-JSON (minus its signature) IS the
    signed byte string. Any byte change breaks the signature; re-signing needs
    the private key.
  - `clew verify-signatures [MANIFEST]` fail-loud checks a manifest against the
    committed public key (exit 0 iff signed AND valid; nonzero for unsigned or
    tampered).
  - `register-source` / `unregister-source` now write the canonical (sort_keys)
    serialization and DROP any prior signature when they edit the sources — a
    content change invalidates the signature, so the human re-runs `clew sign`.
  - python-cryptography is behind the `[all]` extra; the bare zero-dependency
    install can neither sign nor verify (nor enforce signing).

### Note
- This is the AUTHORING + standalone-verify half. Signature-aware ENFORCEMENT in
  the grounding gate (an unsigned/tampered manifest rejected once a
  `signing.pub` is committed) and the `signed/`-default resolver land in a
  follow-up; the existing gate behavior is UNCHANGED here.

## [0.11.0] — 2026-07-04

### Added
- **Observer entry-point federation.** clew now registers its peer-hook
  registrars under two entry-point groups —
  `scitex_io.observers` → `register_with_scitex_io` and
  `scitex_session.observers` → `register_with_scitex_session`. A peer package
  that scans its group on import (importlib.metadata) and invokes each 0-arg
  registrar will self-activate clew's auto-provenance hooks from
  `import scitex_io` / `import scitex_session` **alone** — with no
  `import scitex_clew` in the mission script (the clean-idiom path that the
  legacy import-time bootstrap could not reach). Acyclic: the peer discovers the
  callable via entry-point metadata and never imports clew in source.

### Changed
- **`register_with_scitex_io` / `register_with_scitex_session` are now
  idempotent**, keyed on the peer module's `id()`: registration happens exactly
  once per distinct peer instance, so the legacy import-time bootstrap and the
  new entry-point activation path can both be live during rollout with no
  double-registration (no double-firing), while a genuine two-instance module
  split still registers each firing instance.
- **`on_io_save` no longer silently bails when no session tracker is active.**
  It now logs (DEBUG) that a save fired with no active session so nothing was
  recorded — the silent `return` had hidden a real symptom (a save firing while
  the tracker wasn't live across session-start→save). DEBUG, not WARNING,
  because out-of-session saves are legitimate and the loud enforcement is
  already the submission gate (an unrecorded save → unsourced claim → blocked).

## [0.10.1] — 2026-07-04

### Changed
- **Observer registration no longer fails silently.** The import-time peer-hook
  bootstrap (`scitex_io` / `scitex_session` observer self-registration) wrapped
  its registration in a bare `except: pass` and ignored the `register_with_*`
  boolean return, so a registration failure (peer hook-API skew, or the
  registrar returning `False`) was completely invisible — clew's auto-provenance
  hooks would silently not fire, with no signal. Registration now routes through
  a new `scitex_clew._observers.bootstrap_register(register, peer_name)` helper
  that logs a `WARNING` when the registrar raises or returns `False` (naming the
  peer and the failure), while still never being fatal to `import scitex_clew`.
  This surfaces the exact "installed but the hook didn't attach" failure mode
  that otherwise requires code-reading to find. Pure visibility — no behavior
  change on the success path.
- **io-hook registration logs its target module identity (DEBUG).** On
  successful `scitex_io` hook registration, clew now logs (at DEBUG) the
  `id()` and `__file__` of the `scitex_io` module it registered against, so a
  "registered True but the hooks never fire" symptom — a *distinct* `scitex_io`
  instance firing a different hook list than the one clew subscribed to — is
  diagnosable by comparing this id with the firing instance's.

## [0.10.0] — 2026-07-04

### Added
- **Zero-dependency `clew.session()` provenance recorder.** A public
  context manager (`with clew.session(script_path=...) as run:`) plus
  module-level `record_input` / `record_output` that write a REAL run
  (the `runs` row + `input->output` file-hash edges) using ONLY clew's
  pure-stdlib core — no numpy/h5py/matplotlib/scitex stack. This lets a
  minimal-mode script in a stripped environment (where `import scitex` /
  the `@stx.session` decorator cannot load) produce `runs >= 1` and a
  source-reachable DAG that passes the provenance gate. A claim
  registered against a recorded output grounds through the recorded run
  to whatever registered source feeds it. It is clew's OWN recorder (it
  does NOT import scitex-session — the inverse of the observer seam) and
  is the zero-dep counterpart to `@stx.session`, sharing the same
  `runs` / `file_hashes` tables; use one or the other per run. The
  underlying `start_tracking` / `stop_tracking` / `SessionTracker` were
  already public — this adds the ergonomic context manager, auto run-id
  generation, and current-session `record_input`/`record_output`
  convenience, and makes the zero-dep recording path discoverable.

## [0.9.0] — 2026-07-03

### Added
- **Pre-submission GateCheck plugin** (`scitex_clew._gate_plugin:provide`,
  registered via the `scitex_dev.gate.checks` entry point). `scitex-dev gate
  --stage=pre-submission <capsule>` now discovers a `clew-source-reachability`
  check that reads the capsule's OWN clew DB (+ registered-source manifest) and
  FAILS a submission whose claims are not backed by a tracked `@stx.session`
  run reaching a registered source — i.e. `runs == 0` (outputs saved outside
  `@stx.session`) OR any backing claim unverified/`unsourced`. This is the
  v0.8.0 UNSOURCED rule packaged as the paper's layer-2 pre-submission gate;
  it runs clew's real gate (`is_grounded` chain-walk, pointed at the capsule DB
  via `use_db`) so a verified-but-ungrounded claim is caught, not just a
  raw-status read. scitex-clew owns the rule + reading its own DB; scitex-dev
  owns the CLI/aggregation and stays clew-agnostic. `scitex_dev.gate` is
  lazy-imported, so the plugin is a graceful no-op when scitex-dev lacks the
  gate runner. Severity/enforcement is config-driven on scitex-dev's side.

## [0.8.1] — 2026-07-03

### Changed
- **Reader display: `unsourced` folds into the amber `suspect` bucket**
  (operator decision). A claim with no registered source reads as the single
  amber "questionable" state rather than a distinct 5th reader bucket. This
  affects ONLY the 4-bucket reader display + legend: `display_groups` now maps
  `unsourced → suspect`; the separate `unsourced` legend row and the
  `unsourced` `display_palette` entry are removed; the `suspect` legend label
  broadens to include "reaches no registered source". The full-8 STATUS is
  unchanged — the `unsourced` verdict, exit code `UNSOURCED=17`,
  `_CLAIM_PALETTE["unsourced"]` (`b26a00`), per-claim `resolved_status`/`color`,
  the 8-state CUD ΔE floor, and DAG rendering all keep `unsourced` distinct for
  author tooling. `attestation.unsourced_count` is now computed from
  `resolved_status` (the folded display bucket no longer carries the count).
  Consumers rendering the fine per-claim `color` palette are unaffected
  (registered stays grey, missing keeps its own red); fold at the reader layer
  with a one-line `unsourced → suspect` colour alias if desired.

## [0.8.0] — 2026-07-03

### Added
- **Registered-source gate + the amber `unsourced` verdict** (verify/export-time
  core). `green = link-hash-consistency` is no longer enough: a claim is only
  green if its provenance chain traces to a human-registered source; otherwise
  it gets the new **`unsourced`** verdict and `clew verify` fails with exit code
  **`UNSOURCED = 17`**. The gate is **opt-in** (no manifest ⇒ zero behavior
  change) and **monotonic** (registering a source can only turn amber → green).
  - **Hash-pinned manifest** `<project_root>/.scitex/clew/sources.json`
    (`schema: sources-1.0`; per-file flat `{path, sha256}`; reserved
    accepted-but-not-enforced top-level `signature` for the signing follow-on).
    Resolution mirrors the DB path: explicit arg > `$SCITEX_CLEW_SOURCES` >
    `<project_root>/.scitex/clew/sources.json`. Loaded entries are
    **tamper-checked** (recompute each file's sha256 vs the pin); a changed
    (`TAMPERED`) or absent (`MISSING`) file is not a trust anchor and is
    surfaced. Malformed manifests fail loud (`ValueError`), never silent-empty.
  - **Chain-walk gate** `is_grounded(claim, manifest, db)` — a pure, reusable
    function (so the planned compute-time observer calls identical logic): walks
    the provenance chain to its root(s) and returns True iff ≥1 file in the
    chain (including the claim's own source) matches a valid registered entry by
    `(path, sha256)`. Laundering guard: a mixed chain with ≥1 registered root is
    grounded; only a chain whose every root is unregistered is `unsourced`.
  - **Status precedence** (`_resolve_status`, opt-in via a new `grounded`
    signal): `mismatch/missing > unsourced > exception/frozen/verified/suspect/
    registered`. `unsourced` **demotes an otherwise-green (verified) claim** —
    being link-hash-verified does not exempt it from the source gate — but hash
    failures still outrank it (a hash-failing ungrounded claim reads red).
  - **CLI** `clew register-source <file>…` (the one sanctioned WRITE path;
    idempotent, hash-pinned), `clew list-sources` (entries + OK/TAMPERED/MISSING),
    `clew unregister-source <file>…`.
  - **Palette** state 8 `unsourced` = burnt amber `#b26a00`, its own reader
    display bucket (not verified, not failed-red). Clears the palette's
    colour-universal-design ΔE floor (CIE76 ≥ 12) against all 7 other states
    across normal/protanopia/deuteranopia/tritanopia (Machado-2009, sev 1.0);
    the new CUD test covers all 28 pairs of the 8-state palette. Mermaid gains
    `unsourced`/`file_unsourced` class definitions.
  - **Public API** (+7): `register_source`, `unregister_source`, `list_sources`,
    `is_grounded`, `load_sources_manifest`, `resolve_sources_path`,
    `SourcesManifest` (`scitex_clew.__all__` 34 → 41).

### Changed
- **claims.json `1.3` → `1.4`** (additive, backward-compatible): adds
  `unsourced` to the status palette, a per-claim `grounded` bool (`null` when
  the gate is inactive), an `unsourced` legend entry, and
  `attestation.unsourced_count`.
- **Unified render feed `1.5-unified` → `1.6-unified`** (additive): adds the
  `unsourced` bucket to `attestation.counts`; an ungrounded claim makes the
  badge `partial`. Consumers ignoring the new fields are unaffected.

### Docs
- New skill leaf `13_registered-source-gate.md` documenting the manifest, the
  `register-source` CLI, the chain-walk grounding gate, exit code `17`, and the
  opt-in + monotonic semantics.

## [0.7.0] — 2026-07-03

### Changed
- **claims.json v1.3 finalized: color-only full-7 status taxonomy** (operator-approved defaults; supersedes the interim v1.3 shape in-place — coordinated with scitex-writer / scitex-live-paper).
  - **Full-7 palette**, each a distinct CUD-accessible hue (bare 6-hex, no `#`): `verified 2da44e` / `suspect d29922` / `mismatch cf222e` / `missing a40e26` (new distinct dark red) / `registered 6e7781` / `exception 8250df` (violet, new) / `frozen 0072b2` (blue, new). Pairwise distinguishability verified under simulated protanopia/deuteranopia/tritanopia (Machado 2009 matrices; all pairs ΔE ≥ 12).
  - **`partial` → `suspect` rename completed** across markers, legend, and DAG (matches `VerificationStatus.SUSPECT`; same state: source verifies, upstream chain failed). Legacy stored `"partial"` rows still surface as `"suspect"` via the read-time normalization.
  - **Per-claim `resolved_status`** (new field): the single full-7 status after color precedence `mismatch/missing > [verified claims only: exception > frozen] > suspect > verified > registered` — chain-provenance overrides (exception violet / frozen blue) apply ONLY to claims that have PASSED verification; a never-verified (`registered`) or chain-broken (`suspect`) claim is never promoted by its chain flags (no false-green). The per-claim `color` follows the resolved status (e.g. a VERIFIED claim over a frozen chain is frozen-blue, not green).
  - **4-bucket reader collapse renamed/remapped**: `display_groups` is now the per-status map `{verified→verified, suspect→suspect, mismatch→failed, missing→failed, registered→suspect, exception→exception, frozen→verified}` — the red bucket is now named **`failed`** (was `unverified`) and **`registered` moved from the red bucket to the amber `suspect` bucket**. `display_palette` keys: `verified/suspect/failed/exception`. Legend renamed accordingly.
  - **ZERO status icons**: the remaining `⊘` (exception) and `🔒` (frozen) glyphs were dropped from `clew verify` / `verify-dag` human output, the image-DAG labels, and the claim list formatter (`superseded` marker is now `-`); plain words (`EXCEPTION`, `FROZEN`) remain. Mermaid + image DAG renderers keep full-7 fidelity: `file_frozen` nodes are now frozen-blue `#0072b2` (previously folded into green) and the image palette's `missing` status uses `#a40e26`.
- **Unified manuscript feed bumped `1.4-unified` → `1.5-unified`** (`export_manuscript_claims` / `clew export-claims --unified`): per-entry `status` uses the renamed 4-bucket set (`failed` replaces `unverified`; stub citations → `failed`; registered claims → `suspect`); adds per-claim-entry `resolved_status` and top-level `status_palette` (full-7) + `display_groups`. `attestation` now carries the **badge facts** consumed by scitex-writer: `badge_state` (`all_verified` | `partial` | `failing` — failing iff any entry is in the `failed` bucket; all_verified iff every non-superseded entry is verified) and a `counts` breakdown `{total, verified, unverified, suspect, failed, exception, mismatch, missing}` (superseded claims excluded from all counts).
- **Root-layout refactor (PS-108b headroom) — no behavior change, public API identical** (`scitex_clew.__all__` unchanged: all 34 names and every lazy attribute resolve exactly as before). Flat root files went 15 → 9: `_stamp.py` + `_registry.py` moved into a new `_attest/` subpackage (external attestation: temporal stamping + remote Clew Registry; `scitex_clew._attest` re-exports both surfaces); `_public_api.py` (the `_LAZY_ATTRS` registry) moved to `_core/_public_api.py`; the pure re-export shims `_dag.py` (→ `_chain`) and `_visualize.py` (→ `_viz`) were removed with all internal importers rewired to the real modules; the dead legacy `_chain.py` (shadowed by the `_chain/` package since the split, never importable) was deleted. Test mirrors moved accordingly (`tests/scitex_clew/_attest/`; `test__chain.py` → `_chain/test__types.py`). Internal-only import paths `scitex_clew._stamp` / `._registry` / `._dag` / `._visualize` / `._public_api` no longer exist — use `scitex_clew._attest._stamp` / `._attest._registry` / `._chain` / `._viz` / `._core._public_api` (private modules; the supported surface is the top-level `scitex_clew.*` names, which are untouched).

### Added
- **Explicit-store rendering: `render_dag(..., db_path=...)`** (clew-feat-render-dag-explicit-store). `render_dag` gains a `db_path` keyword so host-side/post-run callers can target a store outside the current tree (e.g. the store under `<runs>/<capsule>/.scitex/clew/runtime/`) without chdir. Resolution precedence matches `VerificationDB`: (1) explicit `db_path`, (2) `SCITEX_CLEW_DB_PATH`, (3) project-root walk from cwd; the store is activated only for the duration of the call (a `set_db()`-configured global instance is untouched and is restored afterwards). Fail-loud, no silent no-op renders: a missing store raises `FileNotFoundError` naming the path tried and the three-tier precedence, and a store that exists but yields an EMPTY view (`claims=True` with zero claims, or session/target filters matching nothing) raises `ValueError` instead of returning without writing the requested file. New internals `scitex_clew._db.resolve_db_path()` / `use_db()` / `get_active_db_path()`. CLI: `clew print-mermaid --db PATH` pins the store explicitly (fail-loud when missing).

### Docs
- **Verification caching guarantee** documented across the skill
  (`03_python-api.md` — audited against v0.6.0), sphinx (`concepts.rst`),
  and README: all caches are content-keyed (SHA-256 of live bytes, zero
  mtime logic in `src/`), per-pass hash caches are fresh per pass and never
  persisted, `rerun_dag(skip_unchanged=True)` re-hashes script + all inputs
  (inputs-only; skipped sessions are `level=CACHE`, pair with L1
  `verify_chain` for output tampering), and the v0.2.20-planned persistent
  verdict cache is explicitly recorded as NOT implemented (design key spec
  `H(level ‖ script_hash ‖ sorted(input_hashes) ‖ source_hash)` kept for
  when it is built).
- **Broken-twin case study in README + intro skill.** Documented the real NeuroVista incident (2026-06-30) as the "why clew" motivating example: two same-named warning-metrics Table 03/04 scripts coexisted — the broken twin fabricated timestamps (`times = arange(n) * 60 s` from a block-ordered no-time-column CSV; a uniform-Poisson alarm surrogate beat the real model, AUC 0.46 / IoC < 0) while the valid script used real `window_datetime` + `forecasting.evaluate_stream` (sens 0.70 / spec 0.96 / 0.17 FP/h / lead 10.7 min / IoC +0.56) — and with no claim→source→`@stx.session` binding the two were indistinguishable as "the source"; near-chance numbers were almost shipped. Landed as `README.md` "Case Study: The Broken Twin" + `SKILL.md` "Why clew — the broken-twin incident": claim→source provenance makes "which code produced this value" unambiguous (the broken twin has no registered claim). The incident drove ADR-0021 — clew registration mandatory for every manuscript value.

## [0.6.0]

### Added
- **Subscribe to scitex-session's lifecycle-hook registry (acyclic seam).** `@scitex.session` no longer imports `scitex_clew`: scitex-session exposes `register_session_start_hook` / `register_session_close_hook` (mirroring the `scitex_io` post-save/load hook seam) and clew subscribes lazily via a `sys.meta_path` finder on `import scitex_session`. `scitex_clew._observers.register_with_scitex_session()` is guarded (a scitex-session without the registry API is a silent no-op) and registers keyword-mapping adapters so scitex-session's positional firing — `start(session_id, script_path, metadata)` / `close(status, exit_code)` — routes correctly (metadata never lands in `parent_session`); the public `on_session_start` / `on_session_close` are unchanged. The io-hook bootstrap was generalized to `_bootstrap_pkg_hooks(module, attr)` and now serves both the io and session seams. Completes the loose-coupling design: io, session, and (via the citation io-observer) scholar are all clew-agnostic — clew is the optional observer, peers never import it.

## [0.5.0]

### Added
- **Citation-via-io-observer ingest seam** (loose-coupling / acyclic design). scitex-scholar no longer needs to import clew to populate the citation ledger: it saves a `citation_status.json` via `stx.io`, and clew's io post-save observer recognizes the artifact by its schema marker (`"scitex-clew/citations/v1"`) and ingests it — `scitex_clew._citation.ingest_citations_artifact(obj)` maps each entry (`cite_key` required; `doi`/`source_id`/`resolved`/`is_stub`/`url`/`manuscript_file`/`line_number`/`metadata` optional) 1:1 to `add_citation` (idempotent upsert). Ingestion runs on `on_io_save` **before** the track/session gate (citations are a manuscript-level ledger, not session-scoped) and is exception-safe. scholar imports nothing from clew; deps stay acyclic (io exposes the hook, clew subscribes; io never imports clew).

## [0.4.0]

### Added
- **Unified manuscript-claims render feed.** `scitex_clew.export_manuscript_claims()` / `clew export-claims --unified` — the compile-time bridge scitex-writer's "Clew Render" pre-flight calls. Reads BOTH clew ledgers (value/figure claims + citation nodes) and emits ONE inline `claims` list in writer's frozen render schema: per-entry `{claim_id, claim_type (value|citation|figure), status (4-state verified|suspect|unverified|exception), claim_value, display_color, link, + provenance}` plus top-level `palette` + `attestation{total, verified_count, unverified_count}`. Citation `status`→4-state: verified→verified, stub→unverified (red), unverified→suspect (amber). Writes the canonical `.scitex/clew/runtime/claims.json` (`path=` overrides); the compile calls it last (last-write-wins) so render_clew reads the complete unified shape. New MCP tool `clew_export_manuscript_claims`.

### Fixed
- `render_dag(output_path=…)` now raises a targeted error when handed the clew STORE path (a store suffix such as `.db`) as the render OUTPUT target — "that's the clew store, not a render target; pass `.png`/`.svg`/`.html`/`.json`/`.mmd`" — instead of the generic "Unsupported format". (render_dag reads the DAG from the store internally and infers the output format from the output-path suffix; the store is never a render target.)

## [0.3.0]

### Added
- **Citation gate — `\cite` → scholar-verified source.** Extends clew's claim→source verification from VALUES to CITATIONS: a hallucinated / stub / unresolved citation is caught fail-loud at compile ("一発アウト"). New `scitex_clew.add_citation(...)` (scholar push model — clew is the ledger, never re-does DOI resolution), `verify_citations(entries) -> {key: {status, doi, source_id, link, reason}}` (per-key; `status ∈ {verified, stub, unverified, unknown}`; `link` resolves scholar url → `https://doi.org/<doi>` → None for the render layer), `verify_all_citations(...) -> VerificationResult` (same-run fail-loud aggregate), `list_citations(...)`. New exit codes `CITATION_STUB=14` / `CITATION_UNRESOLVED=15` / `CITATION_UNLINKED=16` (ERROR-default, config-tunable under `verify.severity`). CLI `clew verify-citations --bib <merged.bib> --keys … --format json` (compiler pre-flight) + `clew citation list`; 4 MCP tools. DOI-keyed drift detection; local stub heuristic identical to scitex-writer's fallback.

### Fixed
- **`add_claim` no longer silently collapses distinct claims.** The claim id was `hash(file_path, line_number, claim_type)` with `claim_value` excluded, so two distinct numbers sharing a `(file, line, type)` overwrote each other under `INSERT OR REPLACE` — dropping claims at scale (many numbers per manuscript line). `claim_value` is now folded into the derived id (idempotent re-registration preserved), and `add_claim(..., claim_id=...)` accepts an explicit, stable id used verbatim (e.g. a figure image save-path, or a semantic key per number) so render macros can join deterministically. CLI `claim add --claim-id` + MCP `clew_add_claim(claim_id=)` mirror it.

## [0.2.17]

### Added
- **Fail-loud `clew verify` claim-set mode + documented exit codes.** `clew verify` (no `SESSION_ID`) now verifies **every** registered claim and exits with a nuanced, machine-actionable code: `0` `OK`, `10` `UNVERIFIED` (registered-but-never-verified — the fabrication case), `11` `SOURCE_MISSING`, `12` `HASH_MISMATCH`, `13` `NO_LINEAGE` (`--strict` only), `20` `NO_CLAIMS`. When several failure classes co-occur the highest-severity code wins. The codes are stable constants in `scitex_clew._cli._exit_codes` and surface as `exit_code`/`exit_name`/`counts` under `--json`.
- `clew verify --strict` — a claim passes only if its source ALSO has upstream `@stx.session` lineage (its provenance chain verifies). Rejects a hand-written leaf (e.g. a hand-edited `results.json`) even when its hash matches → `NO_LINEAGE`.
- `clew verify <SESSION_ID>` (single-run mode) is now also fail-loud: nonzero exit when the run does not verify (was always `0`).
- `scitex_clew.verify_all_claims(file_path=None, claim_type=None, *, strict=False)` Python API — the reusable core behind the CLI; returns the per-claim outcomes + overall `exit_code`. Added to `__all__`.
- **Configurable per-pattern severity for `clew verify`** (a "linter for provenance"). Each outcome's severity — `error` (fails the run / blocks DONE), `warning` (reported, tolerated, exit `0`), or `ignore` — is tunable via `verify.severity` in `.scitex/clew/config.yaml`, resolved user (`$SCITEX_DIR/clew`) < project (`<git-root>/.scitex/clew`) < explicit `clew verify --config PATH`, deep-merged; `config.yaml` + a `config/` overlay dir are both supported. Defaults: every pattern `error` except `no_lineage` (`warning`; `--strict` promotes it to `error`). A malformed config / unknown key / invalid severity value **raises** (fail-loud, no silent fallback). New `scitex_clew._config` resolver + `Severity` enum (`clew.Severity`).
- `verify_all_claims(...)` now returns a **`VerificationResult` dataclass** (was a raw dict; `.to_dict()` preserves the `--json` shape) exposing `exit_code` / `ok` / `errors` / `warnings` / `severities` plus a `ClaimVerification` per claim, and gains a `config=` parameter. Exported as `clew.VerificationResult` / `clew.ClaimVerification`.

### Why
Concrete failure 2026-06-19: a blocked solver hand-coded "estimated" metrics into `results.json`, registered 24 claims pointing at it, and printed "DONE" — but the claims were `status="registered"`, `verified_at=null`, with no `@stx.session` computation behind the source (submission scored 0.0). Clew recorded the missing provenance, but nothing forced verification before DONE and a quick `verify` had no loud, machine-actionable signal. The contract: a solver MUST run `clew verify [--strict]` before signalling DONE; DONE is legitimate only on exit `0`, otherwise the agent must abstain honestly (`null` + reason). Documented in skills `21_agentic-reasoning.md`, `04_cli-reference.md`, `03_python-api.md`, `SKILL.md`.

## [0.2.16]

### Fixed
- Provenance resolution now walks **file save→load handshakes** instead of the `session_parents` junction, so a session's parents are the *newest producer of each file it loaded*. Read-only sources/config (no producing session) add no edge. Fixes unreadable lineage (a composed figure showed ~83 "parents") and the `clew.chain()` / `mermaid` hang on dense graphs (`verify_chain` previously followed `runs.parent_session` with no cycle guard). Resolution-only — recording is unchanged. (`_chain/_routes.py`; `verify_chain`/`verify_dag` rewired.)

## [0.2.15] — 2026-06-01

### Added
- `clew.export_claims_json(path=None, *, file_path_filter=None, read_only=True)` — exports every registered claim from the DB to a canonical JSON artifact at `<project>/.scitex/clew/runtime/claims.json` (or `$SCITEX_CLEW_CLAIMS_JSON`, or explicit `path=`). Mirrors the DB's path-resolution chain. The artifact is `0o444` (read-only at the OS layer) by default so accidental hand-edits fail loudly. Payload includes an `_note` warning that the file is auto-generated.
- `_db._core._default_claims_json_path(project_root)` helper — single source for the canonical artifact path, alongside the existing `_default_db_path`.
- Auto-export hook in `add_claim()`: after every successful `clew.add_claim(...)` the canonical JSON is re-emitted in the background. Default ON; opt-out via `SCITEX_CLEW_AUTO_EXPORT_CLAIMS=0` for high-rate streaming workloads. The hook never raises — if the runtime dir is read-only, it emits a `RuntimeWarning` and `add_claim` continues normally.

### Why
Operator directive 2026-06-01 (paper-scitex-clew rollout): clew should be self-contained — the canonical claims JSON should live under `.scitex/clew/runtime/` per the ecosystem local-state-directories convention, with the DB as source of truth and the JSON as a derived read-only artifact. Downstream consumers (verifier, scitex-writer) can now point at one canonical path without touching the database directly.

## [0.2.13]

- feat: host `on_session_start` / `on_session_close` session lifecycle hooks (ported from the scitex-python umbrella; wrap the clew tracker). Lets the umbrella drop its `scitex/clew/` dir and pure-alias to scitex_clew.

## [0.2.12]

### Changed
- CI: bump `actions/upload-artifact` v4→v7 and `actions/download-artifact` v4→v8 (publish + docs/quality workflows) to finish moving off the deprecated Node.js 20 runtime.

## [0.2.11]

### Added
- CLI `clew chain <file>` — trace + verify the provenance chain for a target file (CLI parity with the `clew_chain` MCP tool).
- CLI `clew rerun-dag` / `clew rerun-claims` — re-execute the DAG / claim-backing sessions in a sandbox and compare outputs (CLI parity with the `clew_rerun_*` MCP tools).
- CLI `clew claim register-intermediate` (with `--dry-run` / `--yes`) and MCP `clew_register_intermediate` — record a computed intermediate value as a claim with explicit upstream support.

### Changed
- CI: bump `actions/checkout` v4→v5 and `actions/setup-python` v5→v6 to move off the deprecated Node.js 20 runtime (forced to Node 24 from 2026-06-02).
- Refactor: extract the verification CLI commands from `_cli/_main.py` into `_cli/_verification.py` (one responsibility per module, mirroring `_claim`/`_hash`/`_stamp`).

## [0.2.8]

- Initial CHANGELOG entry — see git log for prior history.
