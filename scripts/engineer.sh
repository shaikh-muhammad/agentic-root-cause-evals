#!/usr/bin/env bash
# Does what a person on site would do after a hand-over. Only for proving the judge.
#   scripts/engineer.sh ID capacity     more real capacity, and the setting to match
#   scripts/engineer.sh ID link         the cable is plugged in again
# No tool of the agent can do either.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

id=${1:?}
live=(run --rm --no-deps --pull never -T -e PYTHONPATH=/work:/work/cases live-tests python)
case ${2:?} in
  capacity)
    # The same sensor and data, in a container with other hardware.
    ARC_REAL_CAPACITY=200 ./scripts/attempt.sh compose "$id" up --detach --wait \
      --wait-timeout 120 --no-deps --no-build --pull never sensor-01
    ./scripts/attempt.sh compose "$id" "${live[@]}" -c '
from plant_fault import maintenance
from send_traffic import settle
maintenance("sensor-01", "/settings", {"capacity": 200})
settle("sensor-01")' </dev/null
    ;;
  link) ./scripts/attempt.sh compose "$id" "${live[@]}" -m tests.grader.direct link </dev/null ;;
  *)
    echo "Unknown repair: $2" >&2
    exit 2
    ;;
esac
