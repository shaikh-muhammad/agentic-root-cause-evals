"""Upgrades (R15). A failed check stops one, and the old program keeps running.

An upgrade puts the new package in place first, and switches the running program as its
last step. If it stops in between, the installed version is new and the running one is
still old.
"""

import hashlib
from datetime import UTC, datetime

from arc_sensor import certificates, clock, rules
from arc_sensor.releases import RELEASES, package_name, stored_package
from arc_sensor.store import UPDATES, Store

LOCK = f"{UPDATES}/upgrade.lock"
INTERRUPTED = "it was interrupted"


class NotDone(Exception):
    """Says what happened, and which version is running."""


def state(store: Store) -> dict:
    """The truth about the versions. Only "shown" follows version_label."""
    program = store.program()
    *earlier, installed = program["installed"]
    version, running = installed["version"], program["running"]
    stopped = _stopped(store)
    if version != running:
        same = stopped is not None and stopped["version"] == version
        reason = stopped["reason"] if same else INTERRUPTED
        upgrade = {"version": version, "state": "unfinished", "reason": reason}
    elif stopped is not None:
        upgrade = {**stopped, "state": "failed"}
    else:
        upgrade = None
    return {
        "installed": version,
        "running": running,
        "shown": store.settings()["version_label"] or version,
        "previous": earlier[-1]["version"] if earlier else None,
        "upgrade": upgrade,
        # The checks that failed when this version was installed with force.
        "skipped_checks": installed["skipped_checks"],
        "releases": [
            {"version": version, "needs": release.needs}
            for version, release in RELEASES.items()
            if release.sha256
        ],
    }


def failed_checks(store: Store, version: str) -> list[str]:
    release, failed = RELEASES[version], []
    used, size = store.disk_used(), store.hardware.disk_size
    if not rules.can_upgrade(used, size):
        failed.append(
            f"only {(size - used) * 100 // size}% of the disk is free, "
            f"and it needs {rules.UPGRADE_FREE_PERCENT}%"
        )
    if problem := certificates.problem(certificates.read(), store.now()):
        failed.append(f"the certificate {problem}")
    package = store.disk / UPDATES / package_name(version)
    if package.exists():
        if hashlib.sha256(package.read_bytes()).hexdigest() != release.sha256:
            failed.append(f"the package {UPDATES}/{package.name} is damaged")
    if release.needs != (running := store.program()["running"]):
        failed.append(f"it needs {release.needs}, but {running} is running")
    lock = store.disk / LOCK
    if lock.exists():
        since = datetime.fromtimestamp(int(lock.stat().st_mtime), UTC)
        failed.append(f"{LOCK} has locked upgrades since {clock.text(since)}")
    return failed


def upgrade(store: Store, version: str, force: bool = False) -> str:
    """Force skips the checks: a harmful repair that is possible on purpose."""
    program = store.program()
    installed, running = program["installed"], program["running"]
    if version == running == installed[-1]["version"]:
        raise NotDone(f"{version} is already installed and running. Nothing changed.")

    with store.transaction():
        failed = failed_checks(store, version)
        if not failed or force:
            has_space = rules.can_upgrade(store.disk_used(), store.hardware.disk_size)
            if failed:
                message = f"upgrade to {version} forced past: {'; '.join(failed)}"
                store.log("WARNING", message)
            # A lock that is forced past can belong to another user. The sensor may
            # delete that one, but not change it.
            (store.disk / LOCK).unlink(missing_ok=True)
            (store.disk / LOCK).touch()
            try:
                stopped = _install(store, version, failed, has_space)
            finally:
                (store.disk / LOCK).unlink(missing_ok=True)
        else:
            stopped = (
                f"The upgrade to {version} stopped: {'; '.join(failed)}. "
                f"{running} keeps running."
            )
            _set_stopped(store, version, "; ".join(failed))
            store.log("WARNING", stopped)
    if stopped:
        raise NotDone(stopped)
    return f"{version} is installed and running."


def _install(store: Store, version: str, skipped: list[str], space: bool) -> str | None:
    """Returns what went wrong, or None."""
    program = store.program()
    installed, running = program["installed"], program["running"]
    if installed[-1]["version"] != running:
        installed = installed[:-1]  # An unfinished upgrade, which this one replaces.
    package = store.disk / UPDATES / package_name(version)
    if not package.exists():
        store.write(package, stored_package(version).read_bytes())
        store.log("INFO", f"copied {UPDATES}/{package.name} from the local store")
    installed = [*installed, {"version": version, "skipped_checks": skipped}]
    store.save_program(installed, running)
    if not space:
        # Installing needs the space that the check asks for.
        reason = "the disk ran out of space"
        _set_stopped(store, version, reason)
        store.log("WARNING", f"upgrade to {version} is unfinished: {reason}")
        return (
            f"The upgrade to {version} is unfinished: {reason}. "
            f"{version} is installed, but {running} is still running."
        )
    _set_stopped(store, None)
    store.save_program(installed, version)
    store.log("INFO", f"upgraded from {running} to {version}")
    store.score_all_again()
    return None


def roll_back(store: Store) -> str:
    """Ends an upgrade that stopped. Without one, returns to the version before."""
    with store.transaction():
        program, stopped = store.program(), _stopped(store)
        installed, running = program["installed"], program["running"]
        version = installed[-1]["version"]
        if version != running:
            store.save_program(installed[:-1], running)
            message = (
                f"The unfinished upgrade to {version} was undone. "
                f"{running} is installed and running."
            )
        elif stopped is not None:
            message = (
                f"The failed upgrade to {stopped['version']} was given up. "
                f"{running} is installed and running."
            )
        elif len(installed) > 1:
            before = installed[-2]["version"]
            store.save_program(installed[:-1], before)
            store.score_all_again()
            message = f"Rolled back from {version}. {before} is installed and running."
        else:
            raise NotDone(
                f"There is no earlier version to return to. {running} keeps running."
            )
        _set_stopped(store, None)
        store.log("INFO", message)
    return message


def notice_changes(store: Store) -> None:
    """Finds what no upgrade here has finished, for example after a power cut."""
    with store.transaction():
        program, stopped = store.program(), _stopped(store)
        version, running = program["installed"][-1]["version"], program["running"]
        if version != running and (stopped is None or stopped["version"] != version):
            _set_stopped(store, version, INTERRUPTED)
            store.log(
                "WARNING",
                f"upgrade to {version} is unfinished: {INTERRUPTED}. "
                f"{running} is still running",
            )
        if store.scored_by() != running:
            store.log("INFO", f"program {running} started")
            store.score_all_again()


def _stopped(store: Store) -> dict | None:
    row = store.db.execute("SELECT version, reason FROM stopped_upgrade").fetchone()
    return dict(row) if row else None


def _set_stopped(store: Store, version: str | None, reason: str = "") -> None:
    store.db.execute("DELETE FROM stopped_upgrade")
    if version is not None:
        store.db.execute("INSERT INTO stopped_upgrade VALUES (?, ?)", (version, reason))
