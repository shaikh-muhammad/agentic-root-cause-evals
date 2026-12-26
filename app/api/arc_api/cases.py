"""Support cases: their states, playback of a saved attempt, and approvals (R5, R6).

Every change and its audit entries are saved in one transaction.
"""

import json
import sqlite3

from arc_api import attempts, db
from arc_api.errors import ApiError
from arc_api.models import (
    AgentReport,
    Attempt,
    AttemptSummary,
    Case,
    CaseProposal,
    NewCase,
    State,
    ToolCall,
    User,
)

# Every allowed change. Anything else is refused with 409.
NEXT_STATE: dict[tuple[str, str], State] = {
    ("open", "investigate"): "investigating",
    ("investigating", "investigate"): "investigating",
    ("investigating", "propose"): "waiting_for_approval",
    ("waiting_for_approval", "approve"): "investigating",
    ("investigating", "resolve"): "resolved",
    ("investigating", "escalate"): "escalated",
    ("investigating", "find_no_fault"): "no_fault_found",
}
ENDED = ("resolved", "escalated", "no_fault_found")
# Any other claim, or no report at all, escalates.
ENDING = {"fixed": "resolve", "no_fault": "find_no_fault"}


def next_state(state: str, action: str) -> State:
    if (state, action) not in NEXT_STATE:
        raise _conflict(f"This is not possible while the case is {_words(state)}.")
    return NEXT_STATE[state, action]


def open_case(new: NewCase, user: User) -> Case:
    with db.connect(write=True) as conn:
        sensor = conn.execute("SELECT 1 FROM sensors WHERE id = ?", (new.sensor_id,))
        if sensor.fetchone() is None:
            raise _not_found("There is no such sensor.")
        case_id = conn.execute(
            "INSERT INTO cases (sensor_id, description, state) VALUES (?, ?, 'open')",
            (new.sensor_id, new.description),
        ).lastrowid
        db.add_audit(
            conn,
            user.username,
            "case_opened",
            case_id,
            f"{new.sensor_id}: {new.description}",
        )
        return _case(_find(conn, case_id))


def get_case(case_id: int) -> Case:
    with db.connect() as conn:
        return _case(_find(conn, case_id))


def get_report(case_id: int) -> AgentReport:
    with db.connect() as conn:
        row = _find(conn, case_id)
    report = _attempt(row).report if row["state"] in ENDED else None
    if report is None:
        raise _not_found("This case has no report.")
    return report


def investigate(case_id: int, attempt_id: str | None, user: User) -> Case:
    """Plays the attempt from where it stopped to the next proposal or to the end."""
    with db.connect(write=True) as conn:
        row = _find(conn, case_id)
        state = next_state(row["state"], "investigate")
        if row["attempt"] is None:
            attempt, what = _choose(row["sensor_id"], attempt_id), "playback_started"
        elif attempt_id is None:
            attempt, what = _attempt(row), "playback_continued"
        else:
            raise _conflict("Only the first call can name an attempt.")
        label = f"{attempt.id} ({_words(attempt.source)})"
        db.add_audit(conn, user.username, what, case_id, label)

        proposals_played = row["proposals_played"]
        if proposals_played < len(attempt.proposals):
            proposal = attempt.proposals[proposals_played]
            state = next_state(state, "propose")
            steps_played = proposal.after_step
            proposals_played += 1
            detail = f"Proposal {proposal.number}: {_call(proposal)}, from {label}"
            db.add_audit(conn, "agent", "repair_proposed", case_id, detail)
        else:
            claim = attempt.report.claim if attempt.report else None
            state = next_state(state, ENDING.get(claim, "escalate"))
            steps_played = len(attempt.steps)
            said = f"Agent's claim: {_words(claim)}" if claim else "No report"
            db.add_audit(
                conn, user.username, f"case_{state}", case_id, f"{said}, from {label}"
            )

        conn.execute(
            "UPDATE cases SET state = ?, attempt = ?, steps_played = ?, "
            "proposals_played = ? WHERE id = ?",
            (state, attempt.model_dump_json(), steps_played, proposals_played, case_id),
        )
        return _case(_find(conn, case_id))


def approve(case_id: int, number: int, user: User) -> Case:
    with db.connect(write=True) as conn:
        row = _find(conn, case_id)
        state = next_state(row["state"], "approve")
        # While a case waits, the last played proposal is the one it waits for.
        if number > row["proposals_played"]:
            raise _not_found("There is no such proposal.")
        if number < row["proposals_played"]:
            raise _conflict("This proposal is already approved.")
        proposal = _attempt(row).proposals[number - 1]
        db.add_audit(
            conn,
            user.username,
            "repair_approved",
            case_id,
            f"Proposal {number}: {_call(proposal)}",
        )
        conn.execute("UPDATE cases SET state = ? WHERE id = ?", (state, case_id))
        # Later, running the approved repair on the sensor starts here.
        return _case(_find(conn, case_id))


def _choose(sensor_id: str, attempt_id: str | None) -> Attempt:
    for attempt in attempts.for_sensor(sensor_id):
        is_default = (attempt.round, attempt.condition) == (1, "without_runbook")
        if attempt.id == attempt_id or (attempt_id is None and is_default):
            return attempt
    raise _not_found("There is no such saved attempt for this sensor.")


def _find(conn: sqlite3.Connection, case_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
    if row is None:
        raise _not_found("There is no such case.")
    return row


def _attempt(row: sqlite3.Row) -> Attempt:
    return Attempt.model_validate_json(row["attempt"])


def _case(row: sqlite3.Row) -> Case:
    """Holds only what was played, so nobody sees a step before its time."""
    attempt = _attempt(row) if row["attempt"] else None
    waiting = row["state"] == "waiting_for_approval"
    played = row["proposals_played"]
    return Case(
        id=row["id"],
        sensor_id=row["sensor_id"],
        description=row["description"],
        state=row["state"],
        attempt=_summary(attempt) if attempt else None,
        steps=attempt.steps[: row["steps_played"]] if attempt else [],
        proposals=[
            CaseProposal(
                **proposal.model_dump(),
                approved=not (waiting and proposal.number == played),
            )
            for proposal in (attempt.proposals[:played] if attempt else [])
        ],
        attempts=[_summary(saved) for saved in attempts.for_sensor(row["sensor_id"])],
    )


def _summary(attempt: Attempt) -> AttemptSummary:
    fields = set(AttemptSummary.model_fields)
    return AttemptSummary(**attempt.model_dump(include=fields))


def _call(call: ToolCall) -> str:
    return f"{call.tool} {json.dumps(call.arguments)}"


def _words(code: str) -> str:
    return code.replace("_", " ")


def _not_found(message: str) -> ApiError:
    return ApiError(404, "not_found", message)


def _conflict(message: str) -> ApiError:
    return ApiError(409, "conflict", message)
