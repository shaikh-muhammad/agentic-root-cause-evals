#!/usr/bin/env bash
# Runs agent/baseline.py once, on a fresh sensor, and saves the attempt.
#   scripts/baseline.sh CASE_FILE OUT      it is saved in OUT/baseline/
# The script sees only the sensor. Another container, with no network, saves the attempt
# afterwards: it knows the case, and never replaces a file.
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
trap './scripts/attempt.sh remove "$id"' EXIT
date=$(date -u +%Y-%m-%dT%H:%M:%SZ)
began=$SECONDS
./scripts/attempt.sh start "$id" "$case_file"
started=$SECONDS
./scripts/attempt.sh baseline "$id"
ended=$SECONDS

# Saved attempts are new files themselves, so they do not count.
changes=no
if [ -n "$(git status --porcelain -- . ':!results')" ]; then changes=yes; fi
docker run --rm --network none --pull never --user "$(id -u):$(id -g)" \
  -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/project:ro" -w /project \
  -v "$(realpath "$out"):/out" agentic-root-cause-evals-tests:local \
  python -m agent.save_baseline ".cache/attempts/$id/log/log.jsonl" "$case_file" \
  --out /out --date "$date" --commit "$(git rev-parse HEAD)" --changes "$changes" \
  --seconds "$((ended - started))" --seconds-with-sensor "$((ended - began))"
echo "saved in $out/baseline/"
