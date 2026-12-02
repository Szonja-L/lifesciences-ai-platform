"""The submission screen (run from the repository root: streamlit run apps/streamlit_app/Home.py).

Talks to the API over HTTP only. One rule throughout: `st.error`, `st.success` and the
other message boxes render Markdown, so they only ever get fixed text and counts. Text
that came from a client or the API goes through `st.text` or a table.
"""

import uuid
from datetime import UTC

import streamlit as st

from api_client import NOT_RUNNING, ApiClient, ApiError, submit_manifest
from lifesciences_platform.common.config import get_settings
from lifesciences_platform.common.schemas import (
    RequestedAnalysis,
    SubmissionDetail,
    SubmissionPage,
    SubmissionStatus,
    SubmissionSummary,
)
from lifesciences_platform.common.validation.models import Severity
from lifesciences_platform.reporting.validation_report import (
    build_csv,
    build_html,
    neutralise_formula,
    record_fields,
)

RECENT_LIMIT = 20
SEVERITY_LABEL = {Severity.ERROR: "🔴 error", Severity.WARNING: "🟡 warning"}


def show_table(rows: list[dict[str, str]]) -> None:
    # The table has its own "download as CSV" button, so the formula guard applies here too.
    safe = [{key: neutralise_formula(value) for key, value in row.items()} for row in rows]
    st.dataframe(safe, hide_index=True, width="stretch")


def show_error(error: ApiError) -> None:
    if error.code == NOT_RUNNING:
        st.error("The API is not running or cannot be reached. Start it, then reload this page.")
        st.text(error.message)
        st.code("python -m uvicorn lifesciences_platform.api.main:app", language="powershell")
        return
    st.error("The request did not succeed.")
    st.text(error.message)
    for field_error in error.field_errors:
        st.text(f"- {field_error}")
    if error.maybe_recorded:
        st.warning(
            "The file may have been recorded all the same. "
            "Check the recent submissions before uploading it again."
        )


def upload_form(client: ApiClient) -> ApiError | None:
    """Draw the form and handle a click on it. Returns the error of a failed upload."""
    with st.form("upload"):
        file = st.file_uploader("Sample manifest (CSV, at most 5 MB)", type=["csv"])
        client_id = st.text_input("Client id", placeholder="C-001")
        project_name = st.text_input("Project name", placeholder="Synthetic exome batch A")
        analysis = st.selectbox("Requested analysis", [item.value for item in RequestedAnalysis])
        contact_email = st.text_input("Contact email", placeholder="lab-contact@example.org")
        submitted = st.form_submit_button("Upload and validate", type="primary")
    if not submitted:
        return None

    # Whatever happens next, an earlier result must not pass for the result of this upload.
    st.session_state["selected_id"] = None
    st.session_state["duplicate"] = False
    if file is None:
        st.error("Choose a CSV file first.")
        return None

    form = {
        "client_id": client_id,
        "project_name": project_name,
        "requested_analysis": analysis,
        "contact_email": contact_email,
    }
    with st.spinner("Uploading and validating..."):
        outcome = submit_manifest(client, file.name, file.getvalue(), form)
    if outcome.error is not None:
        show_error(outcome.error)
        return outcome.error
    st.session_state["selected_id"] = outcome.submission_id
    st.session_state["duplicate"] = outcome.duplicate
    return None


def show_result(client: ApiClient, submission_id: uuid.UUID) -> None:
    st.subheader("Result")
    if st.session_state.get("duplicate"):
        st.warning(
            "This exact file was already submitted. Below is that earlier submission; "
            "what you just typed into the form was not saved."
        )
    try:
        submission = client.get(submission_id)
    except ApiError as error:
        st.warning("The submission is recorded, but its results could not be loaded.")
        st.text(f"Submission id: {submission_id}")
        show_error(error)
        return

    show_verdict(submission)
    show_table([{"Field": label, "Value": value} for label, value in record_fields(submission)])
    if submission.issues:
        st.markdown("**Issues** (row is the line number in the file; the header is line 1)")
        show_table(
            [
                {
                    "Severity": SEVERITY_LABEL[issue.severity],
                    "Code": issue.code,
                    "Row": "" if issue.row is None else str(issue.row),
                    "Column": issue.column or "",
                    "Message": issue.message,
                }
                for issue in submission.issues
            ]
        )
    if submission.status is not SubmissionStatus.SUBMITTED:
        show_downloads(submission)


def show_verdict(submission: SubmissionDetail) -> None:
    errors = sum(issue.severity is Severity.ERROR for issue in submission.issues)
    warnings = len(submission.issues) - errors
    if submission.status is SubmissionStatus.VALIDATED:
        st.success(f"Validated and stored. Errors: 0. Warnings: {warnings}.")
    elif submission.status is SubmissionStatus.VALIDATION_FAILED:
        st.error(
            f"Validation failed. Errors: {errors}. Warnings: {warnings}. "
            "Correct the file and upload it again."
        )
    else:
        st.warning(
            "Validation did not complete. This file has not been checked, so it is neither "
            "valid nor invalid. It needs staff attention; uploading the same file again "
            "will not check it."
        )


def show_downloads(submission: SubmissionDetail) -> None:
    name = f"validation-report-{submission.id}"
    left, right = st.columns(2)
    left.download_button(
        "Download report (CSV)",
        data=build_csv(submission),
        file_name=f"{name}.csv",
        mime="text/csv",
        on_click="ignore",
    )
    right.download_button(
        "Download report (HTML)",
        data=build_html(submission),
        file_name=f"{name}.html",
        mime="text/html",
        on_click="ignore",
    )


def show_recent(page: SubmissionPage) -> None:
    st.subheader("Recent submissions")
    if not page.items:
        st.text("No submissions yet.")
        return
    st.caption(f"Newest first. Showing {len(page.items)} of {page.total}.")
    show_table(
        [
            {
                "Submitted (UTC)": _when(item),
                "Project": item.project_name or "",
                "File": item.filename,
                "Status": item.status.value,
                "Rules": item.rule_set_version or "",
                "Id": str(item.id)[:8],
            }
            for item in page.items
        ]
    )
    labels = {
        item.id: f"{_when(item)} | {item.project_name or item.filename} | {str(item.id)[:8]}"
        for item in page.items
    }
    st.selectbox(
        "Open a submission",
        list(labels),
        format_func=lambda item_id: labels[item_id],
        key="to_open",
    )
    st.button("Show result and reports", on_click=_open_chosen)


def _open_chosen() -> None:
    st.session_state["selected_id"] = st.session_state["to_open"]
    st.session_state["duplicate"] = False


def _when(item: SubmissionSummary) -> str:
    return item.created_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M")


def main() -> None:
    st.set_page_config(page_title="Submission intake", layout="wide")
    st.title("Submission intake")
    st.caption(
        "Checks a sample manifest and its metadata. Not clinical decision support. "
        "Use synthetic or public data only."
    )
    client = ApiClient(str(get_settings().api_base_url))

    upload_error = upload_form(client)
    # Read after the upload, so a new submission is already in the list.
    try:
        recent = client.list_recent(RECENT_LIMIT)
    except ApiError as error:
        if upload_error is None or upload_error.code != error.code:  # do not say it twice
            show_error(error)
        recent = None

    selected_id = st.session_state.get("selected_id")
    if selected_id is not None:
        show_result(client, selected_id)
    if recent is not None:
        show_recent(recent)


main()
