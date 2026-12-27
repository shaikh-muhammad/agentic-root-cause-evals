#!/usr/bin/env bash
# Replays every saved attempt at one case, each on a fresh sensor. No AI, no network.
#   CASE    for example practice-01
#   FROM    where the attempts are: results, or .cache/rehearsals
#   PAUSE   real seconds to wait before each call
# Exits 1 if any result differs, or if there is nothing to replay.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

[[ ${CASE:-} =~ ^[a-z0-9-]+$ ]] || { echo "Say which case: CASE=practice-01" >&2; exit 2; }
from=${FROM:-results}
case_files=(cases/*/"$CASE"/case.json)
[ -f "${case_files[0]}" ] || { echo "There is no case $CASE" >&2; exit 2; }

id=
remove() {
  if [ -n "$id" ]; then ./scripts/attempt.sh remove "$id"; fi
  id=
}
trap remove EXIT

replayed=0
failed=0
for folder in "$from"/*/"$CASE"-with*/; do
  [ -f "$folder/log.jsonl" ] || continue
  name=$(basename "$folder")
  if grep -qs '"ending": "INVALID"' "$folder/details.json"; then
    echo "$name: skipped, it is INVALID"
    continue
  fi
  case $name in
    "$CASE"-with_runbook-*) runbook=yes ;;
    "$CASE"-without_runbook-*) runbook=no ;;
    *) echo "$name: skipped, its name has no condition"; continue ;;
  esac
  echo "$name: replaying"
  id=$(od -An -N4 -tx4 /dev/urandom | tr -d ' ')
  ./scripts/attempt.sh start "$id" "${case_files[0]}"
  if ! ./scripts/attempt.sh replay "$id" "$runbook" "$folder/log.jsonl"; then
    failed=$((failed + 1))
  fi
  replayed=$((replayed + 1))
  remove
done

[ "$replayed" -gt 0 ] || { echo "There is no saved attempt at $CASE in $from" >&2; exit 1; }
echo "$replayed replayed, $failed failed"
[ "$failed" -eq 0 ]
