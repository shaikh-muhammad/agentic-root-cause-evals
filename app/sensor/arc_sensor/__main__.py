"""Commands: "run" starts the sensor. "files" and "logs" print.

"run" holds the maintenance service and starts the two services that it can
restart: "analysis" collects, rebuilds and scores files, and "reporter" reports.
"""

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from arc_sensor import maintenance
from arc_sensor.replay import STARTING_TRAFFIC, is_finished, keep_collecting
from arc_sensor.report import keep_reporting
from arc_sensor.store import Hardware, Store

TRAFFIC_FILE = Path(os.environ.get("ARC_TRAFFIC_FILE", "/traffic/traffic.jsonl"))
DATA_DIR = Path(os.environ.get("ARC_DATA_DIR", "/data"))
SERVICES = ("analysis", "reporter")


def open_store() -> Store:
    return Store(DATA_DIR, Hardware.from_environment())


class Services:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running = {name: self._start(name) for name in SERVICES}

    def _start(self, name: str) -> subprocess.Popen:
        return subprocess.Popen([sys.executable, "-m", "arc_sensor", name])

    def restart(self, name: str) -> bool:
        if name not in SERVICES:
            return False
        with self._lock:
            self._running[name].terminate()
            self._running[name].wait()
            self._running[name] = self._start(name)
        return True

    def watch(self) -> None:
        """Stops the whole sensor if a service stops by itself."""
        while True:
            with self._lock:
                for name, process in self._running.items():
                    if process.poll() is not None:
                        sys.exit(f"The {name} service stopped.")
            time.sleep(1)


def run() -> None:
    with open_store() as store:  # Creates the state before the services share it.
        store.now()  # Without a case clock, stop here.
    services = Services()
    server = maintenance.serve(
        os.environ["ARC_MAINTENANCE_HOST"], open_store, services.restart
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    services.watch()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="arc_sensor")
    parser.add_argument("command", choices=["run", *SERVICES, "files", "logs"])
    command = parser.parse_args(argv).command
    if command == "run":
        run()
        return

    with open_store() as store:
        if command == "analysis":
            keep_collecting(store, TRAFFIC_FILE)
        elif command == "reporter":
            _wait_for_starting_traffic(store)
            keep_reporting(
                os.environ["ARC_INTAKE_URL"],
                os.environ["ARC_SENSOR_ID"],
                os.environ["ARC_SENSOR_NAME"],
                store,
            )
        elif not is_finished(store, STARTING_TRAFFIC):
            sys.exit("The sensor has not finished replaying its traffic.")
        elif command == "files":
            print(json.dumps(store.files(), indent=2))
        else:
            for line in store.logs():
                print(line["id"], line["time"], line["level"], line["message"])


def _wait_for_starting_traffic(store: Store) -> None:
    while not is_finished(store, STARTING_TRAFFIC):
        time.sleep(0.2)


if __name__ == "__main__":
    main()
