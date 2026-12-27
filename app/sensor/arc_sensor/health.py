"""The sensor's readings, and the checks made from them.

A wrong entropy score fails no check: the sensor cannot know that it is wrong.
"""

from datetime import UTC, datetime

from arc_sensor import certificates, clock, rules, upgrades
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
            _version(store),
            _certificate(store),
            _link(store),
        ],
    }


def traffic(store: Store, known: dict[str, dict]) -> dict:
    """What each source sent. The same 5 minutes as the dropped traffic check.

    The busiest second can be older, so a burst can still be seen later.
    """
    now = int(store.now().timestamp())
    sources = {source: _source(source, about) for source, about in known.items()}
    for row in store.traffic_seconds():
        source = sources.setdefault(row["source"], _source(row["source"], {}))
        counts = {name: row[name] for name in ("processed", "dropped", "limited")}
        if rules.is_recent(row["second"], now):
            for name, count in counts.items():
                source[name] += count
        pieces = sum(counts.values())
        if source["busiest"] is None or pieces > source["busiest"]["pieces"]:
            moment = datetime.fromtimestamp(row["second"], UTC)
            source["busiest"] = {"pieces": pieces, "time": clock.text(moment)}
    return {
        "capacity": store.settings()["capacity"],
        "real_capacity": store.hardware.real_capacity,
        "sources": list(sources.values()),
    }


def _source(source: str, about: dict) -> dict:
    return {
        "source": source,
        "name": about.get("name"),
        "usual_per_second": about.get("usual_per_second"),
        "processed": 0,
        "dropped": 0,
        "limited": 0,
        "busiest": None,
    }


def _version(store: Store) -> dict:
    state = upgrades.state(store)
    if (upgrade := state["upgrade"]) is None:
        return _check("version", True, state["shown"])
    result = "failed" if upgrade["state"] == "failed" else "is unfinished"
    reading = f"the upgrade to {upgrade['version']} {result}: {upgrade['reason']}"
    return _check("version", False, f"{state['shown']}, {reading}")


def _certificate(store: Store) -> dict:
    if not store.settings()["certificate_checks"]:
        return _check("certificate", True, "checking is off")
    certificate = certificates.read()
    if problem := certificates.problem(certificate, store.now()):
        return _check("certificate", False, problem)
    until = clock.text(certificate.not_valid_after_utc)
    return _check("certificate", True, f"valid until {until}")


def _link(store: Store) -> dict:
    if store.settings()["link_shown_as"] == "up":
        return _check("link", True, "up")
    link = store.hardware.link
    lost = store.db.execute("SELECT SUM(lost) FROM traffic_seconds").fetchone()[0]
    reading = f"loose, {lost or 0} pieces lost in total" if link == "loose" else link
    return _check("link", link == "up", reading)


def _check(name: str, ok: bool, reading: str) -> dict:
    return {"name": name, "result": "ok" if ok else "failed", "reading": reading}
