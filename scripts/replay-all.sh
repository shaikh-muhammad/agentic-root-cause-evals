#!/usr/bin/env bash
# Replays the saved attempts at every practice case, JOBS cases at the same time. Each has a
# sensor of its own, so they cannot disturb each other. Exits 1 if one differs.
#
# "make replay" fails for a case whose attempts are all skipped. Here that is only listed:
# after a change of the tools or the prompt, new attempts can be recorded only later.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

OUT=evidence/replays
if [ "${1:-}" = --one ]; then
  code=0
  CASE=$2 ./scripts/replay.sh >"$OUT/$2.txt" 2>&1 || code=$?
  if [ "$code" -ne 0 ] && grep -q '^Nothing was replayed. All ' "$OUT/$2.txt"; then code=0; fi
  echo "$code" >"$OUT/$2.code"
  exit 0
fi

rm -rf "$OUT"
mkdir -p "$OUT"
cases=(cases/practice/*/)
printf '%s\n' "${cases[@]}" | xargs -n 1 basename |
  xargs -P "${JOBS:-3}" -n 1 ./scripts/replay-all.sh --one
failed=0
for case_folder in "${cases[@]}"; do
  name=$(basename "$case_folder")
  code=$(cat "$OUT/$name.code" 2>/dev/null || echo "did not end")
  if [ "$code" = 0 ]; then
    echo "$name: $(tail -n 1 "$OUT/$name.txt")"
    grep ': skipped, ' "$OUT/$name.txt" || true
  else
    failed=$((failed + 1))
    echo "FAILED $name. The end of $OUT/$name.txt:"
    tail -n 20 "$OUT/$name.txt"
  fi
done
replayed=$(cat "$OUT"/*.txt | grep -c '^SAME: ' || true)
echo "$replayed saved attempts gave the same calls. $failed cases failed."
if [ "$replayed" -eq 0 ]; then echo "WARNING: nothing was replayed, so nothing is proven"; fi
[ "$failed" -eq 0 ]
