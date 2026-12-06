"""The batch's labels and index, with its own copy of the issue codes (spec section 9).

Restated on purpose: see the package docstring.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ExpectedCode(StrEnum):
    """Codes a manifest in the batch can be expected to raise.

    The upload-only codes are missing: a refused upload creates no submission.
    """

    EMPTY_FILE = "EMPTY_FILE"
    MALFORMED_CSV = "MALFORMED_CSV"
    NO_DATA_ROWS = "NO_DATA_ROWS"
    TOO_MANY_ROWS = "TOO_MANY_ROWS"
    TOO_MANY_COLUMNS = "TOO_MANY_COLUMNS"
    MISSING_COLUMN = "MISSING_COLUMN"
    UNKNOWN_COLUMN = "UNKNOWN_COLUMN"
    MISSING_VALUE = "MISSING_VALUE"
    INVALID_TYPE = "INVALID_TYPE"
    INVALID_VALUE = "INVALID_VALUE"
    OUT_OF_RANGE = "OUT_OF_RANGE"
    DUPLICATE_SAMPLE_ID = "DUPLICATE_SAMPLE_ID"
    INCONSISTENT_REFERENCE = "INCONSISTENT_REFERENCE"


class ExpectedSeverity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


def severity_of(code: ExpectedCode) -> ExpectedSeverity:
    if code is ExpectedCode.UNKNOWN_COLUMN:
        return ExpectedSeverity.WARNING
    return ExpectedSeverity.ERROR


class Category(StrEnum):
    """What was done to a file, as far as rule set v1 is concerned."""

    CLEAN = "clean"  # may still hold a mistake the rule set cannot catch
    WARNING_ONLY = "warning_only"
    CELL_ERRORS = "cell_errors"
    HEADER_ERRORS = "header_errors"
    FILE_ERROR = "file_error"


class ExpectedStatus(StrEnum):
    VALIDATED = "VALIDATED"
    VALIDATION_FAILED = "VALIDATION_FAILED"


class HiddenKind(StrEnum):
    """Realistic mistakes that no rule in set v1 covers."""

    DUPLICATE_VARIANT_FILE = "duplicate_variant_file"
    DUPLICATE_CLIENT_SAMPLE_LABEL = "duplicate_client_sample_label"
    IMPLAUSIBLE_COLLECTION_YEAR = "implausible_collection_year"


class _Row(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Label(_Row):
    """One planted mistake that rule set v1 should report."""

    file: str
    row: int | None = Field(ge=2)  # file line number; None for file and header level
    column: str | None  # None for file level and for a header cell with no name
    expected_code: ExpectedCode
    severity: ExpectedSeverity
    mutation: str


class UncatchableLabel(_Row):
    """One planted mistake that rule set v1 cannot report, so it has no expected code."""

    file: str
    row: int = Field(ge=2)
    column: str
    mutation: HiddenKind
    related_row: int | None = Field(ge=2)  # the earlier row a duplicate was copied from


class SubmissionRecord(_Row):
    """One line of the batch index: the file and the form fields it would be sent with."""

    file: str
    client_id: str
    project_name: str
    requested_analysis: str
    contact_email: str
    category: Category
    features: str  # valid but awkward things about the file, separated by ';'
    data_rows: int = Field(ge=0)  # sample rows the generator wrote
    expected_status: ExpectedStatus
    size_bytes: int = Field(ge=0)
    sha256: str
