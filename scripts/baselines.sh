#!/usr/bin/env bash
# Runs the script with no AI at one case, or at all 40 official ones, one after the other.
#   scripts/baselines.sh CASE      for example practice-01
#   scripts/baselines.sh           every official case
# An official or hostile case is refused until everything is frozen, agent-v1 too. It stops
# if the acceptance suite cannot run.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

case=${1:-}
if [ -z "$case" ]; then
  files=(cases/official/*/case.json)
else
  [[ $case =~ ^[a-z0-9-]+$ ]] || { echo "There is no case $case" >&2; exit 2; }
  files=()
  for file in cases/{practice,official,hostile}/"$case"/case.json; do
    if [ -e "$file" ]; then files+=("$file"); fi
  done
  if [ "${#files[@]}" -ne 1 ]; then
    echo "There is no case $case. For example: make baseline CASE=practice-01" >&2
    exit 2
  fi
fi
if [[ ${files[0]} != cases/practice/* ]] && ! problems=$(./scripts/frozen.sh); then
  echo "Not running the baseline on official or hostile cases, as it is not frozen:" >&2
  printf '%s\n' "${problems:-scripts/frozen.sh could not look at the tags}" >&2
  echo "On a practice case it runs at any time: make baseline CASE=practice-01" >&2
  exit 1
fi

make --no-print-directory attempt-images
number=0
for file in "${files[@]}"; do
  number=$((number + 1))
  echo "$(basename "$(dirname "$file")"), $number of ${#files[@]}"
  ./scripts/baseline.sh "$file" results
done
