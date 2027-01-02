"""Checks what the text of a case says about its sensor, at the start of the attempt.

case.json lists every such statement under "claims", and a unit test fails if the text
has a file, a status or a time that is not listed there:

    status   what the console shows: healthy, degraded or offline
    version  the version that the console shows
    files    what is true of each file that the text names: absent, complete,
             incomplete, alert, no alert, "too low" or right. The last two are about
             its score
    times    for each time in the text, what happened then: the name of a file that was
             sent, "much traffic", or a line of the log as a regular expression. With
             "since" or "for", it is the first such line, otherwise any
"""

import re
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta

WEEKDAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
_DAY = rf"(?:{'|'.join(WEEKDAYS)})"
_COUNT = rf"(?:{'|'.join(NUMBERS)})"
# Every way in which a text may say when something was.
TIME = re.compile(
    rf"(?:since |for (?={_COUNT} days))?"
    r"(?:this morning|this afternoon|this week|today|yesterday afternoon|yesterday"
    rf"|last night|last week|a week ago|(?:on )?{_DAY}|{_COUNT} days(?: ago)?)",
    re.IGNORECASE,
)
# Words about time that TIME does not know, so that no text can use them unseen.
OTHER_TIMES = re.compile(
    r"\b(?:hours?|minutes?|months?|years?|evening|noon|midnight|tonight|weekend|"
    r"o'clock|\d+ days|weeks|[ap]m|January|February|March|April|June|July|August|"
    r"September|October|November|December)\b",
    re.IGNORECASE,
)
FILE = re.compile(r"[\w-]+\.(?:txt|csv|enc|dat|zip|jpg)\b")
STATUS = re.compile(r"\b(healthy|degraded|offline)\b")


def period(words: str, now: datetime) -> tuple[datetime, datetime]:
    """What a person means by these words at this moment."""
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def hours(first: float, last: float) -> tuple[datetime, datetime]:
        return day + timedelta(hours=first), day + timedelta(hours=last)

    words = re.sub(r"^(since|for|on) ", "", words.lower())
    if words.title() in WEEKDAYS:
        back = (now.weekday() - WEEKDAYS.index(words.title())) % 7 or 7
        return hours(-24 * back, -24 * back + 24)
    if match := re.fullmatch(r"(\w+) days( ago)?", words):
        back = NUMBERS[match[1]]
        # "For two days" is less exact than "two days ago".
        return hours(-24 * back - (0 if match[2] else 12), -24 * back + 24)
    return {
        "today": hours(0, 24),
        "this morning": hours(0, 12),
        "this afternoon": hours(12, 18),
        "yesterday": hours(-24, 0),
        "yesterday afternoon": hours(-12, -6),
        "last night": hours(-6, 6),
        "this week": hours(-24 * now.weekday(), 24),
        "last week": hours(-24 * (now.weekday() + 7), -24 * now.weekday()),
        "a week ago": hours(-24 * 9, -24 * 5),
    }[words]


def times_in(text: str) -> list[str]:
    return TIME.findall(text)


def planned(case: dict) -> dict[str, datetime]:
    """When case.json sends the files that it names, and its first much traffic."""
    found = {}
    for change in case["history"].get("changes", []):
        time = datetime.fromisoformat(change["time"])
        files = change.get("files", [])
        if "file" in change:
            files = [change["file"]]
        if "rates" in change:
            found.setdefault("much traffic", time)
        found |= {file["name"]: time for file in files}
    for file in case["fault"].get("files", []):
        found[file["name"]] = datetime.fromisoformat(case["history"]["trouble"])
    return found


def status(sensor: dict) -> str:
    """As the API works it out: no report for 60 seconds, or a check that fails."""
    about_reports = re.compile(r"reports? (not|are) sent")
    sent = [line for line in sensor["logs"] if about_reports.match(line["message"])]
    if sent and sent[-1]["message"].startswith("report not sent"):
        now, since = (
            datetime.fromisoformat(time) for time in (sensor["time"], sent[-1]["time"])
        )
        if (now - since).total_seconds() > 60:
            return "offline"
    checks = sensor["health"]["checks"]
    return "healthy" if all(c["result"] == "ok" for c in checks) else "degraded"


def wrong_claims(
    case: dict, sensor: dict, real_score: Callable[[dict], float]
) -> Iterator[str]:
    """Sensor is the one in start.json. Real score calculates it from the file."""
    claims, now = case["claims"], datetime.fromisoformat(sensor["time"])
    if (said := claims.get("status")) and said != (found := status(sensor)):
        yield f"the text says {said}, but the sensor is {found}"
    shown = sensor["version"]["shown"]
    if (said := claims.get("version")) and said != shown:
        yield f"the text says that version {said} is shown, but it is {shown}"

    files = {file["name"]: file for file in sensor["files"] if "id" in file}
    for name, said in claims.get("files", {}).items():
        file = files.get(name)
        true = {"absent"} if file is None else facts(file, real_score)
        for word in said:
            if word not in true:
                yield f"the text says {word} of {name}, but it is {', '.join(true)}"

    sent = planned(case)
    for words, what in claims.get("times", {}).items():
        first, last = period(words, now)
        if what in sent:
            moments = [sent[what]]
        else:
            moments = [
                datetime.fromisoformat(line["time"])
                for line in sensor["logs"]
                if re.search(what, line["message"])
            ]
            if re.match("since|for", words, re.IGNORECASE):
                moments = moments[:1]
        if not any(first <= moment < last and moment <= now for moment in moments):
            seen = ", ".join(f"{moment:%a %Y-%m-%d %H:%M}" for moment in moments[:5])
            yield f"{words!r} is not when {what!r} was: {seen or 'never'}"


def facts(file: dict, real_score: Callable[[dict], float]) -> set[str]:
    if not file["complete"]:
        return {"incomplete"}
    real = real_score(file)
    score = "right" if file["entropy"] == real else "too low"
    if file["entropy"] > real:
        score = "too high"
    return {"complete", "alert" if file["alert"] else "no alert", score}
