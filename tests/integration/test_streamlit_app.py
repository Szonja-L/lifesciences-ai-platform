"""The screen, run headless with Streamlit's `AppTest` against a stubbed API client.

`AppTest` cannot operate a file uploader, so what happens after an upload is tested in
`tests/unit/test_api_client.py` (`submit_manifest`), and what is drawn is tested here.
"""

import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from api_client import NOT_RUNNING, ApiClient, ApiError
from lifesciences_platform.common.schemas import (
    Issue,
    SubmissionDetail,
    SubmissionPage,
    SubmissionStatus,
    SubmissionSummary,
)
from lifesciences_platform.common.validation.models import Severity

HOME = Path(__file__).parents[2] / "apps" / "streamlit_app" / "Home.py"
SUBMISSION_ID = uuid.UUID(int=3)
TIMEOUT_SECONDS = 60  # the first run imports pandas and pyarrow, which is slow on Windows


def detail(status: SubmissionStatus, *issues: Issue) -> SubmissionDetail:
    when = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
    return SubmissionDetail(
        id=SUBMISSION_ID,
        status=status,
        project_name="=2+2",
        filename="[click](http://example.org).csv",
        content_hash="a" * 64,
        size_bytes=10,
        created_at=when,
        updated_at=when,
        rule_set_version=None if status is SubmissionStatus.SUBMITTED else "v1",
        metadata={"project_name": "=2+2", "contact_email": "lab-contact@example.org"},
        issues=list(issues),
    )


def error_issue() -> Issue:
    return Issue(
        severity=Severity.ERROR,
        code="MISSING_VALUE",
        message="A value is required.",
        row=2,
        column="assay",
        rule_set_version="v1",
    )


def stub_api(monkeypatch: pytest.MonkeyPatch, record: SubmissionDetail) -> None:
    summary = SubmissionSummary(**record.model_dump(include=set(SubmissionSummary.model_fields)))
    page = SubmissionPage(items=[summary], total=1, limit=20, offset=0)
    monkeypatch.setattr(ApiClient, "list_recent", lambda self, limit: page)
    monkeypatch.setattr(ApiClient, "get", lambda self, submission_id: record)


def run(selected: bool = True) -> AppTest:
    app = AppTest.from_file(str(HOME), default_timeout=TIMEOUT_SECONDS)
    if selected:
        app.session_state["selected_id"] = SUBMISSION_ID
    app.run()
    assert not app.exception
    return app


def downloads(app: AppTest) -> list[str]:
    return [element.proto.label for element in app.get("download_button")]


def message_boxes(app: AppTest) -> str:
    """Everything drawn by an element that renders Markdown."""
    boxes = [*app.success, *app.error, *app.warning, *app.markdown, *app.caption]
    return " ".join(str(box.value) for box in boxes)


def test_incomplete_validation_is_not_shown_as_success(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_api(monkeypatch, detail(SubmissionStatus.SUBMITTED))

    app = run()

    assert not app.success
    assert "Validation did not complete" in app.warning[0].value
    assert downloads(app) == []


def test_failed_validation_shows_issues_and_both_reports(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_api(monkeypatch, detail(SubmissionStatus.VALIDATION_FAILED, error_issue()))

    app = run()

    assert not app.success
    assert "Errors: 1. Warnings: 0." in app.error[0].value
    issues = app.dataframe[1].value
    assert issues.iloc[0]["Severity"] == "🔴 error"
    assert issues.iloc[0]["Row"] == "2"
    assert downloads(app) == ["Download report (CSV)", "Download report (HTML)"]


def test_valid_submission_shows_the_stored_record_safely(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_api(monkeypatch, detail(SubmissionStatus.VALIDATED))

    app = run()

    assert "Validated and stored" in app.success[0].value
    record = dict(
        zip(app.dataframe[0].value["Field"], app.dataframe[0].value["Value"], strict=True)
    )
    assert record["Project"] == "'=2+2"  # guarded, because the table can be exported
    assert "lab-contact@example.org" not in str(record)
    assert "click" not in message_boxes(app)  # client text never rendered as Markdown
    assert downloads(app) == ["Download report (CSV)", "Download report (HTML)"]


def test_recent_submission_can_be_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_api(monkeypatch, detail(SubmissionStatus.VALIDATED))
    app = run(selected=False)
    assert not app.success
    assert app.dataframe[0].value.iloc[0]["Project"] == "'=2+2"

    next(button for button in app.button if button.label == "Show result and reports").click()
    app.run()

    assert "Validated and stored" in app.success[0].value


def test_api_not_running_is_explained(monkeypatch: pytest.MonkeyPatch) -> None:
    def unreachable(self: ApiClient, limit: int) -> SubmissionPage:
        raise ApiError(NOT_RUNNING, "The API at http://127.0.0.1:8000 is not reachable.")

    monkeypatch.setattr(ApiClient, "list_recent", unreachable)

    app = run(selected=False)

    assert "not running" in app.error[0].value
    assert "not reachable" in app.text[0].value
    assert "uvicorn" in app.code[0].value


def test_uploading_without_a_file_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_api(monkeypatch, detail(SubmissionStatus.VALIDATED))
    app = run()

    next(button for button in app.button if button.label == "Upload and validate").click()
    app.run()

    assert app.error[0].value == "Choose a CSV file first."
    assert not app.success  # the earlier result is cleared


class ChosenFile:
    """Stands in for the file a user picked: `AppTest` cannot drive the real uploader."""

    name = "manifest.csv"

    def getvalue(self) -> bytes:
        return b"a,b"


def upload_with_a_file(monkeypatch: pytest.MonkeyPatch) -> AppTest:
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs: ChosenFile())
    app = run(selected=False)
    next(button for button in app.button if button.label == "Upload and validate").click()
    app.run()
    assert not app.exception
    return app


@pytest.mark.parametrize("duplicate", [False, True])
def test_upload_shows_the_new_or_the_existing_submission(
    monkeypatch: pytest.MonkeyPatch, duplicate: bool
) -> None:
    record = detail(SubmissionStatus.VALIDATED)
    stub_api(monkeypatch, record)

    def upload(
        self: ApiClient, filename: str, content: bytes, form: dict[str, str]
    ) -> SubmissionSummary:
        assert (filename, content) == ("manifest.csv", b"a,b")
        if duplicate:
            raise ApiError("DUPLICATE_FILE", "Again.", existing_submission_id=record.id)
        return SubmissionSummary(**record.model_dump(include=set(SubmissionSummary.model_fields)))

    monkeypatch.setattr(ApiClient, "upload", upload)

    app = upload_with_a_file(monkeypatch)

    assert "Validated and stored" in app.success[0].value
    assert any("already submitted" in box.value for box in app.warning) is duplicate


def test_failed_upload_shows_the_api_message_and_no_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub_api(monkeypatch, detail(SubmissionStatus.VALIDATED))

    def upload(*args: object) -> SubmissionSummary:
        raise ApiError("DATABASE_UNAVAILABLE", "The database is unavailable. Try again later.")

    monkeypatch.setattr(ApiClient, "upload", upload)

    app = upload_with_a_file(monkeypatch)

    assert app.error[0].value == "The request did not succeed."
    assert app.text[0].value == "The database is unavailable. Try again later."
    assert not app.success
