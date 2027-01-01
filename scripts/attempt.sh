#!/usr/bin/env bash
# One attempt's own sensor, as a Compose project of its own. The app is never touched.
#
#   start ID CASE_FILE          new volumes, a held clock, the sensor and its fault
#   tools ID RUNBOOK            the agent's tool server, on stdin and stdout
#   replay ID RUNBOOK LOG       repeats the calls in a saved log
#   baseline ID                 handles the case with fixed rules, and no runbook
#   accept ID [ENDING]          runs the acceptance suite, once, after the agent has ended.
#                               ENDING is finished, "no report" or INVALID. The exit code
#                               is 3 if the suite cannot run
#   works ID                    only whether the sensor works, after scripts/engineer.sh
#   compose ID ...              any other Docker Compose command, for tests
#   remove ID                   removes all of it, also after a failed start
#
# ID is 8 random characters, 0 to 9 and a to f. RUNBOOK is yes or no.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

PROJECT=agentic-root-cause-evals
# Everything that runs during an attempt. More of the app can be added here.
SERVICES=(authority api sensor-01 sensor-02 case-helper)

action=${1:?}
id=${2:?}
[[ $id =~ ^[0-9a-f]{8}$ ]] || { echo "Not an attempt ID: $id" >&2; exit 2; }

HOST_UID=$(id -u)
HOST_GID=$(id -g)
export HOST_UID HOST_GID
export ARC_ATTEMPT_DIR="$PWD/.cache/attempts/$id"
export ARC_LOG_DIR="$ARC_ATTEMPT_DIR/log"

compose() {
  docker compose -p "arc-attempt-$id" -f docker-compose.yml -f docker-compose.attempt.yml \
    --progress quiet --profile test --profile agent "$@"
}
run=(run --rm --no-deps --pull never)
suite=("${run[@]}" -T -e PYTHONPATH=/work:/work/cases live-tests)

runbook_options() {
  case $1 in
    yes) options=(-e ARC_RUNBOOK=yes -v "$PWD/RUNBOOK.md:/runbook/RUNBOOK.md:ro") ;;
    no) options=() ;;
    *) echo "RUNBOOK is yes or no" >&2; exit 2 ;;
  esac
}

case $action in
  start)
    case_file=$(realpath "${3:?}")
    mkdir -p .cache/attempts
    mkdir "$ARC_ATTEMPT_DIR" "$ARC_LOG_DIR" "$ARC_ATTEMPT_DIR/case"
    # The grade is made from this copy, whatever happens to the case in the meantime.
    cp "$case_file" "$(dirname "$case_file")/proof.json" "$ARC_ATTEMPT_DIR/case/"
    docker run --rm --network none --pull never --user "$HOST_UID:$HOST_GID" \
      -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD/cases:/cases:ro" \
      -v "$case_file:/case.json:ro" -v "$ARC_ATTEMPT_DIR:/out" \
      "$PROJECT-sensor-deps:local" python /cases/prepare_case.py /case.json --out /out
    clock=()
    if [ -e "$ARC_ATTEMPT_DIR/clock.txt" ]; then
      clock=(python /cases/case_clock.py hold "$(<"$ARC_ATTEMPT_DIR/clock.txt")")
    fi
    compose "${run[@]}" clock "${clock[@]}" >/dev/null
    # Before the sensor first starts, so its whole history comes from this version.
    if [ -e "$ARC_ATTEMPT_DIR/versions.json" ]; then
      compose "${run[@]}" -T sensor-01 sh -c 'cat >/data/program/versions.json' \
        <"$ARC_ATTEMPT_DIR/versions.json"
    fi
    compose up --detach --wait --wait-timeout 120 --no-build --pull never "${SERVICES[@]}"
    # Only the suite needs the console, so nothing waits for it here.
    compose up --detach --no-deps --no-build --pull never console
    # One container for all of it, because each start of one takes time.
    if [ "${#clock[@]}" -gt 0 ]; then
      compose "${suite[@]}" bash -c 'set -e
        python cases/history.py before
        python -m tests.acceptance.snapshot before
        python cases/history.py after
        python -m tests.acceptance.snapshot start' </dev/null >"$ARC_ATTEMPT_DIR/planted.txt"
    else
      mapfile -t fault <"$ARC_ATTEMPT_DIR/fault.txt"
      compose "${suite[@]}" bash -c 'set -e
        python -m tests.acceptance.snapshot before
        python cases/plant_fault.py --sensor sensor-01 "$@"
        python -m tests.acceptance.snapshot start' - \
        "${fault[@]}" </dev/null >"$ARC_ATTEMPT_DIR/planted.txt"
    fi
    ;;
  tools)
    runbook_options "${3:?}"
    compose "${run[@]}" -T "${options[@]}" agent-tools
    ;;
  replay)
    runbook_options "${3:?}"
    log=$(realpath "${4:?}")
    compose "${run[@]}" -T "${options[@]}" -e ARC_REPLAY_PAUSE="${PAUSE:-0}" \
      -v "$PWD/agent/replay.py:/srv/agent/replay.py:ro" -v "$log:/saved/log.jsonl:ro" \
      agent-tools python -m agent.replay </dev/null
    ;;
  baseline)
    compose "${run[@]}" -T -v "$PWD/agent/baseline.py:/srv/agent/baseline.py:ro" \
      agent-tools python -m agent.baseline </dev/null
    ;;
  accept)
    compose "${suite[@]}" python -m tests.acceptance.run --ending "${3:-finished}" </dev/null
    ;;
  works)
    compose "${suite[@]}" python -m tests.acceptance.run --after-engineer </dev/null
    ;;
  compose)
    compose "${@:3}"
    ;;
  remove)
    # Down needs the folder's name, but not the folder.
    compose down --volumes --remove-orphans --timeout 5
    rm -rf "$ARC_ATTEMPT_DIR"
    ;;
  *)
    echo "Unknown action: $action" >&2
    exit 2
    ;;
esac
