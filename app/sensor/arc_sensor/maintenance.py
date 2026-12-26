"""The local maintenance service, like a service port on a real appliance.

It has no sign-in, so it listens only on its own network. Harmful repairs are
possible on purpose, but nothing here can change a hardware fact or a file outside
the simulated disk.

    GET  /health  /settings  /logs?lines=50  /files  /score?file=file-0001
    POST /settings {"name": value}  /delete {"path": "..."}  /restart {"service": "..."}
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, urlsplit

from arc_sensor import clock
from arc_sensor.entropy import entropy
from arc_sensor.health import health
from arc_sensor.store import InvalidSetting, Store, file_name

PORT = 9000
LARGEST_BODY = 64 * 1024


class Refused(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def list_files(store: Store) -> list[dict]:
    """Every file on the disk. A collected file also has its record and source."""
    records = {
        str(store.path_of(row).relative_to(store.disk)): {
            **record,
            "source": row["source"],
        }
        for row, record in zip(store.file_rows(), store.files(), strict=True)
    }
    return [
        {
            "path": path,
            "size": stat.st_size,
            "modified": clock.text(
                datetime.fromtimestamp(stat.st_mtime, UTC).replace(microsecond=0)
            ),
            **records.get(path, {}),
        }
        for path, stat in sorted(store.disk_files().items())
    ]


def score_file(store: Store, file: str) -> dict:
    """Always over the whole file, whatever the settings say. Changes nothing."""
    for row in store.file_rows():
        if file_name(row) == file:
            if not row["complete"]:
                raise Refused(409, f"{file} is incomplete, so it has no entropy")
            return {"file": file, "entropy": entropy(store.path_of(row).read_bytes())}
    raise Refused(404, "there is no such file")


def delete_file(store: Store, path: str) -> None:
    target = _inside_disk(store.disk, path)
    inside = str(target.relative_to(store.disk.resolve()))
    with store.transaction():
        for row in store.file_rows():
            if str(store.path_of(row).relative_to(store.disk)) == inside:
                store.db.execute("DELETE FROM files WHERE number = ?", (row["number"],))
        store.log("INFO", f"deleted {inside}")
    # Last, so that a record never points to a file that is gone.
    target.unlink(missing_ok=True)


def _inside_disk(disk: Path, path: str) -> Path:
    asked = PurePosixPath(path)
    if asked.is_absolute() or ".." in asked.parts or "\0" in path:
        raise Refused(422, "the path must be inside the sensor's disk")
    # Follows links, so a link cannot lead outside either.
    target = (disk / asked).resolve()
    if not target.is_relative_to(disk.resolve()):
        raise Refused(422, "the path must be inside the sensor's disk")
    if not target.is_file():
        raise Refused(404, "there is no such file")
    return target


def serve(
    host: str, open_store: Callable[[], Store], restart: Callable[[str], bool]
) -> HTTPServer:
    """One request at a time. Restart returns False for an unknown service."""

    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def do_GET(self) -> None:
            self._answer(self._read)

        def do_POST(self) -> None:
            self._answer(self._change)

        def _read(self, store: Store) -> object:
            url = urlsplit(self.path)
            query = {name: values[0] for name, values in parse_qs(url.query).items()}
            match url.path:
                case "/health":
                    return health(store)
                case "/settings":
                    return store.settings()
                case "/logs":
                    lines = query.get("lines", "50")
                    if not (lines.isascii() and lines.isdigit() and len(lines) < 10):
                        raise Refused(422, "lines must be a whole number")
                    return store.logs(int(lines))
                case "/files":
                    return list_files(store)
                case "/score":
                    return score_file(store, query.get("file", ""))
            raise Refused(404, "there is no such path")

        def _change(self, store: Store) -> object:
            body = self._body()
            match self.path, body:
                case "/settings", _:
                    store.change_settings(body)
                    return store.settings()
                case "/delete", {"path": str(path), **rest} if not rest:
                    delete_file(store, path)
                    return {"deleted": path}
                case "/restart", {"service": str(service), **rest} if not rest:
                    if not restart(service):
                        raise Refused(404, "there is no such service")
                    store.log("INFO", f"service {service} restarted")
                    return {"restarted": service}
                case "/delete" | "/restart", _:
                    raise Refused(422, "the input is not valid")
            raise Refused(404, "there is no such path")

        def _body(self) -> dict:
            length = self.headers.get("Content-Length", "")
            if not length.isdecimal() or int(length) > LARGEST_BODY:
                raise Refused(422, "the input is not valid")
            try:
                body = json.loads(self.rfile.read(int(length)))
            except ValueError:
                body = None
            if not isinstance(body, dict):
                raise Refused(422, "the input must be a JSON object")
            return body

        def _answer(self, action: Callable[[Store], object]) -> None:
            try:
                with open_store() as store:
                    status, answer = 200, action(store)
            except Refused as error:
                status, answer = error.status, {"error": str(error)}
            except InvalidSetting as error:
                status, answer = 422, {"error": str(error)}
            data = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_: object) -> None:
            pass  # The sensor's own log records every change.

    return HTTPServer((host, PORT), Handler)
