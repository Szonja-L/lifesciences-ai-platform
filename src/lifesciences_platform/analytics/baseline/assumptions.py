"""The assumptions behind the simulated manual baseline, each with a low, central and high value.

Every value names its own basis: a source in `SOURCES` that someone can open, or none, which
means "assumed". A source is only attached to the value it supports. The central values for the
five spec assumptions are the placeholders in track-a-spec.md section 12, which are themselves
assumed.

Orientation: for every assumption a low value makes manual work cheaper or more accurate, so
"all low" is the scenario most favourable to the manual process and "all high" the least.
"""

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Unit(StrEnum):
    MINUTES = "minutes"
    MINUTES_PER_ROW = "minutes per row"
    SHARE = "share"  # a fraction from 0 to 1, shown as a percentage


class Source(BaseModel):
    """A public source that was opened and read for this task."""

    model_config = ConfigDict(frozen=True)

    key: str
    citation: str
    url: str
    measured: str = Field(description="What the source measured, in its own terms")
    transfer: str = Field(description="Why the figure is only related to manifest checking")


class Value(BaseModel):
    model_config = ConfigDict(frozen=True)

    amount: float = Field(ge=0)
    source: str | None = None  # a key in SOURCES, or None for "assumed"
    note: str = ""

    @property
    def basis(self) -> str:
        return self.source if self.source is not None else "assumed"


class Assumption(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    description: str
    unit: Unit
    low: Value
    central: Value
    high: Value

    @model_validator(mode="after")
    def _ordered_and_in_range(self) -> Self:
        if not self.low.amount <= self.central.amount <= self.high.amount:
            raise ValueError(f"{self.key}: need low <= central <= high")
        if self.unit is Unit.SHARE and self.high.amount > 1:
            raise ValueError(f"{self.key}: a share cannot be above 1")
        for value in (self.low, self.central, self.high):
            if value.source is not None and value.source not in SOURCES:
                raise ValueError(f"{self.key}: unknown source {value.source!r}")
        return self

    def value(self, level: "Level") -> float:
        return {Level.LOW: self.low, Level.CENTRAL: self.central, Level.HIGH: self.high}[
            level
        ].amount


class Level(StrEnum):
    LOW = "low"
    CENTRAL = "central"
    HIGH = "high"


SEE_2015 = Source(
    key="See 2015",
    citation=(
        "See, J. E. (2015). Visual inspection reliability for precision manufactured parts. "
        "Human Factors, 57(8). doi:10.1177/0018720815602389"
    ),
    url="https://www.osti.gov/servlets/purl/1236203",
    measured=(
        "Accepted manuscript, line 56: 'For most inspection tasks, missed defects typically "
        "range from 20% to 30% (Drury & Fox, 1975).' Line 272: 'Inspectors detected an average "
        "of 85% (SD = 10%) of defective items in Part 1' of the study itself. Both checked "
        "against the manuscript text on 2026-12-05."
    ),
    transfer=(
        "Visual inspection of manufactured parts, not of spreadsheet cells; the 20% to 30% "
        "figure is quoted from Drury & Fox (1975), which was not read for this task."
    ),
)

SOURCES: dict[str, Source] = {SEE_2015.key: SEE_2015}

SPEC = "spec section 12 placeholder"

ASSUMPTIONS: tuple[Assumption, ...] = (
    Assumption(
        key="fixed_check_minutes",
        description="Minutes to open one manifest and check it by eye, fixed part",
        unit=Unit.MINUTES,
        low=Value(amount=2),
        central=Value(amount=5, note=SPEC),
        high=Value(amount=15),
    ),
    Assumption(
        key="per_row_minutes",
        description="Additional minutes per data row read",
        unit=Unit.MINUTES_PER_ROW,
        low=Value(amount=0.1),
        central=Value(amount=0.5, note=SPEC),
        high=Value(amount=1.0),
    ),
    Assumption(
        key="faulty_file_rows_read",
        description=(
            "Share of data rows read in a file whose file-level fault shows on opening "
            "(EMPTY_FILE, NO_DATA_ROWS, TOO_MANY_ROWS, TOO_MANY_COLUMNS), once the fault is "
            "noticed; a missed fault means every row is read, and a MALFORMED_CSV file is "
            "always read in full"
        ),
        unit=Unit.SHARE,
        low=Value(amount=0, note="rejected on sight, as the validator stops at a file fault"),
        central=Value(amount=0, note="same as low"),
        high=Value(amount=1, note="every row read before the fault is noticed"),
    ),
    Assumption(
        key="miss_file_header",
        description="Share of file- and header-level rule mistakes a manual check misses",
        unit=Unit.SHARE,
        low=Value(amount=0),
        central=Value(amount=0.02),
        high=Value(amount=0.10),
    ),
    Assumption(
        key="miss_cell_row",
        description="Share of cell- and row-level rule mistakes a manual check misses",
        unit=Unit.SHARE,
        low=Value(amount=0.05),
        central=Value(amount=0.10, note=SPEC),
        high=Value(
            amount=0.30,
            source=SEE_2015.key,
            note="upper end of the 20% to 30% missed defects quoted for visual inspection",
        ),
    ),
    Assumption(
        key="miss_uncatchable",
        description="Share of mistakes rule set v1 cannot catch that a manual check misses",
        unit=Unit.SHARE,
        low=Value(amount=0.20),
        central=Value(amount=0.50),
        high=Value(amount=0.90),
    ),
    Assumption(
        key="rejection_email_minutes",
        description="Minutes to write one rejection email",
        unit=Unit.MINUTES,
        low=Value(amount=5),
        central=Value(amount=10, note=SPEC),
        high=Value(amount=20),
    ),
    Assumption(
        key="transcribe_per_row_minutes",
        description="Minutes per data row to transcribe an accepted manifest into a tracking sheet",
        unit=Unit.MINUTES_PER_ROW,
        low=Value(amount=0.1),
        central=Value(amount=0.3, note=SPEC),
        high=Value(amount=0.6),
    ),
)

BY_KEY: dict[str, Assumption] = {a.key: a for a in ASSUMPTIONS}


class Parameters(BaseModel):
    """One value per assumption: what a single scenario is computed with."""

    model_config = ConfigDict(frozen=True)

    fixed_check_minutes: float = Field(ge=0)
    per_row_minutes: float = Field(ge=0)
    faulty_file_rows_read: float = Field(ge=0, le=1)
    miss_file_header: float = Field(ge=0, le=1)
    miss_cell_row: float = Field(ge=0, le=1)
    miss_uncatchable: float = Field(ge=0, le=1)
    rejection_email_minutes: float = Field(ge=0)
    transcribe_per_row_minutes: float = Field(ge=0)


def parameters_at(level: Level, overrides: dict[str, Level] | None = None) -> Parameters:
    """Every assumption at `level`, except those named in `overrides`."""
    overrides = overrides or {}
    unknown = set(overrides) - set(BY_KEY)
    if unknown:
        raise KeyError(f"unknown assumption(s): {sorted(unknown)}")
    return Parameters.model_validate(
        {a.key: a.value(overrides.get(a.key, level)) for a in ASSUMPTIONS}
    )


class Scenario(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    parameters: Parameters


def scenarios() -> list[Scenario]:
    """Central, all low, all high, then each assumption alone at low and at high."""
    result = [
        Scenario(name="central", parameters=parameters_at(Level.CENTRAL)),
        Scenario(name="all_low", parameters=parameters_at(Level.LOW)),
        Scenario(name="all_high", parameters=parameters_at(Level.HIGH)),
    ]
    for assumption in ASSUMPTIONS:
        for level in (Level.LOW, Level.HIGH):
            result.append(
                Scenario(
                    name=f"{assumption.key}={level}",
                    parameters=parameters_at(Level.CENTRAL, {assumption.key: level}),
                )
            )
    return result
