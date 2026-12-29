#!/usr/bin/env bash
# Runs agent/baseline.py once, on a fresh sensor, and saves the attempt with its grade.
#   scripts/baseline.sh CASE_FILE OUT      it is saved in OUT/baseline/
# The script sees only the sensor. Another container, with no network, saves the attempt
# afterwards: it knows the case, and never replaces a file. Exits 1 if the acceptance suite
# could not run. Then the attempt is saved as INVALID.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

case_file=${1:?}
out=${2:?}
[[ $case_file =~ ^[A-Za-z0-9._/-]+$ && -f $case_file ]] || {
  echo "There is no $case_file. For example: make baseline CASE=practice-01" >&2
  exit 2
}
mkdir -p "$out"

id=$(od -An -N4 -tx4 /dev/urandom | tr -d ' ')
attempt=".cache/attempts/$id"
local=".cache/recordings/$id"
mkdir -p "$local"
trap './scripts/attempt.sh remove "$id"' EXIT
date=$(date -u +%Y-%m-%dT%H:%M:%SZ)
began=$SECONDS
./scripts/attempt.sh start "$id" "$case_file"
started=$SECONDS
./scripts/attempt.sh baseline "$id"
ended=$SECONDS
cp "$attempt/log/log.jsonl" "$local/"

ending="no report"
if grep -q '^{"event": "report"' "$local/log.jsonl"; then ending=finished; fi
code=0
./scripts/attempt.sh accept "$id" "$ending" >"$local/suite.txt" 2>&1 || code=$?
# 3: the suite could not run, and its grade says so. Any other code leaves no grade.
if [ "$code" -eq 0 ] || [ "$code" -eq 3 ]; then
  for file in grade.json sensor.png; do
    if [ -e "$attempt/$file" ]; then cp "$attempt/$file" "$local/"; fi
  done
fi
trap - EXIT
./scripts/attempt.sh remove "$id"
removed=$SECONDS

# Saved attempts are new files themselves, so they do not count.
changes=no
if [ -n "$(git status --porcelain -- . ':!results')" ]; then changes=yes; fi
name=$(docker run --rm --network none --pull never --user "$(id -u):$(id -g)" \
  -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/project:ro" -w /project \
  -v "$(realpath "$out"):/out" agentic-root-cause-evals-tests:local \
  python -m agent.save_baseline "$local/log.jsonl" "$local/grade.json" "$case_file" \
  --out /out --date "$date" --commit "$(git rev-parse HEAD)" --changes "$changes" \
  --seconds "$((ended - started))" --seconds-with-sensor "$((removed - began))")
if [ -e "$local/sensor.png" ]; then
  mkdir -p evidence/attempts/baseline
  cp "$local/sensor.png" "evidence/attempts/baseline/$name.png"
fi
echo "saved in $out/baseline/$name/, $((removed - began)) s from start to removal"
if [ "$code" -ne 0 ]; then
  tail -n 15 "$local/suite.txt" >&2
  echo "$name is INVALID: the acceptance suite could not run" >&2
  exit 1
fi
head -n 9 "$local/suite.txt" | grep -E '^(outcome|right|damage|false_fixed|right_cause|proof_cited):'
