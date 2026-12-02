"""The shapes the submissions API sends, shared with everything that reads them.

The API, the validation report and the Streamlit screen all use these, so the contract
is written down once. No FastAPI or database code here (ADR 0008).
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict

from lifesciences_platform.common.validation.models import Severity


class SubmissionStatus(StrEnum):
    """Phase 1 states (spec section 3). Later phases add states with a migration."""

    SUBMITTED = "SUBMITTED"
    VALIDATED = "VALIDATED"
    VALIDATION_FAILED = "VALIDATION_FAILED"


class RequestedAnalysis(StrEnum):
    VARIANT_CALLING_QC = "variant_calling_qc"
    VARIANT_ANNOTATION = "variant_annotation"


class SubmissionSummary(BaseModel):
    """A submission without its other metadata and issues."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: SubmissionStatus
    project_name: str | None  # the one metadata field safe to list; client text
    filename: str
    content_hash: str
    size_bytes: int
    created_at: datetime
    rule_set_version: str | None  # null when the file has not been validated


class SubmissionPage(BaseModel):
    items: list[SubmissionSummary]
    total: int  # all submissions, not only this page
    limit: int
    offset: int


class Issue(BaseModel):
    severity: Severity
    code: str
    message: str
    row: int | None  # file line number; the header is line 1
    column: str | None
    rule_set_version: str


class SubmissionDetail(SubmissionSummary):
    updated_at: datetime
    # Returned as stored: tightening an upload rule must not make old records unreadable.
    metadata: dict[str, Any]
    issues: list[Issue]


class ErrorDetail(BaseModel):
    code: str
    message: str
    existing_submission_id: uuid.UUID | None = None


class ErrorResponse(BaseModel):
    detail: ErrorDetail
