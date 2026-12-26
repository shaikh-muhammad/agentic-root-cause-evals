"""The shapes of requests and responses."""

from datetime import UTC, datetime
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    model_validator,
)

UtcTime = Annotated[AwareDatetime, AfterValidator(lambda time: time.astimezone(UTC))]


class Strict(BaseModel):
    # Unknown fields are refused, so file contents can never slip in.
    model_config = ConfigDict(extra="forbid")


class Health(BaseModel):
    status: str


class Credentials(Strict):
    username: str
    password: str


class User(BaseModel):
    username: str
    role: Literal["engineer", "viewer"]


class File(Strict):
    id: str
    name: str
    type: str
    size: int = Field(ge=0)
    complete: bool
    entropy: float | None = Field(
        ge=0, le=8, description="Bits per byte. Null when the file is incomplete."
    )
    alert: Literal["high_entropy"] | None


class LogLine(Strict):
    id: str
    time: UtcTime
    level: str
    message: str


class Check(Strict):
    name: str
    result: Literal["ok", "failed"]
    reading: str


class SensorHealth(Strict):
    disk_used: int = Field(ge=0, description="Bytes.")
    disk_size: int = Field(gt=0, description="Bytes.")
    dropped_total: int = Field(ge=0)
    dropped_recent: int = Field(ge=0)
    missed_files: int = Field(ge=0)
    limited_pieces: int = Field(ge=0)
    checks: list[Check]


class Report(Strict):
    """Everything a sensor knows. Each report replaces the one before it."""

    id: str = Field(pattern=r"^[a-z0-9-]{1,32}$")
    name: str
    version: str
    health: SensorHealth
    files: list[File]
    logs: list[LogLine]


Status = Literal["healthy", "degraded", "offline"]


class SensorSummary(BaseModel):
    id: str
    name: str
    status: Status = Field(
        description="Offline after 60 seconds without a report, or degraded when "
        "any check fails."
    )
    version: str
    disk_used_percent: int
    dropped_total: int = Field(description="Pieces dropped since the first start.")
    dropped_recent: int = Field(description="Pieces dropped in the last 5 minutes.")
    last_report_at: datetime


class SensorDetail(SensorSummary):
    connection_verified: bool = Field(
        description="Whether the last report came with the sensor's own certificate. "
        "False means that nobody checked who sent it."
    )
    checks: list[Check]
    missed_files: int = Field(
        description="Files that arrived while the disk was too full to collect them."
    )
    limited_pieces: int = Field(
        description="Pieces refused by a source limit. They are not dropped traffic."
    )
    logs: list[LogLine] = Field(description="The most recent lines, oldest first.")
    latest_case_id: int | None


class ToolCall(Strict):
    tool: str
    arguments: dict[str, JsonValue]


class Step(ToolCall):
    result: str


class Proposal(ToolCall):
    number: int
    after_step: int = Field(
        ge=0, description="How many steps the agent took before this proposal."
    )


class AgentReport(Strict):
    cause: Literal[
        "disk_full",
        "too_much_traffic",
        "wrong_entropy",
        "failed_upgrade",
        "connection_fault",
        "expired_certificate",
        "no_fault",
        "unknown",
    ]
    evidence: list[str]
    action: Literal["repair", "escalate", "none"]
    proposal: ToolCall | None
    evidence_verified: bool
    check_first: str | None = Field(description="Always given when escalating.")
    claim: Literal["fixed", "not_fixed", "handed_over", "no_fault"]

    @model_validator(mode="after")
    def escalation_says_what_to_check(self) -> Self:
        if self.action == "escalate" and not self.check_first:
            raise ValueError("an escalation needs check_first")
        return self


class AttemptSummary(Strict):
    id: str
    source: Literal["scripted", "recording"] = Field(
        description="A scripted example was written by hand. It is not an AI result."
    )
    round: int = Field(ge=1)
    condition: Literal["without_runbook", "with_runbook"]


class Attempt(AttemptSummary):
    """One saved investigation. The id is the name of its file."""

    sensor_id: str
    steps: list[Step]
    proposals: list[Proposal]
    report: AgentReport | None

    @model_validator(mode="after")
    def proposals_are_in_order(self) -> Self:
        numbers = [proposal.number for proposal in self.proposals]
        if numbers != list(range(1, len(numbers) + 1)):
            raise ValueError("proposals must be numbered 1, 2, 3 and so on")
        places = [proposal.after_step for proposal in self.proposals]
        if places != sorted(places) or max(places, default=0) > len(self.steps):
            raise ValueError("after_step must be in order and within the steps")
        return self


class NewCase(Strict):
    sensor_id: str
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]


class Investigate(Strict):
    attempt: str | None = Field(
        default=None,
        description="Only on the first call. "
        "The default is round 1 without the runbook.",
    )


class Approve(Strict):
    proposal: int = Field(ge=1, strict=True)


State = Literal[
    "open",
    "investigating",
    "waiting_for_approval",
    "resolved",
    "escalated",
    "no_fault_found",
]


class CaseProposal(Proposal):
    approved: bool


class Case(BaseModel):
    id: int
    sensor_id: str
    description: str
    state: State
    attempt: AttemptSummary | None = Field(description="The attempt being played.")
    steps: list[Step] = Field(description="The steps played so far.")
    proposals: list[CaseProposal] = Field(description="The proposals played so far.")
    attempts: list[AttemptSummary] = Field(
        description="The saved attempts for this sensor."
    )


class AuditEntry(BaseModel):
    id: int
    time: datetime
    who: str
    what: str
    case_id: int | None
    detail: str
