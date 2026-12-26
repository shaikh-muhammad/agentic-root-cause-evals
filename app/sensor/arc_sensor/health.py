"""The sensor's readings, and the checks made from them.

A wrong entropy score fails no check: the sensor cannot know that it is wrong.
"""

from arc_sensor import rules
from arc_sensor.store import Store


def health(store: Store) -> dict:
    used, size = store.disk_used(), store.hardware.disk_size
    now = int(store.now().timestamp())
    seconds = store.db.execute(
        "SELECT second, dropped, limited FROM traffic_seconds "
        "WHERE dropped > 0 OR limited > 0"
    ).fetchall()
    dropped = sum(row["dropped"] for row in seconds)
    recent = sum(row["dropped"] for row in seconds if rules.is_recent(row[0], now))
    stopped = ", collection stopped" if store.disk_state() == "stopped" else ""
    return {
        "disk_used": used,
        "disk_size": size,
        "dropped_total": dropped,
        "dropped_recent": recent,
        "missed_files": store.db.execute("SELECT COUNT(*) FROM missed").fetchone()[0],
        "limited_pieces": sum(row["limited"] for row in seconds),
        "checks": [
            _check(
                "disk",
                not rules.disk_warning(used, size),
                f"{used * 100 // size}% used{stopped}",
            ),
            _check(
                "dropped traffic",
                recent == 0,
                f"{recent} pieces in the last 5 minutes, {dropped} in total",
            ),
        ],
    }


def _check(name: str, ok: bool, reading: str) -> dict:
    return {"name": name, "result": "ok" if ok else "failed", "reading": reading}
