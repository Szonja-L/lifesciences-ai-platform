"""Measure processing time through the running API and its database (ADR 0021).

The batch is uploaded once, one file at a time, with no warm-up upload and no retry: a
failure is recorded as a submission that reached no final state. After the last upload every
stored submission is read back (outside the timing) and compared with what the engine
returns for the same bytes, so the KPIs computed from the engine are known to hold for the
whole workflow.

The API must start with an empty database. That protects real data from 200 extra rows and
keeps a repeated file from being refused.
"""

import platform
import time
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

import httpx

from lifesciences_platform.analytics.kpis.batch import EvaluationBatch
from lifesciences_platform.analytics.kpis.measure import FileResult
from lifesciences_platform.analytics.kpis.timing_record import (
    FINAL_OUTCOMES,
    Disagreement,
    TimedUpload,
    TimingRecord,
    UploadOutcome,
)
from lifesciences_platform.analytics.synthetic_batch.models import SubmissionRecord
from lifesciences_platform.common.validation import RULE_SET_V1

Clock = Callable[[], float]
IssueKey = tuple[str, str, int | None, str | None]  # severity, code, row, column


class TimingError(RuntimeError):
    """The measurement cannot start: the API is unreachable or its database is not empty."""


def check_ready(client: httpx.Client) -> str:
    """Return the API version, refusing an API that is down or already holds submissions."""
    try:
        health = client.get("/health")
        health.raise_for_status()
        version = str(health.json()["version"])
        page = client.get("/submissions", params={"limit": 1})
        page.raise_for_status()
        total = int(page.json()["total"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        raise TimingError(
            f"the API did not answer /health and /submissions properly ({type(error).__name__})"
        ) from None
    if total != 0:
        raise TimingError(
            f"the API's database already holds {total} submission(s); use an empty one"
        )
    return version


def _upload(
    client: httpx.Client, record: SubmissionRecord, content: bytes, clock: Clock
) -> tuple[TimedUpload, str | None]:
    """Send one file. Returns the timed outcome and the submission id when one was given."""
    form = {
        "client_id": record.client_id,
        "project_name": record.project_name,
        "requested_analysis": record.requested_analysis,
        "contact_email": record.contact_email,
    }
    response: httpx.Response | None = None
    failure = ""
    started = clock()
    try:
        response = client.post(
            "/submissions", files={"file": (record.file, content, "text/csv")}, data=form
        )
    except httpx.HTTPError as error:
        failure = type(error).__name__
    seconds = round(clock() - started, 4)

    outcome, status_code, submission_id = UploadOutcome.REQUEST_FAILED, None, None
    if response is not None:
        status_code = response.status_code
        body = _json_object(response)
        if status_code != 201:
            outcome = UploadOutcome.UPLOAD_REFUSED
            detail = body.get("detail")
            failure = str(detail.get("code", "")) if isinstance(detail, dict) else ""
        else:
            try:
                outcome = UploadOutcome(body["status"])
                submission_id = str(body["id"])
            except (KeyError, ValueError):
                failure = "unreadable response"
    timed = TimedUpload(
        file=record.file,
        data_rows=record.data_rows,
        seconds=seconds,
        outcome=outcome,
        http_status=status_code,
        detail=failure,
    )
    return timed, submission_id


def _json_object(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _differences(client: httpx.Client, submission_id: str, expected: FileResult) -> list[str]:
    try:
        response = client.get(f"/submissions/{submission_id}")
        response.raise_for_status()
        body = response.json()
        status = str(body["status"])
        version = body["rule_set_version"]
        stored: Counter[IssueKey] = Counter(
            (i["severity"], i["code"], i["row"], i["column"]) for i in body["issues"]
        )
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        return [f"stored result could not be read ({type(error).__name__})"]
    direct: Counter[IssueKey] = Counter(
        (str(i.severity), str(i.code), i.row, i.column) for i in expected.issues
    )
    found = []
    if status != str(expected.status):
        found.append(f"status {status}, engine {expected.status}")
    if status in FINAL_OUTCOMES and version != RULE_SET_V1.version:
        found.append(f"rule set {version}, expected {RULE_SET_V1.version}")
    if stored != direct:
        found.append(
            f"issues differ: {sum((stored - direct).values())} only stored, "
            f"{sum((direct - stored).values())} only from the engine"
        )
    return found


def time_batch(
    client: httpx.Client,
    batch: EvaluationBatch,
    expected: Sequence[FileResult],
    *,
    recorded_on: date,
    setup: str,
    clock: Clock = time.perf_counter,
) -> TimingRecord:
    """Upload every submission of the batch, then check what was stored."""
    api_version = check_ready(client)
    uploads: list[TimedUpload] = []
    stored: list[tuple[str, FileResult]] = []
    by_file = {result.record.file: result for result in expected}
    for record in batch.submissions:
        timed, submission_id = _upload(client, record, batch.manifests[record.file], clock)
        uploads.append(timed)
        if submission_id is not None:
            stored.append((submission_id, by_file[record.file]))

    disagreements = [
        Disagreement(file=result.record.file, what=what)
        for submission_id, result in stored
        for what in _differences(client, submission_id, result)
    ]
    return TimingRecord(
        recorded_on=recorded_on,
        batch_seed=batch.info.seed,
        generator_version=batch.info.generator_version,
        rule_set_version=RULE_SET_V1.version,
        api_version=api_version,
        python_version=platform.python_version(),
        platform=f"{platform.system()} {platform.release()}",
        setup=setup,
        uploads=tuple(uploads),
        compared_with_engine=len(stored),
        disagreements=tuple(disagreements),
    )
