"""Compares answers of the API with its OpenAPI file (R7).

The first line on stdin is the OpenAPI file. Then each line is one answer, as JSON:
{"method", "path", "status", "type", "body"}. For each one it prints a line of JSON: a
list with everything that is not as described, or an empty list.

An operation that the file does not describe must not exist: it may only answer 404 or
405, in the one error format.
"""

import json
import re
import sys
from datetime import datetime

from jsonschema import Draft202012Validator, FormatChecker

FORMATS = FormatChecker(formats=())


@FORMATS.checks("date-time", raises=ValueError)
def is_time_with_zone(value: object) -> bool:
    if not isinstance(value, str):
        return True
    return datetime.fromisoformat(value).tzinfo is not None


def closed(part: object) -> object:
    """A field that is not described counts as an error too."""
    if isinstance(part, list):
        return [closed(item) for item in part]
    if not isinstance(part, dict):
        return part
    part = {name: closed(item) for name, item in part.items()}
    if part.get("type") == "object" and isinstance(part.get("properties"), dict):
        part.setdefault("additionalProperties", False)
    return part


class Contract:
    def __init__(self, openapi: dict) -> None:
        self._components = closed(openapi["components"])
        self._operations = [
            (method.upper(), _pattern(path), operation["responses"])
            for path, methods in openapi["paths"].items()
            for method, operation in methods.items()
        ]

    def problems(self, answer: dict) -> list[str]:
        status = str(answer["status"])
        for method, pattern, responses in self._operations:
            if method == answer["method"] and pattern.fullmatch(answer["path"]):
                if status not in responses:
                    return [f"the status {status} is not described"]
                content = responses[status].get("content", {})
                break
        else:
            if status not in ("404", "405"):
                return [f"this operation is not described, but it answers {status}"]
            schema = {"$ref": "#/components/schemas/Error"}
            content = {"application/json": {"schema": schema}}
        type_ = answer["type"].split(";")[0]
        if type_ not in content:
            return [f"the content type {type_!r} is not described for {status}"]
        try:
            body = json.loads(answer["body"])
        except ValueError:
            return ["the body is not JSON"]
        schema = {**closed(content[type_]["schema"]), "components": self._components}
        validator = Draft202012Validator(schema, format_checker=FORMATS)
        return [
            f"{error.json_path}: {error.message[:300]}"
            for error in validator.iter_errors(body)
        ]


def _pattern(path: str) -> re.Pattern:
    parts = re.split(r"(\{\w+\})", path)
    return re.compile("".join("[^/]+" if p[:1] == "{" else re.escape(p) for p in parts))


def main() -> None:
    contract = Contract(json.loads(sys.stdin.readline()))
    for line in sys.stdin:
        print(json.dumps(contract.problems(json.loads(line))), flush=True)


if __name__ == "__main__":
    main()
