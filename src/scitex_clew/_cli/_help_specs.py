"""Structured CLI help using the public Dev CliHelp protocol.

Command callbacks, options and examples retain their original contracts.
"""

from scitex_dev.ecosystem import CliHelp, Example

CLI_HELP = {
    "verify_citations_cmd": CliHelp(
        summary="Verify manuscript \\cite keys against the clew citation ledger.",
        description=(
            "Exit 0 iff every key is ``verified``; otherwise the aggregate fail-loud\nexit code (CITATION_STUB=14 / CITATION_UNRESOLVED=15 / CITATION_UNLINKED=16,\nor HASH_MISMATCH on drift). The compiler gates the build on this code.",
        ),
        examples=(
            Example("{prog} verify-citations --bib merged.bib --json", ""),
            Example(
                "{prog} verify-citations --bib merged.bib --keys Berens2009,Foo2020", ""
            ),
        ),
    ),
    "citation": CliHelp(
        summary="Citation-node operations (list / verify \\cite -> scholar source).",
        examples=(Example("{prog} citation list", ""),),
    ),
    "citation_list": CliHelp(
        summary="List registered citation nodes.",
        examples=(
            Example("{prog} citation list", ""),
            Example("{prog} citation list --status stub --json", ""),
        ),
    ),
    "citation_register": CliHelp(
        summary="Check each cited entry against the work its DOI names and register it.",
        description=(
            "Records a citation claim per key: the bib entry (file + SHA-256) and the\n"
            "resolution record (the DOI resolves through an offline resolver, and the\n"
            "record's title, first author and year match the entry). verified = resolves\n"
            "and matches; suspect = no DOI or not checkable offline; failed = does not\n"
            "resolve, differs, or the entry is gone.",
        ),
        examples=(
            Example("{prog} citation register --bib refs.bib --keys smith2020,doe2021", ""),
            Example(
                "{prog} citation register --bib refs.bib --keys smith2020 --resolver off --dry-run",
                "",
            ),
        ),
    ),
    "claim": CliHelp(
        summary="Manuscript-claim operations (add / list / verify / remove / supersede).",
        examples=(Example("{prog} claim list", ""),),
    ),
    "claim_add": CliHelp(
        summary="Register a claim linking a manuscript assertion to the verification chain.",
        examples=(
            Example(
                "{prog} claim add --file-path paper.tex --type statistic --value 'p=0.003'",
                "",
            ),
            Example(
                "{prog} claim add --file-path paper.tex --type figure --line-number 42 --dry-run",
                "",
            ),
            Example(
                "{prog} claim add --file-path paper.tex --type value --value 0.91 "
                '--source-file results.json --source-keys \'{"pointer": "/test/auc"}\'',
                "",
            ),
        ),
    ),
    "claim_list": CliHelp(
        summary="List registered claims with optional filters.",
        examples=(
            Example("{prog} claim list", ""),
            Example(
                "{prog} claim list --file-path paper.tex --type statistic --json", ""
            ),
            Example("{prog} claim list --file-path-prefix /old/manuscripts/", ""),
        ),
    ),
    "claim_verify": CliHelp(
        summary="Verify a specific claim (by claim_id or 'file.tex:L42').",
        description=(
            "Exit 0: `clew verify` passes this claim. 10: it fails it (see `outcome`).\n1: there is no such claim.",
        ),
        examples=(
            Example("{prog} claim verify <claim_id>", ""),
            Example("{prog} claim verify paper.tex:L42 --json", ""),
        ),
    ),
    "claim_register_intermediate": CliHelp(
        summary="Register a computed intermediate value as a claim in the DAG.",
        examples=(
            Example("{prog} claim register-intermediate --name n_sig_pathways \\", ""),
        ),
    ),
    "claim_remove": CliHelp(
        summary="Hard-delete a claim (or bulk-delete by path prefix).",
        description=(
            "Provide either a positional CLAIM_ID_OR_LOCATION (a claim_id, a\nlocation string like 'paper.tex:L42', or a bare file path), OR\n``--file-path-prefix`` to remove all claims under a path root.\nThese are mutually exclusive.",
            "Without ``-y/--yes`` the command refuses to act (no interactive\nprompts).  Use ``--dry-run`` to preview without deleting.",
        ),
        examples=(
            Example("{prog} claim remove claim_abc123 -y", ""),
            Example("{prog} claim remove paper.tex:L42 -y", ""),
            Example("{prog} claim remove --file-path-prefix /old/papers/ -y", ""),
            Example("{prog} claim remove claim_abc123 --dry-run", ""),
        ),
    ),
    "claim_supersede": CliHelp(
        summary="Soft-retire a claim (keeps audit trail; excluded from verify gate).",
        description=(
            "Superseded claims are excluded from ``clew verify`` and the default\n``clew claim list`` view but remain in the DB for audit purposes.",
            "Provide either a positional CLAIM_ID_OR_LOCATION (a claim_id, a\nlocation string like 'paper.tex:L42', or a bare file path), OR\n``--file-path-prefix`` to supersede all claims under a path root.\nThese are mutually exclusive.",
            "Bulk operations (``--file-path-prefix``) require ``-y/--yes``; no\ninteractive prompts are shown.",
        ),
        examples=(
            Example("{prog} claim supersede claim_abc123", ""),
            Example("{prog} claim supersede paper.tex:L42", ""),
            Example("{prog} claim supersede --file-path-prefix /old/papers/ -y", ""),
        ),
    ),
    "show-origin": CliHelp(
        summary="Say where a number in the text comes from, or that it is not known.",
        description=(
            "ASKED is a claim id or the number as written. Shows every registered\nclaim that holds it: source file, script, and the state the Live Paper\nshows. Exits 1 when no registered claim holds it.",
        ),
        examples=(
            Example("{prog} show-origin 31.9", ""),
            Example("{prog} show-origin 31.9 --document paper/results.tex --json", ""),
        ),
    ),
    "claim_diff": CliHelp(
        summary="Show which scripts and files differ from an earlier claim graph.",
        description=(
            "Compares the claim graph of today with the one of an earlier source of the\nsame claim, by path and recorded hash. Nothing is executed. ``--against``\nnames an earlier claims.json, such as the one committed with the first\nsubmission; without it the last source the author accepted is used.",
            "``-`` removed, ``+`` added, ``~`` changed.",
        ),
        examples=(
            Example("{prog} claim diff claim_abc123", ""),
            Example("{prog} claim diff claim_abc123 --against submitted/claims.json", ""),
        ),
    ),
    "claim_confirm_source": CliHelp(
        summary="Accept that a claim's value now comes from another script.",
        description=(
            "``clew verify`` reports a claim that was registered again with a value\nfrom another script. It says which script it was and which it is. This\ncommand ends the notice; whether the new script is right is the author's\ndecision.",
        ),
        examples=(Example("{prog} claim confirm-source claim_abc123", ""),),
    ),
    "estimate": CliHelp(
        summary="Pre-flight runtime/success estimate for a script or target file.",
        description=(
            "SCRIPT_OR_TARGET can be:",
            "\x08\n  - a Python script path  (estimates that script directly)\n  - a target output file  (resolved to its producing script via the DB)",
            "Shows p50/p90 runtime, success rate, typical #outputs, and a heavy-job\nwarning when the estimated p90 runtime exceeds 5 minutes.",
            "Match tiers:",
            "\x08\n  exact_hash   — script unchanged since last run (most reliable)\n  path_history — script changed; using path-matched history (annotated)\n  unknown      — no prior runs; cannot estimate",
        ),
        examples=(
            Example("{prog} estimate scripts/train.py", ""),
            Example("{prog} estimate results/fig1.png", ""),
            Example("{prog} estimate scripts/train.py --json", ""),
        ),
    ),
    "export_claims": CliHelp(
        summary="Regenerate the claims.json artifact (per-claim, or --unified render feed).",
        examples=(
            Example("{prog} export-claims", ""),
            Example("{prog} export-claims --unified", ""),
            Example(
                "{prog} export-claims --unified --path build/claims.json --json", ""
            ),
        ),
    ),
    "export_hints": CliHelp(
        summary="Regenerate the manuscript-hints.json artifact (schema manuscript-hints/1).",
        examples=(
            Example("{prog} export-hints", ""),
            Example("{prog} export-hints --path build/hints.json --json", ""),
        ),
    ),
    "export_evidence": CliHelp(
        summary="Write the claims' evidence report (live-paper evidence-report 1.7.0).",
        examples=(
            Example("{prog} export-evidence --out report.json", ""),
            Example("{prog} export-evidence --out - --claim auc", ""),
            Example("{prog} export-evidence --out report.json --with-drawings", ""),
            Example(
                "{prog} export-evidence --project-root ../paper --out report.json --json",
                "",
            ),
        ),
    ),
    "export_live_paper": CliHelp(
        summary="Write a Live Paper bundle: manuscript, claims, evidence, figures.",
        examples=(
            Example(
                "{prog} export-live-paper --manuscript paper/manuscript.pdf --out bundle",
                "",
            ),
            Example(
                "{prog} export-live-paper --manuscript manuscript.pdf --out bundle --no-claims",
                "",
            ),
            Example(
                "{prog} export-live-paper --manuscript manuscript.pdf --out bundle --strict",
                "",
            ),
            Example(
                "{prog} export-live-paper --manuscript paper/01_manuscript/manuscript.pdf "
                "--supplementary paper/02_supplementary/supplementary.pdf --out bundle",
                "",
            ),
        ),
    ),
    "hash_file": CliHelp(
        summary="Print the full SHA-256 hex digest of a file.",
        examples=(
            Example("{prog} hash-file results/data.csv", ""),
            Example("{prog} hash-file results/data.csv --json", ""),
        ),
    ),
    "execute_notebook_cmd": CliHelp(
        summary="Execute a notebook headless, top to bottom (needs nbclient).",
        examples=(
            Example("{prog} execute-notebook notebooks/analysis.ipynb", ""),
            Example(
                "{prog} execute-notebook notebooks/analysis.ipynb --cwd notebooks", ""
            ),
        ),
    ),
    "hash_directory": CliHelp(
        summary="Print SHA-256 of every file in a directory (one per line by default).",
        examples=(
            Example("{prog} hash-directory results/", ""),
            Example("{prog} hash-directory results/ --pattern '*.csv' --json", ""),
        ),
    ),
    "recover_journals": CliHelp(
        summary="Replay the recording journals of runs whose process was killed.",
        description=(
            "A session queues its file rows and also appends them to a journal\n"
            "($SCITEX_DIR/clew/journal/<host>/). A process killed before it closed\n"
            "(SIGKILL, OOM, a harness timeout) leaves its journal behind; this writes\n"
            "its rows, records its captured inputs, binds producers and closes the\n"
            "run as 'killed'. Idempotent. Every clew command and session start\n"
            "already does this quietly.",
        ),
        examples=(
            Example("{prog} recover-journals", ""),
            Example("{prog} recover-journals --dry-run --json", ""),
        ),
    ),
    "list_python_apis": CliHelp(
        summary="List Python APIs (scitex-clew public API tree).",
        description=(
            "Shows modules [M], classes [C], functions [F], and variables [V]\nwith signatures and optional docstrings.",
        ),
        examples=(
            Example("{prog} list-python-apis", ""),
            Example("{prog} list-python-apis -v", ""),
            Example("{prog} list-python-apis -vv", ""),
            Example("{prog} list-python-apis -vvv", ""),
            Example("{prog} list-python-apis --json", ""),
        ),
    ),
    "main": CliHelp(
        summary="clew - Hash-based reproducibility verification for scientific pipelines.",
        description=(
            "\x08\nConfiguration precedence (highest -> lowest):\n  1. Explicit command-line flags (e.g. --strict, --json)\n  2. --config PATH (an explicit config file, or a .scitex/clew scope dir)\n  3. Project scope: <git-root>/.scitex/clew/config.yaml\n  4. User scope:    ~/.scitex/clew/config.yaml  ($SCITEX_DIR relocates the root)\n  5. Built-in defaults\nWithin one scope, config.yaml is the base; config/*.yaml deep-merge on top.",
        ),
        examples=(
            Example("{prog} --help", ""),
            Example("{prog} --json hash-file results/data.csv", ""),
        ),
        version_of="scitex-clew",
    ),
    "mcp": CliHelp(
        summary="MCP (Model Context Protocol) server commands.",
        examples=(Example("{prog} mcp list-tools", ""),),
    ),
    "list_tools": CliHelp(
        summary="List available MCP tools.",
        description=(
            "\x08\nVerbosity levels:\n  (none)  Tool names only\n  -v      Full signatures\n  -vv     Signatures + first line of description\n  -vvv    Signatures + full description",
        ),
        examples=(
            Example("{prog} mcp list-tools", ""),
            Example("{prog} mcp list-tools -vv", ""),
            Example("{prog} mcp list-tools --json", ""),
        ),
    ),
    "start_server": CliHelp(
        summary="Start the scitex-clew MCP server.",
        examples=(
            Example("{prog} mcp start", ""),
            Example("{prog} mcp start --dry-run", ""),
        ),
    ),
    "install": CliHelp(
        summary="Show installation instructions for MCP server integration.",
        examples=(
            Example("{prog} mcp install", ""),
            Example("{prog} mcp install --dry-run", ""),
        ),
    ),
    "doctor": CliHelp(
        summary="Check MCP server dependencies and configuration.",
        description=("Exit 0: the server can start. 10: it cannot.",),
        examples=(Example("{prog} mcp doctor", ""),),
    ),
    "keygen_cmd": CliHelp(
        summary="Generate an Ed25519 signing keypair.",
        description=(
            "Writes the PRIVATE key (0600) to --key/$SCITEX_CLEW_SIGNING_KEY/~/.scitex/clew/\nsigning.key — keep it OFF the repo tree and BACK IT UP — and the PUBLIC key to\nsigned/signing.pub — COMMIT that so the gate can verify.",
            "Without --passphrase whoever can read the private key file can sign with it.\nA project that already has a public key keeps it: see `clew change-key`.\nOne private key can sign several projects: --use writes its public key into the\nnext one.",
        ),
        examples=(
            Example("{prog} keygen", ""),
            Example("{prog} keygen --key ~/.keys/clew-signing.key", ""),
            Example("{prog} keygen --passphrase", "asked for twice at the terminal"),
            Example(
                "{prog} keygen --use ~/.scitex/clew/signing.key",
                "the same key in your next project",
            ),
        ),
    ),
    "change_key_cmd": CliHelp(
        summary="End the project's signing key and put a new one in its place.",
        description=(
            "Makes a private key ~/.scitex/clew/signing-<id>.key, writes the end of the\nold public key into signed/keys.json and puts the new one into\nsigned/signing.pub. Lists signed with the old key no longer count: check them\nand sign them again. A change that stopped half-way is finished by running the\ncommand again.",
            "Without --passphrase whoever can read the private key file can sign with it.",
        ),
        examples=(
            Example("{prog} change-key --reason 'new laptop'", ""),
            Example(
                "{prog} change-key --reason 'new laptop' --use ~/.scitex/clew/signing-<id>.key",
                "the same new key in a second project",
            ),
        ),
    ),
    "sign_cmd": CliHelp(
        summary="Sign a source/exception MANIFEST with the private key.",
        description=(
            "MANIFEST defaults to the resolved sources manifest. Signs the canonical form\n(pretty-JSON minus the signature, sort_keys) and writes the manifest back in\nthat same canonical serialization with the signature attached.",
            "Uses the private key on this machine that belongs to the project's current\npublic key, unless --key or $SCITEX_CLEW_SIGNING_KEY names one. A key that\nended is refused.",
        ),
        examples=(
            Example("{prog} sign", ""),
            Example("{prog} sign .scitex/clew/sources.json", ""),
        ),
    ),
    "verify_signatures_cmd": CliHelp(
        summary="Verify a MANIFEST's signature against the committed public key (fail-loud).",
        description=(
            "Exit 0 iff the signature is present AND made with a current key of the\nproject; nonzero otherwise (unsigned, signed with a key that ended, or a\nsignature that fits no known key). MANIFEST defaults to the resolved sources\nmanifest.",
            "Inside a git repository it also names the first commit that holds exactly\nthis file. That date does not change the result.",
        ),
        examples=(
            Example("{prog} verify-signatures", ""),
            Example("{prog} verify-signatures --json", ""),
        ),
    ),
    "skills_group": CliHelp(
        summary="Agent-facing skills bundled with scitex-clew.",
        examples=(
            Example("{prog} dev skills list", ""),
            Example("{prog} dev skills get 01_installation", ""),
            Example("{prog} dev skills install", "→ ~/.scitex/dev/skills/scitex-clew/"),
            Example(
                "{prog} dev skills install --claude-symlink",
                "also expose to ~/.claude/skills/scitex/",
            ),
        ),
    ),
    "skills_list": CliHelp(
        summary="List skill files bundled with this package.",
        examples=(
            Example("{prog} dev skills list", ""),
            Example("{prog} dev skills list --json", ""),
        ),
    ),
    "skills_get": CliHelp(
        summary="Print the contents of a skill file by NAME (e.g. `01_installation`).",
        examples=(
            Example("{prog} dev skills get 01_installation", ""),
            Example("{prog} dev skills get 02_quick-start --json", ""),
        ),
    ),
    "skills_install": CliHelp(
        summary="Install this package's skills into a target directory.",
        description=(
            "\x08\nDefault: symlink the entire `_skills/scitex-clew/` dir to\n~/.scitex/dev/skills/scitex-clew/ so add/rename/delete in\nsource propagates immediately.",
        ),
        examples=(
            Example("{prog} dev skills install", ""),
            Example("{prog} dev skills install --claude-symlink", ""),
            Example(
                "{prog} dev skills install --no-link --dest /tmp/scitex-clew-skills", ""
            ),
        ),
    ),
    "register_source_cmd": CliHelp(
        summary="Register FILE(s) as trusted sources (idempotent; hash-pinned).",
        description=(
            "Computes each file's sha256 and writes/updates a {path, sha256} entry in the\nmanifest (default: the resolved signed/sources.json). Re-registering a path\nupdates its hash. Paths may be given as arguments and/or via\n--from-list <file> (one path per line; # comments + blank lines skipped) —\nso a human-editable path list compiles straight into the signable JSON\nmanifest. The sanctioned human WRITE path — verify/export never write it.",
        ),
        examples=(
            Example("{prog} register-source data/raw.csv", ""),
            Example("{prog} register-source a.csv b.csv --json", ""),
        ),
    ),
    "list_sources_cmd": CliHelp(
        summary="List registered sources with a validity check (OK / TAMPERED / MISSING).",
        description=(
            "This is a query and exits 0 whatever it finds;\n`clew verify` fails a claim that no usable source grounds (exit 17).",
        ),
        examples=(
            Example("{prog} list-sources", ""),
            Example("{prog} list-sources --json", ""),
        ),
    ),
    "unregister_source_cmd": CliHelp(
        summary="Remove FILE(s) from the registered-source manifest (idempotent).",
        examples=(Example("{prog} unregister-source data/raw.csv", ""),),
    ),
    "grounding_cmd": CliHelp(
        summary="Per-claim grounding verdict for CLAIM_LOCATION (claim_id or file.tex:L42).",
        description=(
            "This is a query and exits 0 whatever it finds;\n`clew claim verify` and `clew verify` fail a claim that is not grounded.",
            "Thin CLI wrapper around ``scitex_clew.is_claim_grounded`` — richer than a\nbare pass/fail bit: reports WHY (``reason``), the matched registered\nsource (if any), and an actionable ``fix_hint``. This is the primitive a\nlive inline editor (e.g. scitex-writer's SSOT paper editor) polls per\nclaim.",
        ),
        examples=(
            Example("{prog} grounding claim_abc123", ""),
            Example("{prog} grounding paper.tex:L42 --workdir ./paper --json", ""),
        ),
    ),
    "stamp": CliHelp(
        summary="Record a temporal stamp (root hash + ISO-8601 timestamp).",
        examples=(
            Example("{prog} stamp", ""),
            Example("{prog} stamp --backend rfc3161 --service-url <tsa-url>", ""),
            Example("{prog} stamp --session-ids id1,id2 --json", ""),
        ),
    ),
    "list_stamps": CliHelp(
        summary="List recorded stamps.",
        examples=(
            Example("{prog} list-stamps", ""),
            Example("{prog} list-stamps --limit 100 --json", ""),
        ),
    ),
    "check_stamp": CliHelp(
        summary="Verify a stamp (or the latest if STAMP_ID is omitted).",
        description=(
            "Exit 0: the stamped runs are recorded as they were. 10: they are not.\n1: there is no such stamp.",
        ),
        examples=(
            Example("{prog} check-stamp", ""),
            Example("{prog} check-stamp <stamp_id> --json", ""),
        ),
    ),
    "gate_completeness_cmd": CliHelp(
        summary="Assert a strict 1:1 correspondence between a submission and grounded claims.",
        description=(
            "Loads --submission (a {question_id: claim_id} JSON) and checks it against\nclew's GROUNDED claim_ids. Exits 0 when the correspondence is exactly 1:1;\nexits 1 with the failure report on any missing / orphan / cardinality\nviolation, and 10 when there is neither an answer nor a grounded claim.",
        ),
        examples=(
            Example("{prog} gate-completeness --submission answers.json", ""),
            Example("{prog} gate-completeness --submission answers.json --json", ""),
        ),
    ),
    "status": CliHelp(
        summary="Git-status-like overview of verification state.",
        examples=(
            Example("{prog} status", ""),
            Example("{prog} status --json", ""),
        ),
    ),
    "list_runs": CliHelp(
        summary="List tracked runs.",
        examples=(
            Example("{prog} list-runs", ""),
            Example("{prog} list-runs --status success --limit 10 --json", ""),
        ),
    ),
    "verify": CliHelp(
        summary="Verify registered claims (no arg) or a specific run (SESSION_ID).",
        description=(
            "\x08\nFAIL-LOUD EXIT CODES (claim-set mode — the agent contract):\n  0   OK              every registered claim is source-verified\n  10  UNVERIFIED      claim(s) registered but never verified (fabrication)\n  11  SOURCE_MISSING  a claim's source file is gone\n  12  HASH_MISMATCH   a claim's source changed since registration\n  13  NO_LINEAGE      --strict: source has no @stx.session lineage\n  17  UNSOURCED       link-verified but ungrounded (no registered source);\n                      only when the source gate is active (a manifest exists)\n  18  STALE_LINEAGE   recorded lineage no longer holds (upstream input\n                      changed / a run in it failed) — default and --strict\n  19  VERIFY_ERROR    verification could not complete — never reported OK\n  20  NO_CLAIMS       no claims registered — nothing to verify\n  21  VALUE_MISMATCH  claim value differs from the value at its source locator\n  22  EXTERNAL_MISSING lineage reads a file outside the project that is\n                      absent on this machine (restore it at its path; not stale)\n  23  ENV_NOT_REPRODUCIBLE a distribution the lineage imported is not\n                      reproducible from the record (local build / edited after\n                      install / other content here) — --strict; else a warning\n  24  VALUE_UNCHECKED a stated value has no source_keys and no unique match\n                      in its source — warning; an error under --strict\n  25  EXCEPTION       the lineage passes through a hand-declared step (an\n                      offline run ingested from a manifest) — a warning, also\n                      under --strict; an error with --fail-on-exception\n  26  SUPPORT_FAILED  a claim this one rests on fails (named, with its path)\n  27  SUPPORT_MISSING a support names nothing registered\n  28  CLAIM_CYCLE     the claim's supports lead back to itself\n  29  UNSUPPORTED     --require-support TYPE: a claim of TYPE has no supports\n  31  CHILD_PROCESS_UNRECORDED a run behind the claim started another\n                      program and the files it read were not recorded —\n                      a warning; an error under --strict\n  32  READ_UNRECORDED a run behind the claim read a file that could not be\n                      recorded — a warning; an error under --strict\n  33  LINT_ERROR      --lint: the linter found an error in a file behind a\n                      claim, or could not check the project — a warning;\n                      an error under --strict",
            "A solver MUST run ``clew verify [--strict]`` before signalling DONE.\nDONE is legitimate ONLY on exit 0; any nonzero code means the agent\nmust abstain honestly (null + reason) instead of claiming success.",
        ),
        examples=(
            Example("{prog} verify", "verify ALL registered claims"),
            Example("{prog} verify --strict", "also require @stx.session lineage"),
            Example("{prog} verify <session_id>", "verify one run, fail loud"),
            Example(
                "{prog} verify --strict --fail-on-exception",
                "also refuse hand-declared (offline) steps on a lineage",
            ),
            Example(
                "{prog} verify --strict --lint",
                "also run the linter; an error in a file behind a claim fails",
            ),
            Example("{prog} verify --json", ""),
        ),
    ),
    "stats": CliHelp(
        summary="Database statistics.",
        examples=(
            Example("{prog} show-stats", ""),
            Example("{prog} show-stats --json", ""),
        ),
    ),
    "dag": CliHelp(
        summary="Verify the DAG for one or more targets, every claim, or the whole project.",
        description=(
            "Without --target and --claims, every output recorded in the project is\nchecked.",
            "\x08\nEXIT CODES:\n  0   the check passed\n  10  it failed, or no recorded run wrote the file(s)\n  20  --claims: no claim is registered",
        ),
        examples=(
            Example("{prog} dag", "the whole project"),
            Example("{prog} dag --target results/foo.csv --json", ""),
            Example("{prog} dag --claims --strict --json", ""),
        ),
    ),
    "chain": CliHelp(
        summary="Verify the provenance chain that produced a target file.",
        description=(
            "Walks backwards through every upstream session that contributed to\nTARGET_FILE and re-hashes each one.",
            "\x08\nEXIT CODES:\n  0   every run holds\n  10  one does not, or no recorded run wrote the file\n  1   the file does not exist",
        ),
        examples=(
            Example("{prog} chain results/fig1.png", ""),
            Example("{prog} chain results/fig1.png --json", ""),
        ),
    ),
    "prune": CliHelp(
        summary="Prune the provenance graph to the runs and files on a path to the target.",
        description=(
            "This is a query and exits 0 whatever it finds;\n`clew chain FILE --minimal` checks the pruned graph of a file.",
            "\x08\nLEVELS:\n  0  run-level closure: every input/output of every ancestor run\n  1  on-path (default): drop sibling outputs, their consumers, and\n     runs/files on no path to the target; ALL inputs of a kept run stay\n     (Clew cannot see inside a run without instrumentation)\n  2  also honour per-output derived_from declarations where a tool\n     recorded them (falls back to level 1 per run otherwise)",
            "TARGETS may be files, claim ids, or paper.tex:L42 claim locations.\nSeveral targets give one graph: the claim graph. --all-claims, or '*' in\nquotes, gives the graph of the whole paper; 'e1_*' selects claims by id.\nA sentence is followed to the claims it rests on.",
            "Known in the literature as provenance/program slicing; `clew slice`\nis the deprecated name of this command.",
        ),
        examples=(
            Example("{prog} prune results/fig1.png", ""),
            Example("{prog} prune claim_0123abcd --json", ""),
            Example(
                "{prog} prune results/fig1.png --compare", "node/edge counts per level"
            ),
            Example("{prog} prune --all-claims", "one graph for the whole paper"),
            Example(
                "{prog} prune 'e1_*' --exclude e1_recall", "choose claims by id or pattern"
            ),
        ),
    ),
    "rerun_dag": CliHelp(
        summary="Re-execute the DAG in a sandbox and compare outputs (slow, thorough).",
        description=(
            "Originals are never overwritten.",
            "\x08\nEXIT CODES:\n  0   every run was reproduced\n  10  one was not, or nothing was run",
        ),
        examples=(
            Example("{prog} rerun-dag", ""),
            Example(
                "{prog} rerun-dag --target results/fig1.png --timeout 600 --json", ""
            ),
        ),
    ),
    "rerun_claims": CliHelp(
        summary="Re-execute every claim-backing session in a sandbox and compare.",
        description=(
            "\x08\nEXIT CODES:\n  0   every run was reproduced\n  10  one was not, or nothing was run\n  20  no claim is registered (for the given filters)",
        ),
        examples=(
            Example("{prog} rerun-claims", ""),
            Example("{prog} rerun-claims --type statistic --json", ""),
        ),
    ),
    "mermaid": CliHelp(
        summary="Generate Mermaid DAG diagram or static image.",
        description=(
            "\x08\nDAG-scoping options scope large provenance graphs to manageable subgraphs:\n  --target FILE      restrict to FILE's upstream cone\n  --grouper NAME     collapse related nodes (directory/pattern/etc.)\n  --no-files         session-to-session edges only (fewest nodes)\n  --max-depth N      limit traversal depth",
            "When --format mermaid (default), output is identical to the historical\ntext-only behaviour.  When --format png|svg, a static image is written\nvia matplotlib (no mmdc / headless Chrome required).",
            "When --claims is combined with scoping options, the claims-based DAG is\nbuilt first and then the scoping options are applied.\nNote: --target is only honoured in multi-target / direct mode;\nin claims-only mode the full claims DAG is built.",
        ),
        examples=(
            Example("{prog} print-mermaid > dag.mmd", ""),
            Example("{prog} print-mermaid --claims --json", ""),
            Example("{prog} print-mermaid --target results/foo.csv", ""),
            Example("{prog} print-mermaid --grouper directory --no-files", ""),
            Example("{prog} print-mermaid --max-depth 3", ""),
            Example("{prog} print-mermaid --format png --output dag.png", ""),
            Example("{prog} print-mermaid --format svg", ""),
        ),
    ),
}
