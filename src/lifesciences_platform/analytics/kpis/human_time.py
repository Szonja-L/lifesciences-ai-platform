"""The human minutes left in the automated intake flow: a model, not a measurement (ADR 0021).

The automated side needs its own assumptions, or "automated" would silently mean "free".
Each has a low and a high level, and every value is assumed. Phase 1 sends no email and
stores no sample rows, so in the **high** case staff still answer each failed submission and
still copy each accepted row, and they do it at the rates of the simulated baseline scenario
the automated flow is compared with: an email costs what the baseline charges for an email in
that scenario, a copied row what it charges for a transcribed row. Only the checking itself is
gone. In the **low** case the client reads the report and the stored file is the record.

A submission that reaches no final state is checked by hand at both levels, and is charged what
the simulated baseline charges for that file in the scenario compared.

Not counted: the client's time, setting up and running the system, and what a mistake that
passes validation costs later.
"""

from collections.abc import Sequence
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from lifesciences_platform.analytics.baseline.assumptions import (
    BY_KEY,
    Level,
    Parameters,
    Unit,
    Value,
)
from lifesciences_platform.analytics.baseline.model import Submission, submission_cost
from lifesciences_platform.analytics.kpis.baseline_link import BaselineModel

LEVELS = (Level.LOW, Level.HIGH)


class HumanAssumption(BaseModel):
    """A low value, and a high value that is either its own or the baseline's."""

    model_config = ConfigDict(frozen=True)

    key: str
    description: str
    unit: Unit
    low: Value
    high: Value | None = None  # its own high value, assumed here
    high_follows: str | None = None  # or: the baseline assumption whose value it takes

    @model_validator(mode="after")
    def _one_high_and_ordered(self) -> Self:
        if (self.high is None) == (self.high_follows is None):
            raise ValueError(f"{self.key}: give either a high value or a baseline key to follow")
        if self.high is not None and self.low.amount > self.high.amount:
            raise ValueError(f"{self.key}: need low <= high")
        if self.high_follows is not None:
            if self.high_follows not in BY_KEY:
                raise ValueError(f"{self.key}: unknown baseline assumption {self.high_follows!r}")
            if BY_KEY[self.high_follows].unit is not self.unit:
                raise ValueError(f"{self.key}: unit differs from {self.high_follows!r}")
        return self

    def amount(self, level: Level, baseline: Parameters) -> float:
        """The value at `level`, in the baseline scenario with parameters `baseline`."""
        if level not in LEVELS:
            raise ValueError(f"{self.key}: only a low and a high value exist, not {level}")
        if level is Level.LOW:
            return self.low.amount
        if self.high is not None:
            return self.high.amount
        assert self.high_follows is not None
        return float(getattr(baseline, self.high_follows))


STATUS_CHECK = HumanAssumption(
    key="status_check_minutes",
    description="Minutes staff spend looking at the status of a submission that reached a "
    "final state",
    unit=Unit.MINUTES,
    low=Value(amount=0, note="nobody looks at a submission that needs nothing"),
    high=Value(amount=2),
)
EXCEPTION = HumanAssumption(
    key="exception_minutes",
    description="Minutes staff spend on a VALIDATION_FAILED submission: writing to the client "
    "(Phase 1 sends no email)",
    unit=Unit.MINUTES,
    low=Value(amount=0, note="the client reads the validation report without help"),
    high_follows="rejection_email_minutes",
)
ROW_COPY = HumanAssumption(
    key="accepted_row_copy_minutes",
    description="Minutes per data row of a VALIDATED submission to copy it into a tracking "
    "sheet or LIMS (the Phase 1 system stores the file, not a table of samples)",
    unit=Unit.MINUTES_PER_ROW,
    low=Value(amount=0, note="the stored file is the record"),
    high_follows="transcribe_per_row_minutes",
)
WARNING_DECISION = HumanAssumption(
    key="warning_decision_minutes",
    description="Minutes staff spend deciding on a VALIDATED submission that has warnings "
    "(an approval point in spec section 10; Phase 1 accepts it automatically)",
    unit=Unit.MINUTES,
    low=Value(amount=0, note="accepted automatically, as in Phase 1"),
    high=Value(amount=5),
)

HUMAN_ASSUMPTIONS: tuple[HumanAssumption, ...] = (
    STATUS_CHECK,
    EXCEPTION,
    ROW_COPY,
    WARNING_DECISION,
)


class HumanInputs(BaseModel):
    """The counts from the automated run that the assumptions are multiplied by."""

    model_config = ConfigDict(frozen=True)

    final_state: int = Field(ge=0)  # submissions that reached VALIDATED or VALIDATION_FAILED
    failed: int = Field(ge=0)  # VALIDATION_FAILED submissions
    validated_rows: int = Field(ge=0)  # data rows in VALIDATED submissions
    warning_only: int = Field(ge=0)  # VALIDATED submissions with at least one warning
    no_final_state_files: tuple[str, ...] = ()  # files left SUBMITTED

    @property
    def no_final_state(self) -> int:
        return len(self.no_final_state_files)

    @property
    def submissions(self) -> int:
        return self.final_state + self.no_final_state


class HumanMinutes(BaseModel):
    """Modelled minutes at one level, against one scenario of the simulated baseline."""

    model_config = ConfigDict(frozen=True)

    level: Level
    scenario: str  # the simulated baseline scenario compared with
    submissions: int
    status_check: float
    exception: float
    row_copy: float
    warning_decision: float
    needs_staff: float

    @property
    def total(self) -> float:
        return (
            self.status_check
            + self.exception
            + self.row_copy
            + self.warning_decision
            + self.needs_staff
        )

    @property
    def per_submission(self) -> float:
        return self.total / self.submissions


def hand_check_minutes(
    files: Sequence[str], submissions: Sequence[Submission], parameters: Parameters
) -> float:
    """What the simulated baseline charges for checking these files by hand."""
    by_name = {s.file: s for s in submissions}
    unknown = [name for name in files if name not in by_name]
    if unknown:
        # A silent zero would make a crash look free.
        raise ValueError(f"{unknown[0]!r} is not in the simulated baseline's inputs")
    return sum(submission_cost(by_name[name], parameters).total_minutes for name in files)


def human_minutes(
    inputs: HumanInputs, level: Level, baseline: BaselineModel, scenario: str
) -> HumanMinutes:
    if inputs.submissions == 0:
        raise ValueError("no submissions to model")
    parameters = baseline.scenarios[scenario].parameters
    return HumanMinutes(
        level=level,
        scenario=scenario,
        submissions=inputs.submissions,
        status_check=STATUS_CHECK.amount(level, parameters) * inputs.final_state,
        exception=EXCEPTION.amount(level, parameters) * inputs.failed,
        row_copy=ROW_COPY.amount(level, parameters) * inputs.validated_rows,
        warning_decision=WARNING_DECISION.amount(level, parameters) * inputs.warning_only,
        needs_staff=hand_check_minutes(
            inputs.no_final_state_files, baseline.submissions, parameters
        ),
    )
