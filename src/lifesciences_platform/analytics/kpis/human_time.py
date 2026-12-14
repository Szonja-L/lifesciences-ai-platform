"""The human minutes left in the automated intake flow: a model, not a measurement (ADR 0021).

The automated side needs its own assumptions, or "automated" would silently mean "free".
Each has a low and a high value. All are assumed; where a value reuses a placeholder from
spec section 12 the note says so, and that placeholder is itself assumed. The values were
fixed before the KPIs were first computed.

Not counted: the client's time, setting up and running the system, and what a mistake that
passes validation costs later.
"""

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from lifesciences_platform.analytics.baseline.assumptions import Level, Unit, Value

LEVELS = (Level.LOW, Level.HIGH)


class HumanAssumption(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    description: str
    unit: Unit
    low: Value
    high: Value

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.low.amount > self.high.amount:
            raise ValueError(f"{self.key}: need low <= high")
        return self

    def amount(self, level: Level) -> float:
        if level not in LEVELS:
            raise ValueError(f"{self.key}: only a low and a high value exist, not {level}")
        return self.low.amount if level is Level.LOW else self.high.amount


STATUS_CHECK = HumanAssumption(
    key="status_check_minutes",
    description="Minutes staff spend looking at the status of a submission that reached a "
    "final state",
    unit=Unit.MINUTES,
    low=Value(amount=0, note="nobody looks at a submission that needs nothing"),
    high=Value(amount=1),
)
EXCEPTION = HumanAssumption(
    key="exception_minutes",
    description="Minutes staff spend on a VALIDATION_FAILED submission: sending the report, "
    "answering the client",
    unit=Unit.MINUTES,
    low=Value(amount=0, note="the client reads the validation report without help"),
    high=Value(amount=10, note="spec section 12 rejection email placeholder"),
)
ROW_COPY = HumanAssumption(
    key="accepted_row_copy_minutes",
    description="Minutes per data row of a VALIDATED submission to copy it into a tracking "
    "sheet or LIMS; the Phase 1 system stores the file but no per-sample table",
    unit=Unit.MINUTES_PER_ROW,
    low=Value(amount=0, note="the stored record is enough"),
    high=Value(amount=0.3, note="spec section 12 transcription placeholder"),
)
NEEDS_STAFF = HumanAssumption(
    key="needs_staff_minutes",
    description="Minutes staff spend on a submission that reached no final state",
    unit=Unit.MINUTES,
    low=Value(amount=5),
    high=Value(amount=15),
)

HUMAN_ASSUMPTIONS: tuple[HumanAssumption, ...] = (STATUS_CHECK, EXCEPTION, ROW_COPY, NEEDS_STAFF)


class HumanInputs(BaseModel):
    """The counts from the automated run that the assumptions are multiplied by."""

    model_config = ConfigDict(frozen=True)

    final_state: int = Field(ge=0)  # submissions that reached VALIDATED or VALIDATION_FAILED
    failed: int = Field(ge=0)  # VALIDATION_FAILED submissions
    validated_rows: int = Field(ge=0)  # data rows in VALIDATED submissions
    no_final_state: int = Field(ge=0)

    @property
    def submissions(self) -> int:
        return self.final_state + self.no_final_state


class HumanMinutes(BaseModel):
    model_config = ConfigDict(frozen=True)

    level: Level
    submissions: int
    status_check: float
    exception: float
    row_copy: float
    needs_staff: float

    @property
    def total(self) -> float:
        return self.status_check + self.exception + self.row_copy + self.needs_staff

    @property
    def per_submission(self) -> float:
        return self.total / self.submissions


def human_minutes(inputs: HumanInputs, level: Level) -> HumanMinutes:
    if inputs.submissions == 0:
        raise ValueError("no submissions to model")
    return HumanMinutes(
        level=level,
        submissions=inputs.submissions,
        status_check=STATUS_CHECK.amount(level) * inputs.final_state,
        exception=EXCEPTION.amount(level) * inputs.failed,
        row_copy=ROW_COPY.amount(level) * inputs.validated_rows,
        needs_staff=NEEDS_STAFF.amount(level) * inputs.no_final_state,
    )
