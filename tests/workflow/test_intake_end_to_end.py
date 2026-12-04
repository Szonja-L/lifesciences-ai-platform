"""The five manifest fixtures, from upload to downloadable report (Phase 1).

Each file goes through the real API and database. The report is built from the detail
response, the way the Streamlit screen builds it: there is no report endpoint (ADR 0008).
Expected outcomes are those in tests/fixtures/manifests/README.md. The outcome table in
docs/evaluation/intake-mvp.md describes the same cases.
"""

import csv
import hashlib
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from lifesciences_platform.common.config import DEFAULT_MAX_UPLOAD_BYTES, Settings
from lifesciences_platform.common.schemas import SubmissionDetail, SubmissionStatus
from lifesciences_platform.common.validation import ValidationIssue
from lifesciences_platform.common.validation.engine import DEFAULT_MAX_MANIFEST_ROWS
from lifesciences_platform.reporting.validation_report import (
    ReportNotAvailableError,
    build_csv,
    build_html,
)
from lifesciences_platform.workflows import validate_submission as validation_step
from lifesciences_platform.workflows.models import Submission

pytestmark = pytest.mark.db

FIXTURES = Path(__file__).parents[1] / "fixtures" / "manifests"
FORM = {
    "client_id": "C-001",
    "project_name": "Synthetic exome batch A",
    "requested_analysis": "variant_annotation",
    "contact_email": "lab-contact@example.org",
}

# (severity, code, file line, column), in the order the API returns them.
Found = tuple[str, str, int | None, str | None]


@dataclass(frozen=True)
class Accepted:
    """What a fixture that passes the door is expected to end up as."""

    status: SubmissionStatus
    issues: tuple[Found, ...]


def error(code: str, row: int | None = None, column: str | None = None) -> Found:
    return ("error", code, row, column)


ACCEPTED = {
    "valid.csv": Accepted(SubmissionStatus.VALIDATED, ()),
    "missing_columns.csv": Accepted(
        SubmissionStatus.VALIDATION_FAILED,
        (
            error("MISSING_COLUMN", column="assay"),
            error("MISSING_COLUMN", column="collection_date"),
        ),
    ),
    "invalid_values.csv": Accepted(
        SubmissionStatus.VALIDATION_FAILED,
        (
            ("warning", "UNKNOWN_COLUMN", None, "notes"),
            error("INVALID_VALUE", 2, "sample_id"),
            error("INVALID_VALUE", 3, "organism"),
            error("MISSING_VALUE", 4, "assay"),
            error("INVALID_TYPE", 5, "dna_conc_ng_per_ul"),
            error("OUT_OF_RANGE", 6, "dna_conc_ng_per_ul"),
            error("INVALID_TYPE", 7, "collection_date"),
            error("OUT_OF_RANGE", 8, "collection_date"),
            error("INCONSISTENT_REFERENCE", 9, "reference_genome"),
            error("INVALID_VALUE", 10, "variant_file"),
            error("DUPLICATE_SAMPLE_ID", 11, "sample_id"),
            error("INVALID_VALUE", 12, "client_sample_label"),
            error("INVALID_VALUE", 13, "sample_type"),
        ),
    ),
    "empty.csv": Accepted(SubmissionStatus.VALIDATION_FAILED, (error("EMPTY_FILE"),)),
}
REFUSED = "unsupported_type.txt"


@pytest.fixture
def settings(upload_dir: Path) -> Settings:
    """The real default limits: the 1 KiB cap in conftest is smaller than a fixture."""
    return Settings(
        upload_dir=upload_dir,
        max_upload_bytes=DEFAULT_MAX_UPLOAD_BYTES,
        max_manifest_rows=DEFAULT_MAX_MANIFEST_ROWS,
    )


def content_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def forget(session: Session, content: bytes) -> None:
    """Remove a row left by manual testing. Rolled back with the test: nothing is lost."""
    session.execute(delete(Submission).where(Submission.content_hash == content_hash(content)))
    session.commit()


def upload(client: TestClient, session: Session, name: str, content_type: str) -> Response:
    content = (FIXTURES / name).read_bytes()
    forget(session, content)
    response: Response = client.post(
        "/submissions", files={"file": (name, content, content_type)}, data=FORM
    )
    return response


def fetch_detail(client: TestClient, submission_id: str) -> SubmissionDetail:
    response: Response = client.get(f"/submissions/{submission_id}")
    assert response.status_code == 200, response.text
    return SubmissionDetail.model_validate(response.json())


def csv_lines(report: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(report.decode("utf-8-sig"), newline="")))


def test_every_fixture_has_an_expected_outcome() -> None:
    files = {path.name for path in FIXTURES.iterdir()} - {"README.md"}

    assert files == {*ACCEPTED, REFUSED}


@pytest.mark.parametrize("name", sorted(ACCEPTED))
def test_fixture_from_upload_to_report(
    client: TestClient, session: Session, upload_dir: Path, name: str
) -> None:
    expected = ACCEPTED[name]
    content = (FIXTURES / name).read_bytes()

    response = upload(client, session, name, "text/csv")

    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    assert created["status"] == expected.status.value
    assert created["content_hash"] == content_hash(content)
    assert (upload_dir / f"{created['content_hash']}.csv").read_bytes() == content

    detail = fetch_detail(client, created["id"])
    assert detail.status is expected.status
    assert detail.rule_set_version == "v1"
    found = tuple((i.severity.value, i.code, i.row, i.column) for i in detail.issues)
    assert found == expected.issues

    lines = csv_lines(build_csv(detail))
    assert [(line["severity"], line["code"], line["row"], line["column"]) for line in lines] == [
        (severity, code, "" if row is None else str(row), column or "")
        for severity, code, row, column in expected.issues
    ]
    # Every line stays traceable to the file and the rules it was checked against.
    for line in lines:
        assert line["submission_id"] == created["id"]
        assert line["content_hash"] == created["content_hash"]
        assert line["rule_set_version"] == "v1"
        assert line["message"]

    page = build_html(detail).decode("utf-8")
    errors = sum(severity == "error" for severity, *_ in expected.issues)
    warnings = len(expected.issues) - errors
    verdict = "Passed" if expected.status is SubmissionStatus.VALIDATED else "Failed"
    assert f"{verdict} validation: {errors} errors, {warnings} warnings." in page
    assert created["id"] in page
    assert created["content_hash"] in page
    assert FORM["contact_email"] not in page


def test_unsupported_type_is_refused_and_leaves_nothing_behind(
    client: TestClient, session: Session, upload_dir: Path
) -> None:
    response = upload(client, session, REFUSED, "text/plain")

    # No submission means no detail and therefore no report for this fixture.
    assert response.status_code == 415, response.text
    assert response.json()["detail"]["code"] == "UNSUPPORTED_FILE_TYPE"
    digest = content_hash((FIXTURES / REFUSED).read_bytes())
    rows = session.scalar(
        select(func.count()).select_from(Submission).where(Submission.content_hash == digest)
    )
    assert rows == 0
    assert not upload_dir.exists() or list(upload_dir.iterdir()) == []


def test_unfinished_validation_gives_no_report(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def crash(*args: object, **kwargs: object) -> list[ValidationIssue]:
        raise RuntimeError("simulated engine failure")

    monkeypatch.setattr(validation_step, "validate_manifest", crash)

    response = upload(client, session, "valid.csv", "text/csv")

    assert response.status_code == 201, response.text
    detail = fetch_detail(client, response.json()["id"])
    assert detail.status is SubmissionStatus.SUBMITTED
    # A report without issues would make an unchecked file look clean.
    for build in (build_csv, build_html):
        with pytest.raises(ReportNotAvailableError):
            build(detail)
