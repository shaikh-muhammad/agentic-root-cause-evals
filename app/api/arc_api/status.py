"""A sensor's status (R2), worked out from its last report."""

from datetime import datetime, timedelta

from arc_api.models import Status

OFFLINE_AFTER = timedelta(seconds=60)


def status(last_report_at: datetime, checks: list[dict], now: datetime) -> Status:
    if now - last_report_at >= OFFLINE_AFTER:
        return "offline"
    if any(check["result"] == "failed" for check in checks):
        return "degraded"
    return "healthy"


def with_status(sensor: dict, now: datetime) -> dict:
    """Adds the status and the readings to a stored sensor."""
    health = sensor["health"]
    last_report_at = datetime.fromisoformat(sensor["last_report_at"])
    return {
        **sensor,
        **health,
        "status": status(last_report_at, health["checks"], now),
        # Rounded down, so 79.9 never looks like the 80% limit.
        "disk_used_percent": health["disk_used"] * 100 // health["disk_size"],
    }
