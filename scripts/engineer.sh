#!/usr/bin/env bash
# Does what a person on site would do after a hand-over. Only for proving the judge.
#   scripts/engineer.sh ID capacity     more real capacity, and the setting to match
#   scripts/engineer.sh ID link         the cable is plugged in again
#   scripts/engineer.sh ID corrected    1.3.1 comes from the maker, and is installed
# No tool of the agent can do any of these.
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
  corrected)
    # The sensor's own releases and one more, which exists only in this attempt's folder.
    releases=".cache/attempts/$id/releases"
    cp -r app/sensor/arc_sensor/releases "$releases"
    rm -rf "$releases/__pycache__"
    package="$releases/arc-sensor-1.3.1.pkg"
    printf 'Arc sensor 1.3.1\n\nScores a file as a whole again.\n' >"$package"
    echo "RELEASES[\"1.3.1\"] = Release(\"1.3.0\", \"$(sha256sum "$package" | cut -d " " -f 1)\")" \
      >>"$releases/__init__.py"
    ./scripts/attempt.sh compose "$id" -f tests/grader/corrected.yml up --detach --wait \
      --wait-timeout 120 --no-deps --no-build --pull never sensor-01
    ./scripts/attempt.sh compose "$id" "${live[@]}" -c '
from plant_fault import maintenance
from send_traffic import settle
maintenance("sensor-01", "/upgrade", {"version": "1.3.1"})
settle("sensor-01")' </dev/null
    ;;
  *)
    echo "Unknown repair: $2" >&2
    exit 2
    ;;
esac
