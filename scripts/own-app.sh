#!/usr/bin/env bash
# Runs Playwright tests on a new app of their own, and removes the app afterwards.
#   scripts/own-app.sh NAME CLOCK OPTIONS...
#
# NAME is the name of the run in evidence/. CLOCK is "start" (it runs) or "hold" (it stands
# still). OPTIONS go to "playwright test". With NEW_PICTURES=yes, tests may replace the
# approved pictures.
#
# A test cannot stop a container itself, and it must not get Docker's socket. So it leaves a
# request in evidence/NAME-control/, and this script does the few things in "allowed".
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

name=${1:?}
clock=${2:?}
shift 2
[[ $name =~ ^[a-z]+$ && $clock =~ ^(start|hold)$ ]] || { echo "See the top of $0" >&2; exit 2; }

HOST_UID=$(id -u)
HOST_GID=$(id -g)
export HOST_UID HOST_GID ARC_CLOCK=$clock
control=evidence/$name-control

compose() {
  docker compose -p "arc-test-$name" -f docker-compose.yml -f docker-compose.tests.yml \
    --progress quiet --profile test "$@"
}
allowed() {
  case $1 in
    "kill sensor-01" | "start sensor-01" | "kill api" | "start api") return 0 ;;
    *) return 1 ;;
  esac
}
answer_requests() {
  local file request code
  for file in "$control"/*.request; do
    [ -e "$file" ] || continue
    request=$(<"$file")
    code=0
    if allowed "$request"; then
      # shellcheck disable=SC2086
      compose $request >>"$control/output.txt" 2>&1 </dev/null || code=$?
    else
      code=refused
    fi
    rm "$file"
    echo "$code" >"${file%.request}.new"
    mv "${file%.request}.new" "${file%.request}.done"
  done
}
remove() { compose down --volumes --remove-orphans --timeout 5; }

remove # A run that was killed can have left one.
trap remove EXIT
rm -rf "$control"
mkdir -p "$control"
compose run --rm --no-deps --pull never clock >/dev/null
compose up --detach --wait --wait-timeout 120 --no-build --pull never \
  authority api console sensor-01 sensor-02

options=(-e RUN_NAME="$name" -e EVIDENCE="${EVIDENCE:-no}" -v "$PWD/.cache/demo:/demo:ro")
if [ "${NEW_PICTURES:-no}" = yes ]; then
  options+=(-v "$PWD/tests/look/approved:/work/tests/look/approved")
  set -- "$@" --update-snapshots=all
fi
# One test at a time, because all of them share one clock and two sensors.
compose run --rm --no-deps --pull never -T "${options[@]}" live-tests \
  playwright test -c tests/environment/playwright.config.ts --workers=1 "$@" </dev/null &
tests=$!
while kill -0 "$tests" 2>/dev/null; do
  answer_requests
  sleep 0.05
done
code=0
wait "$tests" || code=$?
if [ "$code" -ne 0 ]; then compose logs --no-color >"evidence/$name-containers.log" 2>&1; fi
exit "$code"
