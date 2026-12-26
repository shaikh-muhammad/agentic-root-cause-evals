"""A sensor in a folder, and pieces to send it."""

import base64
import json

from arc_sensor.replay import read_inbox, replay
from arc_sensor.store import Hardware, Store

HARDWARE = Hardware(disk_size=10_000, real_capacity=5)


def piece(number, total, data, *, file_id="f1", source="10.0.0.1", **changes):
    return {
        "source": source,
        "file_id": file_id,
        "name": "notes.txt",
        "type": "text/plain",
        "piece": number,
        "pieces": total,
        "data": base64.b64encode(data).decode(),
        **changes,
    }


def whole(file_id, data=b"x", **changes):
    """A file in one piece."""
    return piece(1, 1, data, file_id=file_id, **changes)


class Sensor:
    def __init__(self, folder, hardware=HARDWARE):
        self.folder = folder
        self.hardware = hardware
        self.data_dir = folder / "sensor" / "data"
        self.store = Store(self.data_dir, hardware)
        self._sent = 0

    def restart(self):
        self.store.db.close()
        self.store = Store(self.data_dir, self.hardware)

    def write(self, file, pieces, time=None):
        """One piece per second from 09:00:00, or all of them at the same time."""
        lines = [
            json.dumps({"time": time or f"2026-12-25T09:00:{second:02d}Z", **p})
            for second, p in enumerate(pieces)
        ]
        file.write_text("\n".join(lines) + "\n")
        return file

    def replay(self, *pieces):
        replay(self.store, self.write(self.folder / "traffic.jsonl", pieces))

    def send(self, *pieces, time="2026-12-25T09:01:00Z"):
        """New traffic for a running sensor."""
        self._sent += 1
        self.write(self.store.inbox / f"{self._sent:04d}.jsonl", pieces, time)
        read_inbox(self.store)

    def fill(self, size, name="debug/filler.log"):
        """Makes the whole disk use exactly this many bytes."""
        filler = self.store.disk / name
        filler.unlink(missing_ok=True)
        filler.write_bytes(bytes(size - self.store.disk_used()))

    @property
    def files(self):
        return self.store.files()

    @property
    def messages(self):
        return [line["message"] for line in self.store.logs()]

    @property
    def warnings(self):
        logs = self.store.logs()
        return [line["message"] for line in logs if line["level"] == "WARNING"]

    def content(self, file_id):
        return (self.store.disk / "files" / f"{file_id}.bin").read_bytes()
