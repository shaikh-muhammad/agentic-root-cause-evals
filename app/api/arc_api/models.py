"""The shapes of requests and responses."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field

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


class LogLine(Strict):
    id: str
    time: UtcTime
    level: str
    message: str


class Report(Strict):
    """Everything a sensor knows. Each report replaces the one before it."""

    id: str = Field(pattern=r"^[a-z0-9-]{1,32}$")
    name: str
    version: str
    files: list[File]
    logs: list[LogLine]


class SensorSummary(BaseModel):
    id: str
    name: str
    version: str
    last_report_at: datetime


class SensorDetail(SensorSummary):
    logs: list[LogLine] = Field(description="The most recent lines, oldest first.")
