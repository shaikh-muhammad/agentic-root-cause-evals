#!/usr/bin/env bash
# Looks for known problems in our packages: Python and npm from the lock files, also those
# of the tests, and everything in the three images of the app. The image of the tests is
# not scanned: it never runs outside a test, and its own packages are in the lock files.
#
# tests/security/packages.py decides what fails. The list of problems comes from the
# internet, changes every day and takes about 4 GB of disk. So this runs only in CI, or with
# PACKAGES=yes. Otherwise, and without the internet, it is reported as SKIPPED, and that is
# not a pass. In CI it may not be skipped.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [ "${CI:-}" != true ] && [ "${PACKAGES:-}" != yes ]; then
  rm -rf evidence/packages # Or an old result could look new.
  echo "SKIPPED package check: known problems in our packages were not looked for."
  echo "  CI does it for every pull request. To do it here, with the internet and 4 GB of"
  echo "  disk in .cache/grype: make test-security PACKAGES=yes"
  exit 0
fi
. scripts/scanners.sh

OUT=evidence/packages
CACHE=.cache/grype
rm -rf "$OUT"
mkdir -p "$OUT" "$CACHE/db" "$CACHE/tmp"
work=$(mktemp -d "$CACHE/scan.XXXXXX")
trap 'rm -rf "$work"' EXIT

python() {
  docker run --rm --network none --pull never --user "$(id -u):$(id -g)" \
    -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/project:ro" -v "$PWD/$OUT:/out" -w /project \
    agentic-root-cause-evals-tests:local python -m tests.security.packages "$@"
}
grype() {
  docker run --rm --pull never --user "$(id -u):$(id -g)" \
    -e GRYPE_DB_CACHE_DIR=/db -e GRYPE_CHECK_FOR_APP_UPDATE=false \
    -v "$PWD/$CACHE/db:/db" -v "$PWD/$CACHE/tmp:/tmp" -v "$PWD/$work:/scanned:ro" "$@"
}

if ! grype "$GRYPE" db update >"$OUT/update.txt" 2>&1; then
  tail -n 2 "$OUT/update.txt"
  if [ "${CI:-}" = true ]; then
    echo "FAILED package check: the list of known problems cannot be downloaded" >&2
    exit 1
  fi
  echo "SKIPPED package check: the list of known problems needs the internet"
  exit 0
fi

scan() { # NAME SOURCE. Without the network: only the download above needs it.
  grype --network none -e GRYPE_DB_AUTO_UPDATE=false "$GRYPE" "$2" -q -o json >"$OUT/$1.json"
}
scan_image() {
  docker save "agentic-root-cause-evals-$1:local" -o "$work/$1.tar"
  chmod 644 "$work/$1.tar"
  scan "$1-image" "docker-archive:/scanned/$1.tar"
}
python list >"$work/packages.txt"
running=()
scan lock-files purl:/scanned/packages.txt &
running+=($!)
for image in api sensor console; do
  scan_image "$image" &
  running+=($!)
done
for one in "${running[@]}"; do wait "$one"; done
python judge
