"""The processing-time run against a stand-in API: failures are recorded, never hidden."""

import json
from collections.abc import Callable, Iterator
from datetime import date

import httpx
import pytest

from lifesciences_platform.analytics.kpis.batch import BatchInfo, EvaluationBatch
from lifesciences_platform.analytics.kpis.measure import FileResult
from lifesciences_platform.analytics.kpis.timing import TimingError, time_batch
from lifesciences_platform.analytics.kpis.timing_record import (
    TimedUpload,
    TimingRecord,
    UploadOutcome,
    summarise,
)
from lifesciences_platform.analytics.synthetic_batch.models import (
    Category,
    ExpectedStatus,
    SubmissionRecord,
)
from lifesciences_platform.common.schemas import SubmissionStatus

Handler = Callable[[httpx.Request], httpx.Response]


def batch_of(*names: str) -> tuple[EvaluationBatch, list[FileResult]]:
    records = tuple(
        SubmissionRecord(
            file=name,
            client_id="C-001",
            project_name="Synthetic project",
            requested_analysis="variant_annotation",
            contact_email="lab-contact@example.org",
            category=Category.CLEAN,
            features="",
            data_rows=1,
            expected_status=ExpectedStatus.VALIDATED,
            size_bytes=1,
            sha256="0" * 64,
        )
        for name in names
    )
    batch = EvaluationBatch(
        info=BatchInfo(
            generator_version="1",
            seed=1,
            reference_date=date(2026, 11, 30),
            max_data_rows=1000,
            max_header_columns=50,
        ),
        submissions=records,
        labels=(),
        uncatchable=(),
        manifests={name: name.encode() for name in names},
    )
    expected = [FileResult(record=r, status=SubmissionStatus.VALIDATED, issues=()) for r in records]
    return batch, expected


def api(upload: Handler, *, total: int = 0, stored_status: str = "VALIDATED") -> Handler:
    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/health":
            return httpx.Response(200, json={"status": "ok", "version": "9.9.9"})
        if request.method == "POST":
            return upload(request)
        if path == "/submissions":
            return httpx.Response(200, json={"total": total})
        return httpx.Response(
            200, json={"status": stored_status, "rule_set_version": "v1", "issues": []}
        )

    return handle


def accepted(status: str = "VALIDATED") -> Handler:
    return lambda request: httpx.Response(201, json={"id": "abc", "status": status})


def ticks() -> Iterator[float]:
    now = 0.0
    while True:
        yield now
        now += 0.5


def run(handler: Handler, *names: str) -> TimingRecord:
    batch, expected = batch_of(*names)
    clock = ticks()
    with httpx.Client(transport=httpx.MockTransport(handler), base_url="http://api") as client:
        return time_batch(
            client,
            batch,
            expected,
            recorded_on=date(2026, 12, 6),
            setup="stand-in",
            clock=lambda: next(clock),
        )


def test_successful_run_is_timed_and_compared() -> None:
    record = run(api(accepted()), "a.csv", "b.csv")
    assert [u.seconds for u in record.uploads] == [0.5, 0.5]
    assert record.summary.reached_final_state == 2
    assert record.compared_with_engine == 2
    assert not record.disagreements
    assert record.api_version == "9.9.9"
    assert json.loads(record.model_dump_json())["summary"]["median_seconds"] == 0.5


def test_database_that_is_not_empty_is_refused() -> None:
    with pytest.raises(TimingError, match="already holds 3"):
        run(api(accepted(), total=3), "a.csv")


def test_unreachable_api_is_refused() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(TimingError, match="ConnectError"):
        run(down, "a.csv")


def test_refused_upload_failed_request_and_unfinished_validation_are_recorded() -> None:
    def upload(request: httpx.Request) -> httpx.Response:
        body = request.read()
        if b'filename="refused.csv"' in body:
            return httpx.Response(503, json={"detail": {"code": "DATABASE_UNAVAILABLE"}})
        if b'filename="lost.csv"' in body:
            raise httpx.ReadTimeout("slow", request=request)
        if b'filename="odd.csv"' in body:
            return httpx.Response(201, text="not json")
        return httpx.Response(201, json={"id": "abc", "status": "SUBMITTED"})

    record = run(
        api(upload, stored_status="SUBMITTED"), "refused.csv", "lost.csv", "odd.csv", "stuck.csv"
    )
    assert [(u.outcome, u.detail) for u in record.uploads] == [
        (UploadOutcome.UPLOAD_REFUSED, "DATABASE_UNAVAILABLE"),
        (UploadOutcome.REQUEST_FAILED, "ReadTimeout"),
        (UploadOutcome.REQUEST_FAILED, "unreadable response"),
        (UploadOutcome.SUBMITTED, ""),
    ]
    assert record.summary.reached_final_state == 0
    assert record.summary.median_seconds is None
    assert [d.what for d in record.disagreements] == ["status SUBMITTED, engine VALIDATED"]


def test_stored_result_that_differs_from_the_engine_is_reported() -> None:
    record = run(api(accepted("VALIDATION_FAILED"), stored_status="VALIDATION_FAILED"), "a.csv")
    assert [d.what for d in record.disagreements] == ["status VALIDATION_FAILED, engine VALIDATED"]


def test_summary_uses_only_uploads_that_finished() -> None:
    uploads = tuple(
        TimedUpload(file=f"{n}.csv", data_rows=1, seconds=float(n), outcome=outcome)
        for n, outcome in [
            (9, UploadOutcome.REQUEST_FAILED),
            *((n, UploadOutcome.VALIDATED) for n in range(1, 21)),
        ]
    )
    summary = summarise(uploads)
    assert (summary.submissions, summary.reached_final_state) == (21, 20)
    assert (summary.median_seconds, summary.p95_seconds) == (10.5, 19.0)
    assert (summary.min_seconds, summary.max_seconds) == (1.0, 20.0)
    assert summary.first_upload_seconds is None
