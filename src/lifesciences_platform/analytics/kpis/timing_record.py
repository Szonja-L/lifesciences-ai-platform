"""The recorded processing-time measurement: one machine, one run, not reproducible to the byte.

Kept apart from the code that makes the measurement, so that reading a record needs no HTTP
client.
"""

import json
import math
import statistics
from datetime import date
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, computed_field

from lifesciences_platform.analytics.kpis.batch import KpiInputError

TIMING_FILE = "processing_time.json"
DEFINITION = (
    "Wall-clock seconds from sending POST /submissions to receiving the response with "
    "status VALIDATED or VALIDATION_FAILED."
)


class UploadOutcome(StrEnum):
    VALIDATED = "VALIDATED"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    SUBMITTED = "SUBMITTED"  # accepted, but validation did not complete
    UPLOAD_REFUSED = "upload_refused"  # any answer other than 201
    REQUEST_FAILED = "request_failed"  # no readable answer


FINAL_OUTCOMES = frozenset({UploadOutcome.VALIDATED, UploadOutcome.VALIDATION_FAILED})


class TimedUpload(BaseModel):
    model_config = ConfigDict(frozen=True)

    file: str
    data_rows: int = Field(ge=0)
    seconds: float = Field(ge=0)
    outcome: UploadOutcome
    http_status: int | None = None
    detail: str = ""  # an error code or exception class name, never client text


class Disagreement(BaseModel):
    """The API stored something other than what the engine returns for the same file."""

    model_config = ConfigDict(frozen=True)

    file: str
    what: str


class TimingSummary(BaseModel):
    """Times cover only the uploads that reached a final state."""

    model_config = ConfigDict(frozen=True)

    submissions: int
    reached_final_state: int
    total_seconds: float | None
    mean_seconds: float | None
    median_seconds: float | None
    p95_seconds: float | None  # nearest rank
    min_seconds: float | None
    max_seconds: float | None
    first_upload_seconds: float | None  # shown because a first request can be slower


class TimingRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    definition: str = DEFINITION
    recorded_on: date
    batch_seed: int
    generator_version: str
    rule_set_version: str
    api_version: str
    python_version: str
    platform: str
    setup: str  # how the API and database were run, written by whoever ran it
    uploads: tuple[TimedUpload, ...]
    compared_with_engine: int = Field(ge=0)  # stored results read back and compared
    disagreements: tuple[Disagreement, ...] = ()

    @computed_field  # type: ignore[prop-decorator]
    @property
    def summary(self) -> TimingSummary:
        return summarise(self.uploads)


def _rounded(value: float) -> float:
    return round(value, 4)


def summarise(uploads: tuple[TimedUpload, ...]) -> TimingSummary:
    times = sorted(u.seconds for u in uploads if u.outcome in FINAL_OUTCOMES)
    first = uploads[0] if uploads else None
    first_seconds = first.seconds if first and first.outcome in FINAL_OUTCOMES else None
    if not times:
        return TimingSummary(
            submissions=len(uploads),
            reached_final_state=0,
            total_seconds=None,
            mean_seconds=None,
            median_seconds=None,
            p95_seconds=None,
            min_seconds=None,
            max_seconds=None,
            first_upload_seconds=None,
        )
    return TimingSummary(
        submissions=len(uploads),
        reached_final_state=len(times),
        total_seconds=_rounded(sum(times)),
        mean_seconds=_rounded(statistics.fmean(times)),
        median_seconds=_rounded(statistics.median(times)),
        p95_seconds=_rounded(times[math.ceil(0.95 * len(times)) - 1]),
        min_seconds=_rounded(times[0]),
        max_seconds=_rounded(times[-1]),
        first_upload_seconds=None if first_seconds is None else _rounded(first_seconds),
    )


def record_bytes(record: TimingRecord) -> bytes:
    return (json.dumps(record.model_dump(mode="json"), indent=2) + "\n").encode("utf-8")


def load_record(path: Path) -> TimingRecord:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("expected a JSON object")
        raw.pop("summary", None)  # always computed from the uploads
        return TimingRecord.model_validate(raw)
    except (OSError, ValueError) as error:
        raise KpiInputError(f"could not read the timing record {path}: {error}") from None
