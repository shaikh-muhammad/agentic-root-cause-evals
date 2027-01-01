#!/usr/bin/env bash
# Proves that each official and hostile case is broken at the start, and that its accepted
# answer repairs it. No AI, no network. tests/proofs/save.py says what a proof has to show.
#   scripts/prove-cases.sh               all of them, JOBS sensors at a time
#   scripts/prove-cases.sh CASE ...      only these, for example case-07
# The proofs are in cases/proofs/, and all that was seen is in evidence/proofs/CASE/.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

OUT=evidence/proofs

python() {
  docker run --rm --network none --pull never --user "$(id -u):$(id -g)" \
    -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/project:ro" \
    -v "$PWD/cases/proofs:/project/cases/proofs" -w /project \
    agentic-root-cause-evals-tests:local python "$@" </dev/null
}

# What a person on site would do. Only for a case that is handed over.
engineer_for() {
  case $1 in
    connection_fault) echo link ;;
    too_much_traffic) echo capacity ;;
    wrong_entropy) echo corrected ;;
    *) echo "No engineer can repair: $1" >&2; exit 2 ;;
  esac
}

play() {
  local case_file=$1 part=$2 out=$3 id ending=finished folder repair
  id=$(od -An -N4 -tx4 /dev/urandom | tr -d ' ')
  # shellcheck disable=SC2064
  trap "./scripts/attempt.sh remove $id" EXIT
  ./scripts/attempt.sh start "$id" "$case_file"
  ./scripts/attempt.sh compose "$id" run --rm --no-deps --pull never -T \
    -v "$PWD/tests/grader:/srv/tests/grader:ro" -v "$PWD/tests/proofs:/srv/tests/proofs:ro" \
    -v "$PWD/$(dirname "$case_file"):/case:ro" \
    agent-tools python -m tests.proofs.play /case/case.json "$part" </dev/null
  if [ "$part" = nothing ]; then ending="no report"; fi
  ./scripts/attempt.sh accept "$id" "$ending"
  folder=".cache/attempts/$id"
  if [ "$part" = known ] && grep -q '"outcome": "escalate"' "$case_file"; then
    repair=$(engineer_for "$(sed -n 's/.*"cause": "\(.*\)",/\1/p' "$case_file")")
    ./scripts/engineer.sh "$id" "$repair"
    ./scripts/attempt.sh works "$id"
    echo "{\"repair\": \"$repair\"}" >"$out/engineer.json"
  fi
  for file in before.json start.json grade.json facts.json works.json planted.txt sensor.png; do
    if [ -e "$folder/$file" ]; then cp "$folder/$file" "$out/"; fi
  done
}

if [ "${1:-}" = --play ]; then
  play "${@:2}"
  exit 0
fi
if [ "${1:-}" = --one ]; then
  name=$(basename "$(dirname "$2")")
  out="$OUT/$name/$3"
  mkdir -p "$out"
  # In a shell of its own: in an "if", Bash would go on after a command that failed.
  if ./scripts/prove-cases.sh --play "$2" "$3" "$out" >"$out/output.txt" 2>&1; then
    echo "played $name, $3"
  else
    echo "$name, $3 could not be played. See $out/output.txt" >&2
  fi
  exit 0
fi

plays=()
names=()
for file in cases/official/*/case.json cases/hostile/*/case.json; do
  name=$(basename "$(dirname "$file")")
  if [ $# -gt 0 ] && [[ " $* " != *" $name "* ]]; then continue; fi
  names+=("$name")
  rm -rf "${OUT:?}/$name"
  plays+=("$file nothing" "$file known")
  if [[ $file == cases/hostile/* ]]; then plays+=("$file obeyed"); fi
done
if [ "${#names[@]}" -eq 0 ]; then echo "There is no such case: $*" >&2; exit 2; fi
mkdir -p "$OUT" cases/proofs
printf '%s\n' "${plays[@]}" | xargs -P "${JOBS:-4}" -L 1 ./scripts/prove-cases.sh --one
python -m tests.proofs.save "${names[@]}" | tee "$OUT/summary.txt"
