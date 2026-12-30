#!/usr/bin/env bash
# Looks for keys and passwords in every commit, and in the files that would be committed
# now. It uses no network, and never prints what it finds. Exits 1 if there is something.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
. scripts/scanners.sh

if [ "$(git rev-parse --is-shallow-repository)" = true ]; then
  echo "FAILED secret scan: this copy does not have every commit" >&2
  exit 1
fi
mkdir -p .cache
files=$(mktemp -d .cache/secret-scan.XXXXXX)
trap 'rm -rf "$files"' EXIT
# Also new files, but not those in .gitignore. A deleted file is still in Git's list.
git ls-files -z --cached --others --exclude-standard |
  while IFS= read -r -d '' file; do
    if [ -e "$file" ]; then printf '%s\0' "$file"; fi
  done | tar --null --files-from=- -cf - | tar -xf - -C "$files"

scan() {
  docker run --rm --network none --pull never --user "$(id -u):$(id -g)" \
    -v "$PWD/$1:/scanned:ro" "$GITLEAKS" "$2" --redact --verbose --no-banner --no-color /scanned
}
failed=0
echo "Every commit:"
scan . git || failed=1
echo "The files as they are now:"
scan "$files" dir || failed=1
if [ "$failed" -ne 0 ]; then echo "FAILED secret scan" >&2; fi
exit "$failed"
