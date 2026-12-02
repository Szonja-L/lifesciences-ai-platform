"""The downloadable validation report, as CSV and as HTML (spec section 5, ADR 0008).

Both are built from one `SubmissionDetail`. Messages, column names, file names and
project names all come from the client, so they are untrusted: the HTML template
escapes them and the CSV stops a spreadsheet from running them as formulas. The contact
email is deliberately left out. Nothing here reads the clock, so the same submission
always gives the same bytes.
"""

import csv
import io
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime

from jinja2 import Environment, PackageLoader, StrictUndefined

from lifesciences_platform.common.schemas import Issue, SubmissionDetail, SubmissionStatus
from lifesciences_platform.common.validation.models import Severity

CSV_HEADER = (
    "submission_id",
    "filename",
    "content_hash",
    "rule_set_version",
    "severity",
    "code",
    "row",
    "column",
    "message",
)
# A spreadsheet may treat a cell starting with one of these as a formula (OWASP, "CSV
# injection"). The last four are the full-width forms some locales also accept.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n", "\uff1d", "\uff0b", "\uff0d", "\uff20")
NOT_RECORDED = "not recorded"

_templates = Environment(
    loader=PackageLoader("lifesciences_platform.reporting", "templates"),
    autoescape=True,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)


class ReportNotAvailableError(Exception):
    """Validation did not complete. A report with no issues would look like a clean file."""


@dataclass(frozen=True)
class IssueCount:
    severity: Severity
    code: str
    count: int


def neutralise_formula(value: str) -> str:
    """Make a spreadsheet show the value as text. A leading quote is the visible price."""
    return f"'{value}" if value.startswith(FORMULA_PREFIXES) else value


def count_issues(issues: list[Issue]) -> list[IssueCount]:
    """Counts by severity and code: errors first, then the most frequent."""
    counts = Counter((issue.severity, issue.code) for issue in issues)
    return sorted(
        (IssueCount(severity, code, count) for (severity, code), count in counts.items()),
        key=lambda item: (item.severity is not Severity.ERROR, -item.count, item.code),
    )


def record_fields(submission: SubmissionDetail) -> list[tuple[str, str]]:
    """The stored record as labelled text, for the report and the screen. No contact email."""

    def from_metadata(key: str) -> str:
        value = submission.metadata.get(key)
        return NOT_RECORDED if value is None else str(value)

    return [
        ("Submission id", str(submission.id)),
        ("Status", submission.status.value),
        ("Project", from_metadata("project_name")),
        ("Client id", from_metadata("client_id")),
        ("Requested analysis", from_metadata("requested_analysis")),
        ("File name", submission.filename),
        ("Size in bytes", str(submission.size_bytes)),
        ("SHA-256", submission.content_hash),
        ("Rule set version", submission.rule_set_version or NOT_RECORDED),
        ("Submitted", _utc_text(submission.created_at)),
        ("Last updated", _utc_text(submission.updated_at)),
    ]


def build_csv(submission: SubmissionDetail) -> bytes:
    """One line per issue, each carrying the file and rule set it belongs to.

    A file with no issues gives the header line only. UTF-8 with a byte-order mark, so
    Excel reads non-English characters correctly.
    """
    _require_validated(submission)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, quoting=csv.QUOTE_ALL)
    writer.writerow(CSV_HEADER)
    for issue in submission.issues:
        cells = (
            str(submission.id),
            submission.filename,
            submission.content_hash,
            issue.rule_set_version,
            issue.severity.value,
            issue.code,
            "" if issue.row is None else str(issue.row),
            issue.column or "",
            issue.message,
        )
        writer.writerow([neutralise_formula(cell) for cell in cells])
    return buffer.getvalue().encode("utf-8-sig")


def build_html(submission: SubmissionDetail) -> bytes:
    """A self-contained page: the record, counts by code, then every issue."""
    _require_validated(submission)
    severities = Counter(issue.severity for issue in submission.issues)
    page = _templates.get_template("validation_report.html.j2").render(
        passed=submission.status is SubmissionStatus.VALIDATED,
        fields=record_fields(submission),
        error_count=severities[Severity.ERROR],
        warning_count=severities[Severity.WARNING],
        counts=count_issues(submission.issues),
        issues=submission.issues,
    )
    return page.encode("utf-8")


def _require_validated(submission: SubmissionDetail) -> None:
    if submission.status is SubmissionStatus.SUBMITTED:
        raise ReportNotAvailableError("Validation did not complete, so there is no report.")


def _utc_text(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
