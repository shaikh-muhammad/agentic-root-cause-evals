#!/usr/bin/env bash
# Checks that everything frozen is as it was at its tag, and that nothing outside results/
# is uncommitted. Official and hostile attempts start only if it is. It changes nothing.
# Prints one line for each problem, and then exits 1.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# What each tag covers. cases-v1 also has all that builds a case and runs its sensor.
covers() {
  case $1 in
    app-v1) paths=(app tests/acceptance) ;;
    runbook-v1) paths=(RUNBOOK.md) ;;
    cases-v1)
      paths=(cases scripts/attempt.sh docker-compose.yml docker-compose.attempt.yml
        tests/environment)
      ;;
    agent-v1) paths=(agent) ;;
  esac
}

problems=0
problem() {
  echo "$1"
  problems=$((problems + 1))
}

for tag in app-v1 runbook-v1 cases-v1 agent-v1; do
  if ! git rev-parse --verify --quiet "refs/tags/$tag^{commit}" >/dev/null; then
    problem "the tag $tag is missing"
    continue
  fi
  covers "$tag"
  changed=$(git diff --name-only "refs/tags/$tag" -- "${paths[@]}")
  while IFS= read -r file; do
    if [ -n "$file" ]; then problem "$file is not as it was at $tag"; fi
  done <<<"$changed"
done

# Also new files, but not those in .gitignore. Saved attempts are new files themselves.
uncommitted=$(git status --porcelain --untracked-files=all -- . ':!results')
while IFS= read -r line; do
  if [ -n "$line" ]; then problem "${line:3} has an uncommitted change"; fi
done <<<"$uncommitted"

[ "$problems" -eq 0 ]
