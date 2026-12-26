"""The rules for alerts, disk, traffic and upgrades (R11, R12, R13, R15), as plain
calculations.
"""

DISK_WARNING_PERCENT = 80
UPGRADE_FREE_PERCENT = 20
# A loose link loses the same pieces every time: one in four of each traffic file.
LOOSE_LINK_LOSES_EVERY = 4
RECENT_SECONDS = 5 * 60

# What the sender says the type is. Compressed data always looks random.
COMPRESSED_TYPES = frozenset(
    {
        "application/gzip",
        "application/vnd.rar",
        "application/x-7z-compressed",
        "application/x-bzip2",
        "application/x-xz",
        "application/zip",
        "application/zstd",
        "audio/mpeg",
        "image/gif",
        "image/jpeg",
        "image/png",
        "image/webp",
        "video/mp4",
    }
)


def alert(entropy: float | None, type_: str, limit: float) -> str | None:
    """Takes the rounded score. An incomplete file has none, so it has no alert."""
    if entropy is None or entropy < limit or type_.lower() in COMPRESSED_TYPES:
        return None
    return "high_entropy"


def disk_state(previous: str, used: int, size: int, stop_percent: int) -> str:
    """Collection stops at stop_percent, and starts again only below the warning."""
    if used * 100 >= size * stop_percent:
        return "stopped"
    if not disk_warning(used, size):
        return "ok"
    return "stopped" if previous == "stopped" else "warning"


def disk_warning(used: int, size: int) -> bool:
    return used * 100 >= size * DISK_WARNING_PERCENT


def can_upgrade(used: int, size: int) -> bool:
    return (size - used) * 100 >= size * UPGRADE_FREE_PERCENT


def link_loses(link: str, line_number: int) -> bool:
    return link == "loose" and line_number % LOOSE_LINK_LOSES_EVERY == 0


def has_capacity(processed: int, capacity: int, real_capacity: int) -> bool:
    """Whether one more piece fits in a second that already had this many."""
    return processed < min(capacity, real_capacity)


def is_recent(second: int, now: int) -> bool:
    # A later second also counts, so turning the clock back never hides a drop.
    return now - second < RECENT_SECONDS
