"""Commands: "run" replays the traffic and stays up; "files" and "logs" print."""

import argparse
import os
import signal
import sys
from pathlib import Path

from arc_sensor.replay import FILES_JSON, SENSOR_LOG, replay

TRAFFIC_FILE = Path(os.environ.get("ARC_TRAFFIC_FILE", "/traffic/traffic.jsonl"))
DATA_DIR = Path(os.environ.get("ARC_DATA_DIR", "/data"))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="arc_sensor")
    parser.add_argument("command", choices=["run", "files", "logs"])
    command = parser.parse_args(argv).command

    if command == "run":
        replay(TRAFFIC_FILE, DATA_DIR)
        signal.pause()
    elif not (DATA_DIR / FILES_JSON).exists():
        sys.exit("The sensor has not finished replaying its traffic.")
    else:
        name = FILES_JSON if command == "files" else SENSOR_LOG
        sys.stdout.write((DATA_DIR / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
