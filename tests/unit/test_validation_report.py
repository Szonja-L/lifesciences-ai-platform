"""The CSV and HTML validation reports. No database or API needed."""

import csv
import io
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

from lifesciences_platform.common.schemas import Issue, SubmissionDetail, SubmissionStatus
from lifesciences_platform.common.validation.models import Severity
from lifesciences_platform.reporting.validation_report import (
    CSV_HEADER,
    IssueCount,
    ReportNotAvailableError,
    build_csv,
    build_html,
    count_issues,
    neutralise_formula,
)


def issue(
    code: str = "MISSING_VALUE",
    *,
    severity: Severity = Severity.ERROR,
    row: int | None = 2,
    column: str | None = "assay",
    message: str = "A value is required.",
) -> Issue:
    return Issue(
        severity=severity,
        code=code,
        message=message,
        row=row,
        column=column,
        rule_set_version="v1",
    )


def submission(
    *issues: Issue,
    status: SubmissionStatus = SubmissionStatus.VALIDATION_FAILED,
    filename: str = "manifest.csv",
    metadata: dict[str, Any] | None = None,
) -> SubmissionDetail:
    when = datetime(2026, 11, 27, 12, 30, tzinfo=UTC)
    return SubmissionDetail(
        id=uuid.UUID(int=1),
        status=status,
        project_name="Synthetic batch",
        filename=filename,
        content_hash="a" * 64,
        size_bytes=100,
        created_at=when,
        updated_at=when,
        rule_set_version=None if status is SubmissionStatus.SUBMITTED else "v1",
        metadata={
            "client_id": "C-001",
            "project_name": "Synthetic batch",
            "requested_analysis": "variant_annotation",
            "contact_email": "lab-contact@example.org",
        }
        if metadata is None
        else metadata,
        issues=list(issues),
    )


def csv_rows(report: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(report.decode("utf-8-sig"), newline="")))


def test_csv_has_one_line_per_issue_with_provenance() -> None:
    report = build_csv(submission(issue(), issue("MISSING_COLUMN", row=None, column=None)))

    header, first, second = csv_rows(report)
    assert tuple(header) == CSV_HEADER
    provenance = [str(uuid.UUID(int=1)), "manifest.csv", "a" * 64, "v1"]
    assert first == [*provenance, "error", "MISSING_VALUE", "2", "assay", "A value is required."]
    assert second[6:8] == ["", ""]
    assert report.startswith(b"\xef\xbb\xbf")


def test_csv_of_a_clean_file_is_the_header_only() -> None:
    report = build_csv(submission(status=SubmissionStatus.VALIDATED))

    assert csv_rows(report) == [list(CSV_HEADER)]


@pytest.mark.parametrize(
    "value", ["=1+1", "+1", "-1", "@SUM(A1)", "\tx", "\rx", "\nx", "\uff1d1+1"]
)
def test_formula_prefixes_are_neutralised(value: str) -> None:
    assert neutralise_formula(value) == f"'{value}"


@pytest.mark.parametrize("value", ["", "plain text", "a=b", "S-0001"])
def test_ordinary_text_is_unchanged(value: str) -> None:
    assert neutralise_formula(value) == value


def test_csv_guards_every_client_controlled_cell() -> None:
    hostile = issue(column="=cmd", message='@SUM(1), with "quotes", a comma\nand a newline')

    _, row = csv_rows(build_csv(submission(hostile, filename="=HYPERLINK(1).csv")))

    assert row[1] == "'=HYPERLINK(1).csv"
    assert row[7] == "'=cmd"
    assert row[8] == '\'@SUM(1), with "quotes", a comma\nand a newline'


def test_html_escapes_client_text() -> None:
    script = "<script>alert(1)</script>"
    hostile = submission(
        issue(column=script, message=script),
        filename=f"{script}.csv",
        metadata={"project_name": script, "client_id": '"><img src=x>'},
    )

    page = build_html(hostile).decode()

    assert "<script" not in page
    assert "<img" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_html_shows_verdict_summary_and_issues() -> None:
    page = build_html(
        submission(
            issue(),
            issue(row=3),
            issue("UNKNOWN_COLUMN", severity=Severity.WARNING, row=None, column="notes"),
        )
    ).decode()

    assert "Failed validation: 2 errors, 1 warnings." in page
    assert "<td>MISSING_VALUE</td><td>2</td>" in page
    assert "<td>3</td>" in page
    assert "<td>None</td>" not in page
    assert "a" * 64 in page
    assert "not clinical decision support" in page


def test_html_of_a_clean_file_says_so() -> None:
    page = build_html(submission(status=SubmissionStatus.VALIDATED)).decode()

    assert "Passed validation: 0 errors, 0 warnings." in page
    assert "No issues were found." in page


def test_missing_metadata_is_shown_as_not_recorded() -> None:
    page = build_html(submission(metadata={})).decode()

    assert '<th scope="row">Client id</th><td>not recorded</td>' in page


@pytest.mark.parametrize("build", [build_csv, build_html])
def test_contact_email_is_never_included(build: Any) -> None:
    assert b"lab-contact@example.org" not in build(submission(issue()))


@pytest.mark.parametrize("build", [build_csv, build_html])
def test_no_report_when_validation_did_not_complete(build: Any) -> None:
    with pytest.raises(ReportNotAvailableError):
        build(submission(status=SubmissionStatus.SUBMITTED))


def test_counts_put_errors_first_then_the_most_frequent() -> None:
    warning = issue("UNKNOWN_COLUMN", severity=Severity.WARNING)
    counts = count_issues([warning, warning, warning, issue("OUT_OF_RANGE"), issue(), issue()])

    assert counts == [
        IssueCount(Severity.ERROR, "MISSING_VALUE", 2),
        IssueCount(Severity.ERROR, "OUT_OF_RANGE", 1),
        IssueCount(Severity.WARNING, "UNKNOWN_COLUMN", 3),
    ]
