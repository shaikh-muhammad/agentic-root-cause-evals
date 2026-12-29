"""Lets case time pass in an attempt, where the case clock is held.

    POST /step     20 seconds pass, and the traffic due by then arrives
    POST /settle   no time passes. The sensor only finishes its background work

Both answer when the sensor has settled. The tool server calls it over the maintenance
network. No tool can reach it, so the agent cannot. GET / says that it is running.
"""

import json
import os
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import case_clock
from send_traffic import put_in_inbox, settle, wait_until_settled

PORT = 9100
STEP_SECONDS = 20
# A batch has at most 12 pieces, so all of it is due within one step.
PIECES_PER_SECOND = 1
ARRIVALS = Path("/arrivals/arrivals.jsonl")


def read_batches(file: Path) -> Iterator[list[dict]]:
    return iter([json.loads(line) for line in file.read_text("utf-8").splitlines()])


def step(sensor: str, batches: Iterator[list[dict]]) -> None:
    pieces = next(batches, None)
    if pieces is None:
        raise RuntimeError("no traffic is left for another step")
    wait_until_settled(sensor)
    # The sensor does not look yet: with a held clock, it waits for the next round.
    put_in_inbox(sensor, pieces, case_clock.now(), PIECES_PER_SECOND)
    case_clock.move(STEP_SECONDS)
    settle(sensor)


def serve(host: str, sensor: str, batches: Iterator[list[dict]]) -> HTTPServer:
    """One request at a time."""

    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def do_GET(self) -> None:
            self._answer(200, {"case_time": case_clock.text(case_clock.now())})

        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            try:
                if self.path == "/step":
                    step(sensor, batches)
                elif self.path == "/settle":
                    settle(sensor)
                else:
                    return self._answer(404, {"error": "there is no such path"})
            except (OSError, RuntimeError) as error:  # A TimeoutError is an OSError.
                print(f"{self.path} failed: {error}", flush=True)
                return self._answer(503, {"error": str(error)})
            self.do_GET()

        def _answer(self, status: int, answer: dict) -> None:
            data = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_: object) -> None:
            pass

    return HTTPServer((host, PORT), Handler)


if __name__ == "__main__":
    serve(
        os.environ["ARC_HELPER_HOST"],
        os.environ["ARC_SENSOR_ID"],
        read_batches(ARRIVALS),
    ).serve_forever()
