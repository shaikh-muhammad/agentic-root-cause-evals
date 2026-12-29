#!/usr/bin/env bash
# One attempt's own sensor, as a Compose project of its own. The app is never touched.
#
#   start ID CASE_FILE          new volumes, a held clock, the sensor and its fault
#   tools ID RUNBOOK            the agent's tool server, on stdin and stdout
#   replay ID RUNBOOK LOG       repeats the calls in a saved log
#   baseline ID                 handles the case with fixed rules, and no runbook
#   remove ID                   removes all of it, also after a failed start
#
# ID is 8 random characters, 0 to 9 and a to f. RUNBOOK is yes or no.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

PROJECT=agentic-root-cause-evals
# Everything that runs during an attempt. More of the app can be added here.
SERVICES=(authority api sensor-01 case-helper)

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
    mkdir "$ARC_ATTEMPT_DIR" "$ARC_LOG_DIR"
    docker run --rm --network none --pull never --user "$HOST_UID:$HOST_GID" \
      -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD/cases:/cases:ro" \
      -v "$case_file:/case.json:ro" -v "$ARC_ATTEMPT_DIR:/out" \
      "$PROJECT-sensor-deps:local" python /cases/prepare_case.py /case.json --out /out
    compose "${run[@]}" clock >/dev/null
    compose up --detach --wait --wait-timeout 120 --no-build --pull never "${SERVICES[@]}"
    mapfile -t fault <"$ARC_ATTEMPT_DIR/fault.txt"
    compose "${run[@]}" -T live-tests python cases/plant_fault.py \
      --sensor sensor-01 "${fault[@]}" </dev/null >"$ARC_ATTEMPT_DIR/planted.txt"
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
