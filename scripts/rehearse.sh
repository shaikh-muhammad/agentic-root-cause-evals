#!/usr/bin/env bash
# A scripted investigation on a fresh sensor, with the stand-in and no AI. It saves only
# in .cache/rehearsals/. The recorder replaces this script.
#   CASE        for example practice-01
#   CONDITION   without_runbook, with_runbook or both
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

[[ ${CASE:-} =~ ^[a-z0-9-]+$ ]] || { echo "Say which case: CASE=practice-01" >&2; exit 2; }
case ${CONDITION:-both} in
  both) conditions=(without_runbook with_runbook) ;;
  without_runbook | with_runbook) conditions=("$CONDITION") ;;
  *) echo "CONDITION is without_runbook, with_runbook or both" >&2; exit 2 ;;
esac
case_files=(cases/*/"$CASE"/case.json)
[ -f "${case_files[0]}" ] || { echo "There is no case $CASE" >&2; exit 2; }

id=
remove() {
  if [ -n "$id" ]; then ./scripts/attempt.sh remove "$id"; fi
  id=
}
trap remove EXIT

for condition in "${conditions[@]}"; do
  [ "$condition" = with_runbook ] && runbook=yes || runbook=no
  id=$(od -An -N4 -tx4 /dev/urandom | tr -d ' ')
  ./scripts/attempt.sh start "$id" "${case_files[0]}"
  attempt=".cache/attempts/$id"
  printf '{"mcpServers": {"sensor": {"command": "%s", "args": ["tools", "%s", "%s"]}}}\n' \
    "$PWD/scripts/attempt.sh" "$id" "$runbook" >"$attempt/mcp.json"
  python3 agent/stand_in.py --mcp-config "$attempt/mcp.json"

  number=1
  group=".cache/rehearsals/$(basename "$(dirname "$(dirname "${case_files[0]}")")")"
  mkdir -p "$group"
  until mkdir "$group/$CASE-$condition-$number" 2>/dev/null; do number=$((number + 1)); done
  cp "$attempt/log/log.jsonl" "$group/$CASE-$condition-$number/"
  echo "saved $group/$CASE-$condition-$number"
  remove
done
