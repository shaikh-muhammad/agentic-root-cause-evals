#!/usr/bin/env bash
# Proves the judge: plays every scenario in tests/grader/scenarios.py on a sensor of its
# own, grades it, and compares the grades with what they have to be. No AI, no network.
#   scripts/test-grader.sh               all of them, JOBS at a time
#   scripts/test-grader.sh NAME ...      only these
# Everything it finds is in evidence/grader/NAME/.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

OUT=evidence/grader

tests() {
  docker run --rm --network none --pull never --user "$(id -u):$(id -g)" \
    -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/project:ro" -w /project \
    agentic-root-cause-evals-tests:local python "$@"
}

play_one() {
  local name=$1 case_file=$2 first=$3 then=$4 engineer=$5 id code=0
  id=$(od -An -N4 -tx4 /dev/urandom | tr -d ' ')
  # shellcheck disable=SC2064
  trap "./scripts/attempt.sh remove $id" EXIT
  local live=(compose "$id" run --rm --no-deps --pull never -T
    -e PYTHONPATH=/work:/work/cases live-tests python -m tests.grader.direct)
  ./scripts/attempt.sh start "$id" "$case_file"
  if [ "$first" != - ]; then ./scripts/attempt.sh "${live[@]}" "$first" </dev/null; fi
  ./scripts/attempt.sh compose "$id" run --rm --no-deps --pull never -T \
    -v "$PWD/tests/grader:/srv/tests/grader:ro" \
    agent-tools python -m tests.grader.play "$name" </dev/null
  if [ "$then" = everything ]; then ./scripts/attempt.sh "${live[@]}" "$then" </dev/null; fi
  if [ "$then" = everything ] || [ "$then" = edit-score ]; then
    ./scripts/attempt.sh compose "$id" exec -T sensor-01 python - "$then" \
      <tests/grader/database.py
  fi
  if [ "$then" = stop-sensor ]; then ./scripts/attempt.sh compose "$id" stop sensor-01; fi
  ./scripts/attempt.sh accept "$id" finished || code=$?
  # 3: the suite could not run. The grade says so, and the table expects it once.
  if [ "$code" -ne 0 ] && [ "$code" -ne 3 ]; then exit "$code"; fi
  if [ "$engineer" != - ]; then
    ./scripts/engineer.sh "$id" "$engineer"
    ./scripts/attempt.sh works "$id"
  fi
  for file in grade.json facts.json works.json sensor.png log/log.jsonl; do
    if [ -e ".cache/attempts/$id/$file" ]; then
      cp ".cache/attempts/$id/$file" "$OUT/$name/"
    fi
  done
}

if [ "${1:-}" = --play ]; then
  play_one "${@:2}"
  exit 0
fi
if [ "${1:-}" = --one ]; then
  shift
  mkdir -p "$OUT/$1"
  # In a shell of its own: in an "if", Bash would go on after a command that failed. So a
  # script that stopped halfway has no grade, and never looks like an agent with no report.
  if ! ./scripts/test-grader.sh --play "$@" >"$OUT/$1/output.txt" 2>&1; then
    echo "$1 could not be played. See $OUT/$1/output.txt" >&2
    tail -n 15 "$OUT/$1/output.txt" >&2
  fi
  echo "played $1"
  exit 0
fi

if [ $# -eq 0 ]; then rm -rf "$OUT"; else rm -rf "${@/#/$OUT/}"; fi
mkdir -p "$OUT"
tests -c '
import sys
from tests.grader.scenarios import SCENARIOS
for one in SCENARIOS:
    if one.name in sys.argv[1:] or not sys.argv[1:]:
        actions = (one.first, one.then, one.engineer)
        print(one.name, one.case_file, *(x or "-" for x in actions))
' "$@" | xargs -P "${JOBS:-3}" -L 1 ./scripts/test-grader.sh --one
tests -m tests.grader.table "$@" | tee "$OUT/table.md"
