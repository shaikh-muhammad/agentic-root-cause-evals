#!/usr/bin/env bash
# Replays saved attempts at one case, each on a fresh sensor. No AI, no network. It needs
# only Docker: agent/replay_saved.py chooses the attempts, in a container.
#   CASE    for example practice-01
#   FROM    where the attempts are: results, or .cache/rehearsals
#   PAUSE   real seconds to wait before each call
# Exits 1 if any result differs, or if nothing was replayed.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

from=${FROM:-results}
chosen=$(docker run --rm --network none --pull never --user "$(id -u):$(id -g)" \
  -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/project:ro" -w /project \
  agentic-root-cause-evals-tests:local \
  python -m agent.replay_saved --case "${CASE:-}" --from "$from")

id=
remove() {
  if [ -n "$id" ]; then ./scripts/attempt.sh remove "$id"; fi
  id=
}
trap remove EXIT

replayed=0
failed=0
skipped=0
# On file descriptor 3, so that no command in the loop can read the list.
while IFS=$'\t' read -r what name first runbook log <&3; do
  case $what in
    "") ;;
    skip)
      echo "$name: skipped, $first"
      skipped=$((skipped + 1))
      ;;
    replay)
      echo "$name: replaying"
      id=$(od -An -N4 -tx4 /dev/urandom | tr -d ' ')
      ./scripts/attempt.sh start "$id" "$first"
      ./scripts/attempt.sh replay "$id" "$runbook" "$log" || failed=$((failed + 1))
      replayed=$((replayed + 1))
      remove
      ;;
    *) echo "Unknown choice: $what" >&2; exit 2 ;;
  esac
done 3<<<"$chosen"

if [ "$replayed" -eq 0 ]; then
  if [ "$skipped" -gt 0 ]; then
    echo "Nothing was replayed. All $skipped saved attempts were skipped."
  else
    echo "There is no saved attempt at ${CASE:-} in $from."
  fi
  exit 1
fi
echo "$replayed replayed, $failed failed, $skipped skipped"
[ "$failed" -eq 0 ]
