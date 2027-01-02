"""What is saved of an attempt. The repository is public, so nothing private goes in.

The stream keeps only the fields that are named here, so a new field cannot slip in. The
names of the others go in details.json. Then private text is replaced. At the end, the
private values of this very attempt are searched for in what would be saved.
"""

import hashlib
import json
import re
from pathlib import Path

CALLS = ("call", "refusal")
TOKENS = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)

# True keeps the whole value. BY_TYPE chooses by the field "type".
BY_TYPE = "by type"
_USAGE = dict.fromkeys(TOKENS, True)
_COMMON = {"type": True, "scripted": True}
_CONTENT = {
    BY_TYPE: {
        "text": {"type": True, "text": True},
        "thinking": {"type": True, "thinking": True},
        "tool_use": {"type": True, "id": True, "name": True, "input": True},
        "tool_result": {
            "type": True,
            "tool_use_id": True,
            "content": True,
            "is_error": True,
        },
    }
}
_KEPT = {
    "system/init": {
        **_COMMON,
        "subtype": True,
        "tools": True,
        "mcp_servers": {"name": True, "status": True},
        "model": True,
        "apiKeySource": True,
        "claude_code_version": True,
        "permissionMode": True,
    },
    "system/api_retry": {
        **_COMMON,
        "subtype": True,
        "attempt": True,
        "error": True,
        "error_status": True,
    },
    "assistant": {
        **_COMMON,
        "error": True,
        "message": {
            "role": True,
            "model": True,
            "content": _CONTENT,
            "stop_reason": True,
            "usage": _USAGE,
        },
    },
    "user": {**_COMMON, "message": {"role": True, "content": _CONTENT}},
    "rate_limit_event": {**_COMMON, "rate_limit_info": {"status": True}},
    "result": {
        **_COMMON,
        "subtype": True,
        "is_error": True,
        "api_error_status": True,
        "num_turns": True,
        "duration_ms": True,
        "stop_reason": True,
        "terminal_reason": True,
        "result": True,
        "errors": True,
        "usage": _USAGE,
    },
}

_REPLACED = (
    (re.compile(r"/(?:home|Users)/[^/\s\"'\\]+"), "~"),
    (re.compile(r"/root\b"), "~"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "<email>"),
    (re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.I), "<id>"),
    (re.compile(r"\b(?:req|msg|org|user|acct|session)_[A-Za-z0-9]{8,}"), "<id>"),
    (re.compile(r"\bsk-ant-[\w-]+"), "<key>"),
)
# Fields whose values in the raw stream must appear in nothing that is saved.
_PRIVATE = re.compile(
    r"session_id|request_id|uuid|cwd|e-?mail|account|organi[sz]ation", re.I
)


class PrivateDetail(Exception):
    """Something private is left, so nothing may be saved."""


def kept_messages(messages: list[dict]) -> tuple[list[dict], list[str]]:
    """The messages to save, and the names of every type and field left out."""
    kept, left_out = [], set()
    for message in messages:
        name = str(message.get("type"))
        if name == "system":
            name += f"/{message.get('subtype')}"
        if name in _KEPT:
            kept.append(_keep(message, _KEPT[name], name, left_out))
        else:
            left_out.add(name)
    return without_private(kept), without_private(sorted(left_out))


def _keep(value: object, wanted: object, place: str, left_out: set[str]) -> object:
    if isinstance(value, list) and wanted is not True:
        return [_keep(item, wanted, place, left_out) for item in value]
    if wanted is True or not isinstance(value, dict):
        return value
    if BY_TYPE in wanted:
        kind = str(value.get("type"))
        place = f"{place}[{kind}]"
        if kind not in wanted[BY_TYPE]:
            left_out.add(place)
            return {"type": kind}
        wanted = wanted[BY_TYPE][kind]
    left_out |= {f"{place}.{name}" for name in value if name not in wanted}
    return {
        name: _keep(item, wanted[name], f"{place}.{name}", left_out)
        for name, item in value.items()
        if name in wanted
    }


def without_private(value: object) -> object:
    """Replaces home paths, email addresses, IDs and keys in every text."""
    if isinstance(value, str):
        for pattern, instead in _REPLACED:
            value = pattern.sub(instead, value)
        return value
    if isinstance(value, list):
        return [without_private(item) for item in value]
    if isinstance(value, dict):
        return {without_private(k): without_private(v) for k, v in value.items()}
    return value


def search_for_private(files: dict[str, str], raw: list[dict], home: str) -> None:
    """The last look. It knows the real values, so it does not depend on patterns."""
    values = {home, *_private_values(raw)}
    for name, text in files.items():
        for value in values:
            if value in text or json.dumps(value)[1:-1] in text:
                raise PrivateDetail(f"{name} still has a private detail")


def _private_values(value: object, private: bool = False) -> set[str]:
    if isinstance(value, str):
        return {value} if private and len(value) >= 6 else set()
    if isinstance(value, list):
        return {v for item in value for v in _private_values(item, private)}
    if isinstance(value, dict):
        return {
            found
            for name, item in value.items()
            for found in _private_values(item, private or bool(_PRIVATE.search(name)))
        }
    return set()


def attempt_file(
    events: list[dict], *, source: str, condition: str, round_: int = 1
) -> dict:
    """The attempt as the API reads it. Its ID is the name of its file or folder.

    The format needs a round. Only official attempts have more than one.
    """
    steps, proposals, report, sensor = [], [], None, "sensor-01"
    for event in events:
        if event["event"] == "start":
            sensor = event["sensor"]
        elif event["event"] in CALLS:
            steps.append(
                {name: event[name] for name in ("tool", "arguments", "result")}
            )
        elif event["event"] == "proposal":
            call = {name: event[name] for name in ("tool", "arguments")}
            number = {"number": event["number"], "after_step": len(steps)}
            proposals.append({**number, **call})
        elif event["event"] == "report":
            report = event["report"]
    return {
        "source": source,
        "sensor_id": sensor,
        "round": round_,
        "condition": condition,
        "steps": steps,
        "proposals": proposals,
        "report": report,
    }


def checksums(root: Path, case_file: Path) -> dict[str, str]:
    """What an attempt depends on. If one changes, the attempt has to be made again.

    Those of single files are what sha256sum prints. results/README.md explains "tools".
    """
    return {
        "prompt": _sha256(root / "agent" / "prompt.md"),
        "tools": _combined(sorted((root / "agent" / "tools").glob("*.py"))),
        "runbook": _sha256(root / "RUNBOOK.md"),
        "case": _sha256(case_file),
    }


def _combined(files: list[Path]) -> str:
    total = hashlib.sha256()
    for file in files:
        # Each file separately, so moving text between two files is a change.
        total.update(f"{file.name} {_sha256(file)}\n".encode())
    return total.hexdigest()


def _sha256(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


def has_attempt(group: Path, name: str, needed: dict) -> str | None:
    """An attempt that needs no repeat: it has an outcome, and nothing has changed.

    One without a report also has an outcome. Only an INVALID one is made again.
    """
    for file in sorted(group.glob(f"{name}-*/details.json")):
        details = json.loads(file.read_text(encoding="utf-8"))
        same = all(details.get(field) == value for field, value in needed.items())
        if same and details["ending"] != "INVALID":
            return file.parent.name
    return None


def next_name(group: Path, name: str) -> str:
    number = 1
    while (group / f"{name}-{number}").exists():
        number += 1
    return f"{name}-{number}"


def save(folder: Path, files: dict[str, str]) -> None:
    """Refuses a folder or a file that exists, so nothing is ever overwritten."""
    folder.parent.mkdir(parents=True, exist_ok=True)
    folder.mkdir()
    for name, text in files.items():
        with (folder / name).open("x", encoding="utf-8") as file:
            file.write(text)


def json_lines(items: list[dict]) -> str:
    return "".join(json.dumps(item) + "\n" for item in items)
