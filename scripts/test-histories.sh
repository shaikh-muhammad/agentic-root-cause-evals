#!/usr/bin/env bash
# Starts an attempt at every case, as for an agent, and checks that its history is true:
# tests/histories/check.py. No AI, no network. It finds the cases by itself, also new ones.
#   scripts/test-histories.sh               all of them, JOBS at a time
#   scripts/test-histories.sh CASE ...      only these, for example practice-05
# What each one had is in evidence/histories/CASE/. Exits 1 if a history is not true.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

OUT=evidence/histories
if [ "${1:-}" = --one ]; then
  case_file=$2
  name=$(basename "$(dirname "$case_file")")
  id=$(od -An -N4 -tx4 /dev/urandom | tr -d ' ')
  mkdir -p "$OUT/$name"
  trap './scripts/attempt.sh remove "$id" >>"$OUT/$name/output.txt" 2>&1' EXIT
  code=0
  if ./scripts/attempt.sh start "$id" "$case_file" >"$OUT/$name/output.txt" 2>&1; then
    ./scripts/attempt.sh compose "$id" run --rm --no-deps --pull never -T \
      -e PYTHONPATH=/work:/work/cases:/work/app/sensor live-tests \
      python -m tests.histories.check </dev/null >"$OUT/$name/result.txt" 2>&1 || code=$?
    cp ".cache/attempts/$id/start.json" "$OUT/$name/"
  else
    code=1
    echo "the attempt did not start. See $OUT/$name/output.txt" >"$OUT/$name/result.txt"
  fi
  word=PASSED
  if [ "$code" -ne 0 ]; then word=FAILED; fi
  # In one go, because others print at the same time.
  printf '%s\n' "$word $name: $(tail -n 1 "$OUT/$name/result.txt")
$(head -n -1 "$OUT/$name/result.txt")" | sed '/^$/d'
  exit "$code"
fi

cases=()
for file in cases/*/*/case.json tests/grader/cases/*/case.json; do
  name=$(basename "$(dirname "$file")")
  if [ $# -eq 0 ] || [[ " $* " == *" $name "* ]]; then cases+=("$file"); fi
done
if [ "${#cases[@]}" -eq 0 ]; then echo "There is no such case: $*" >&2; exit 2; fi
rm -rf "$OUT"
mkdir -p "$OUT"
code=0
printf '%s\n' "${cases[@]}" | xargs -P "${JOBS:-4}" -n 1 ./scripts/test-histories.sh --one || code=1
echo "${#cases[@]} histories checked"
exit "$code"
