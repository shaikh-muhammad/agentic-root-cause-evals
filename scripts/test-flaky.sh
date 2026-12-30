#!/usr/bin/env bash
# Runs the whole suite RUNS times in a row, and compares the results of every test.
# TYPES are the make targets. It starts with an empty app. After that nothing is cleaned,
# so a test that depends on what an earlier run left behind shows itself too.
#
# A failure does not stop it, and nothing is ever run again to make it pass. Each run is
# kept in evidence/flaky/. Exits 1 if a test failed or changed its result.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

[[ ${RUNS:-10} =~ ^[1-9][0-9]*$ ]] || { echo "RUNS is a whole number" >&2; exit 2; }
OUT=evidence/flaky
rm -rf "$OUT"
make clean >/dev/null 2>&1
for ((run = 1; run <= ${RUNS:-10}; run++)); do
  folder=$OUT/run-$(printf %02d "$run")
  mkdir -p "$folder"
  for type in $TYPES; do
    name=${type#test-}
    rm -f "evidence/$name.json" "evidence/$name.xml" # Or an old result could look new.
    began=$SECONDS
    code=0
    make "$type" >"$folder/$name.txt" 2>&1 || code=$?
    echo "$type $code $((SECONDS - began))" >>"$folder/commands.txt"
    for file in "evidence/$name.json" "evidence/$name.xml"; do
      if [ -e "$file" ]; then cp "$file" "$folder/"; fi
    done
    echo "run $run of ${RUNS:-10}: $type exit $code, $((SECONDS - began)) s"
  done
done
docker run --rm --network none --pull never --user "$(id -u):$(id -g)" \
  -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/project:ro" -w /project \
  agentic-root-cause-evals-tests:local python -m tests.flaky "$OUT" | tee "$OUT/table.md"
