"""HTTP calls from the screen to the submissions API. No Streamlit code here.

Every way a call can fail becomes one `ApiError` with a message safe to show.
"""

import uuid
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from lifesciences_platform.common.schemas import (
    ErrorDetail,
    SubmissionDetail,
    SubmissionPage,
    SubmissionSummary,
)

TIMEOUT_SECONDS = 30.0

# Codes for failures the API cannot report itself.
NOT_RUNNING = "API_NOT_REACHABLE"
TIMED_OUT = "API_TIMEOUT"
UNEXPECTED = "UNEXPECTED_RESPONSE"
INVALID_FIELDS = "INVALID_FIELDS"


class ApiError(Exception):
    """A call failed. `message` and `field_errors` may quote client text: show them as text."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        field_errors: tuple[str, ...] = (),
        existing_submission_id: uuid.UUID | None = None,
        maybe_recorded: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.field_errors = field_errors
        self.existing_submission_id = existing_submission_id
        # True when an upload may have reached the database although no answer says so.
        self.maybe_recorded = maybe_recorded


class ApiClient:
    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._transport = transport  # tests pass a fake one

    def upload(self, filename: str, content: bytes, form: dict[str, str]) -> SubmissionSummary:
        # Always sent as text/csv: what a browser reports for a CSV file varies by machine,
        # and the API still checks the extension and the contents.
        return self._call(
            SubmissionSummary,
            "POST",
            "/submissions",
            expected=201,
            changes_data=True,
            files={"file": (filename, content, "text/csv")},
            data=form,
        )

    def list_recent(self, limit: int) -> SubmissionPage:
        return self._call(SubmissionPage, "GET", "/submissions", params={"limit": limit})

    def get(self, submission_id: uuid.UUID) -> SubmissionDetail:
        return self._call(SubmissionDetail, "GET", f"/submissions/{submission_id}")

    def _call[Model: BaseModel](
        self,
        model: type[Model],
        method: str,
        path: str,
        *,
        expected: int = 200,
        changes_data: bool = False,
        **request: Any,
    ) -> Model:
        try:
            # trust_env=False: uploads must not be routed through a system proxy.
            with httpx.Client(
                base_url=self.base_url,
                timeout=TIMEOUT_SECONDS,
                transport=self._transport,
                trust_env=False,
            ) as client:
                response = client.request(method, path, **request)
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            # Nothing was sent, so nothing can have been recorded.
            raise ApiError(NOT_RUNNING, f"The API at {self.base_url} is not reachable.") from error
        except httpx.TimeoutException as error:
            raise ApiError(
                TIMED_OUT, "The API did not answer in time.", maybe_recorded=changes_data
            ) from error
        except httpx.HTTPError as error:
            raise ApiError(
                UNEXPECTED, "The connection to the API failed.", maybe_recorded=changes_data
            ) from error

        if response.status_code != expected:
            raise _error_from(response, changes_data)
        try:
            return model.model_validate_json(response.content)
        except ValidationError as error:
            raise ApiError(
                UNEXPECTED,
                f"The answer from {self.base_url} was not understood. "
                "Check that this address is the submissions API.",
                maybe_recorded=changes_data,
            ) from error


@dataclass(frozen=True)
class UploadOutcome:
    """What the screen should do after an upload."""

    submission_id: uuid.UUID | None  # the submission to show, if there is one
    duplicate: bool  # True when it is an earlier submission of the same file
    error: ApiError | None


def submit_manifest(
    client: ApiClient, filename: str, content: bytes, form: dict[str, str]
) -> UploadOutcome:
    """Upload, and treat "already submitted" as a pointer to the earlier submission."""
    try:
        created = client.upload(filename, content, form)
    except ApiError as error:
        if error.code == "DUPLICATE_FILE" and error.existing_submission_id is not None:
            return UploadOutcome(error.existing_submission_id, duplicate=True, error=None)
        return UploadOutcome(None, duplicate=False, error=error)
    return UploadOutcome(created.id, duplicate=False, error=None)


def _error_from(response: httpx.Response, changes_data: bool) -> ApiError:
    """Read either of the API's error shapes: our `{code, message}` or FastAPI's list."""
    try:
        detail = response.json()["detail"]
        if isinstance(detail, list):
            # Only the field name and the message: the submitted value is not repeated.
            fields = tuple(f"{item['loc'][-1]}: {item['msg']}" for item in detail)
            return ApiError(INVALID_FIELDS, "Some fields are not valid.", field_errors=fields)
        known = ErrorDetail.model_validate(detail)
    except (ValueError, KeyError, TypeError, IndexError):
        # Pydantic's ValidationError is a ValueError. Covers plain-text 500 pages too.
        return ApiError(
            UNEXPECTED,
            f"The API answered with an unexpected error (HTTP {response.status_code}).",
            maybe_recorded=changes_data and response.status_code >= 500,
        )
    return ApiError(known.code, known.message, existing_submission_id=known.existing_submission_id)
