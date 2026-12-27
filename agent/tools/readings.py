"""Turns the sensor's answers into short lines of text, each with an ID to cite.

File names, types, sources, paths and log messages are untrusted. They are escaped, so
they can never add a line or contain an ID. The IDs are made here from the data, and
nothing ever looks for them in the text.
"""

import json
import unicodedata
from dataclasses import dataclass

LONGEST_NAME = 200
# Long enough for every message that a sensor writes itself.
LONGEST_MESSAGE = 1000


@dataclass(frozen=True)
class Line:
    id: str
    text: str

    def __str__(self) -> str:
        return f"[{self.id}] {self.text}"


class Numbers:
    """IDs for untrusted names. A name keeps its number for the whole attempt."""

    def __init__(self) -> None:
        self._ids: dict[tuple[str, str], str] = {}

    def id(self, kind: str, name: str, digits: int) -> str:
        if (kind, name) not in self._ids:
            number = 1 + sum(1 for other, _ in self._ids if other == kind)
            self._ids[kind, name] = f"{kind}-{number:0{digits}d}"
        return self._ids[kind, name]


def escape(text: str, longest: int = LONGEST_MESSAGE) -> str:
    """For text without quotes around it, such as a message."""
    return _cut(text, longest, lambda part: _visible(part.replace("\\", "\\\\")))


def quote(text: str, longest: int | None = LONGEST_NAME) -> str:
    """A JSON string. Reading it as JSON gives the original text back."""
    if longest is None:
        return _json(text)
    return _cut(text, longest, _json)


def _json(value: object) -> str:
    return _visible(json.dumps(value, ensure_ascii=False))


def _cut(text: str, longest: int, show) -> str:
    if len(text) <= longest:
        return show(text)
    return f"{show(text[:longest])}... (cut, {len(text)} characters)"


def _visible(text: str) -> str:
    return "".join(map(_visible_character, text))


def _visible_character(character: str) -> str:
    # C: control, invisible and unassigned characters. Zl and Zp: other line breaks.
    category = unicodedata.category(character)
    if category[0] != "C" and category not in ("Zl", "Zp") and character not in "[]":
        return character
    data = character.encode("utf-16-be", "surrogatepass")
    units = (data[n : n + 2].hex() for n in range(0, len(data), 2))
    return "".join(f"\\u{unit}" for unit in units)


def health(answer: dict, sensor_time: str, reference_time: str) -> list[Line]:
    return [
        *(
            Line(
                f"health.{check['name'].replace(' ', '_')}",
                f"{check['result']}: {escape(check['reading'])}",
            )
            for check in answer["checks"]
        ),
        Line("health.missed_files", str(answer["missed_files"])),
        Line("health.limited_pieces", str(answer["limited_pieces"])),
        Line("health.sensor_clock", sensor_time),
        Line("health.reference_clock", reference_time),
    ]


def settings(answer: dict) -> list[Line]:
    return [Line(f"settings.{name}", setting(value)) for name, value in answer.items()]


def setting(value: object) -> str:
    shown = _json(value)
    if len(shown) <= LONGEST_MESSAGE:
        return shown
    return f"{shown[:LONGEST_MESSAGE]}... (cut, {len(shown)} characters)"


def logs(answer: list[dict]) -> list[Line]:
    return [
        Line(line["id"], f"{line['time']} {line['level']} {escape(line['message'])}")
        for line in answer
    ]


def version(answer: dict) -> list[Line]:
    upgrade, previous = answer["upgrade"], answer["previous"]
    skipped = "; ".join(map(escape, answer["skipped_checks"]))
    releases = (f"{r['version']} needs {r['needs']}" for r in answer["releases"])
    readings = {
        "installed": quote(answer["installed"]),
        "running": quote(answer["running"]),
        "shown": quote(answer["shown"]),
        "previous": quote(previous) if previous else "none",
        "upgrade": f"to {upgrade['version']}, {upgrade['state']}: "
        f"{escape(upgrade['reason'])}"
        if upgrade
        else "none",
        "skipped_checks": skipped or "none",
        "releases": "; ".join(releases),
    }
    return [Line(f"version.{name}", text) for name, text in readings.items()]


def certificate(answer: dict) -> list[Line]:
    return [
        Line("certificate.name", quote(answer["name"])),
        Line("certificate.valid_from", answer["valid_from"]),
        Line("certificate.valid_until", answer["valid_until"]),
        Line("certificate.state", escape(answer["message"])),
        Line("certificate.checks", "on" if answer["checks"] else "off"),
    ]


def files(answer: list[dict], numbers: Numbers) -> list[Line]:
    return [_file(file, numbers) for file in answer]


def _file(file: dict, numbers: Numbers) -> Line:
    # Never cut: delete_file needs the whole path.
    path = f"path {quote(file['path'], None)}"
    size, modified = f"{file['size']} bytes", f"modified {file['modified']}"
    if "id" not in file:
        id_ = numbers.id("disk", file["path"], digits=4)
        return Line(id_, ", ".join((path, size, modified)))
    if file["complete"]:
        alert = f"alert {file['alert']}" if file["alert"] else "no alert"
        state = f"complete, entropy {file['entropy']:.2f}, {alert}"
    else:
        state = "incomplete, no entropy"
    name, type_, source = (quote(file[key]) for key in ("name", "type", "source"))
    about = (f"name {name}", f"type {type_}", f"source {source}")
    return Line(file["id"], ", ".join((path, *about, size, state, modified)))


def score(answer: dict) -> list[Line]:
    text = f"entropy over the whole file: {answer['entropy']:.2f}"
    return [Line(f"score.{answer['file']}", text)]


def traffic(answer: dict, numbers: Numbers) -> list[Line]:
    return [
        Line("traffic.capacity_setting", f"{answer['capacity']} pieces per second"),
        Line("traffic.real_capacity", f"{answer['real_capacity']} pieces per second"),
        *(_source(source, numbers) for source in answer["sources"]),
    ]


def _source(source: dict, numbers: Numbers) -> Line:
    if source["name"] is None:
        about = "is unknown, usual rate unknown"
    else:
        usual = source["usual_per_second"]
        about = f"is {quote(source['name'])}, usually {usual} per second"
    counts = ", ".join(
        f"{source[name]} {name}" for name in ("processed", "dropped", "limited")
    )
    busiest = source["busiest"]
    when = f"{busiest['pieces']} at {busiest['time']}" if busiest else "none"
    return Line(
        numbers.id("source", source["source"], digits=2),
        f"{quote(source['source'])} {about}. Last 5 minutes: {counts}. "
        f"Busiest second: {when}",
    )
