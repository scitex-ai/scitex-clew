#!/bin/bash
# -*- coding: utf-8 -*-
# Worked example: a step computed where no store is reachable, linked into the claim graph.
#
# Usage: ./run_example.sh [WORKDIR]
#
#   raw file -> "remote" step (manifest, exception) -> local session -> claim -> clew verify
#
# Uses the Clew store your environment resolves (SCITEX_STORE_DSN, else the
# per-user local store). WORKDIR defaults to a new temporary directory.

set -euo pipefail

THIS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

case "${1:-}" in
-h | --help)
    head -10 "${BASH_SOURCE[0]}" | tail -8 | sed 's/^# \{0,1\}//'
    exit 0
    ;;
esac

WORK="${1:-$(mktemp -d)}"
mkdir -p "$WORK/scripts" "$WORK/data/raw"
cp "$THIS_DIR"/scripts/*.py "$WORK/scripts/"
cd "$WORK"

echo "== 1. raw data (synthetic) =="
printf 't,amplitude\n0,0.10\n1,0.30\n2,0.20\n3,0.40\n' > data/raw/signal.csv
cat data/raw/signal.csv

echo
echo "== 2. on the 'remote' host: run the step, then describe it =="
python scripts/remote_step.py
clew offline-run write --out run_manifest --step summarise_signal \
    --reason "GPU job on the cluster; sessions there cannot reach a store" \
    --script scripts/remote_step.py \
    --input raw_signal=data/raw --output summary=data/derived \
    --project-root .
cat run_manifest/manifest.yaml
cat run_manifest/files.csv

echo
echo "== 3. here: check and ingest the manifest =="
clew offline-run validate run_manifest
clew offline-run ingest run_manifest --project-root .

echo
echo "== 4. here: a local session reads the remote output; a claim is registered =="
python scripts/local_analysis.py

echo
echo "== 5. verify: the claim passes as 'exception', with the declared reason =="
clew verify
clew verify --strict

echo
echo "== 6. a project that refuses hand-declared steps =="
set +e
clew verify --fail-on-exception
echo "exit code: $?"
set -e

echo
echo "Done. Work directory: $WORK"
