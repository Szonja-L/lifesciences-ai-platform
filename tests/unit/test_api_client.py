"""The screen's HTTP client, against a fake transport: every way a call can fail."""

import uuid
from collections.abc import Callable

import httpx
import pytest

from api_client import (
    INVALID_FIELDS,
    NOT_RUNNING,
    TIMED_OUT,
    UNEXPECTED,
    ApiClient,
    ApiError,
    submit_manifest,
)

SUBMISSION_ID = uuid.UUID(int=7)
FORM = {"client_id": "C-001", "project_name": "Synthetic batch"}
SUMMARY = {
    "id": str(SUBMISSION_ID),
    "status": "VALIDATED",
    "project_name": "Synthetic batch",
    "filename": "m.csv",
    "content_hash": "a" * 64,
    "size_bytes": 3,
    "created_at": "2026-11-27T12:00:00Z",
    "rule_set_version": "v1",
}

Handler = Callable[[httpx.Request], httpx.Response]


def client_answering(handler: Handler) -> ApiClient:
    return ApiClient("http://api.test", transport=httpx.MockTransport(handler))


def client_returning(status: int, **body: object) -> ApiClient:
    return client_answering(lambda request: httpx.Response(status, **body))  # type: ignore[arg-type]


def client_raising(error: type[httpx.HTTPError]) -> ApiClient:
    def fail(request: httpx.Request) -> httpx.Response:
        raise error("boom")

    return client_answering(fail)


def upload_error(client: ApiClient) -> ApiError:
    with pytest.raises(ApiError) as caught:
        client.upload("m.csv", b"a,b", FORM)
    return caught.value


def test_upload_sends_the_file_as_csv_with_the_form_fields() -> None:
    seen: list[httpx.Request] = []

    def accept(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201, json=SUMMARY)

    created = client_answering(accept).upload("m.csv", b"a,b", FORM)

    assert created.id == SUBMISSION_ID
    body = seen[0].read()
    assert seen[0].url.path == "/submissions"
    assert b'filename="m.csv"\r\nContent-Type: text/csv\r\n\r\na,b' in body
    assert b'name="client_id"\r\n\r\nC-001' in body


def test_list_and_detail_are_read() -> None:
    detail = {**SUMMARY, "updated_at": SUMMARY["created_at"], "metadata": {}, "issues": []}
    page = {"items": [SUMMARY], "total": 1, "limit": 20, "offset": 0}

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/submissions":
            assert request.url.params["limit"] == "20"
            return httpx.Response(200, json=page)
        assert request.url.path == f"/submissions/{SUBMISSION_ID}"
        return httpx.Response(200, json=detail)

    client = client_answering(answer)

    assert client.list_recent(20).total == 1
    assert client.get(SUBMISSION_ID).issues == []


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (413, "FILE_TOO_LARGE"),
        (415, "UNSUPPORTED_FILE_TYPE"),
        (422, "INVALID_FILENAME"),
        (503, "DATABASE_UNAVAILABLE"),
    ],
)
def test_api_errors_keep_their_code_and_message(status: int, code: str) -> None:
    body = {"detail": {"code": code, "message": "Said by the API."}}

    error = upload_error(client_returning(status, json=body))

    assert (error.code, error.message) == (code, "Said by the API.")
    assert not error.maybe_recorded


def test_field_errors_name_the_field_but_not_the_value() -> None:
    body = {
        "detail": [
            {"loc": ["body", "client_id"], "msg": "String should match pattern", "input": "bad-id"}
        ]
    }

    error = upload_error(client_returning(422, json=body))

    assert error.code == INVALID_FIELDS
    assert error.field_errors == ("client_id: String should match pattern",)
    assert "bad-id" not in str(error.field_errors) + error.message


def test_duplicate_points_to_the_existing_submission() -> None:
    body = {
        "detail": {
            "code": "DUPLICATE_FILE",
            "message": "Already submitted.",
            "existing_submission_id": str(SUBMISSION_ID),
        }
    }

    outcome = submit_manifest(client_returning(409, json=body), "m.csv", b"a,b", FORM)

    assert (outcome.submission_id, outcome.duplicate, outcome.error) == (SUBMISSION_ID, True, None)


def test_duplicate_without_an_id_stays_an_error() -> None:
    body = {"detail": {"code": "DUPLICATE_FILE", "message": "Already submitted."}}

    outcome = submit_manifest(client_returning(409, json=body), "m.csv", b"a,b", FORM)

    assert outcome.submission_id is None
    assert outcome.error is not None and outcome.error.code == "DUPLICATE_FILE"


def test_successful_upload_outcome() -> None:
    outcome = submit_manifest(client_returning(201, json=SUMMARY), "m.csv", b"a,b", FORM)

    assert (outcome.submission_id, outcome.duplicate, outcome.error) == (SUBMISSION_ID, False, None)


@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ConnectTimeout])
def test_api_not_running(failure: type[httpx.HTTPError]) -> None:
    error = upload_error(client_raising(failure))

    assert error.code == NOT_RUNNING
    assert "http://api.test" in error.message
    assert not error.maybe_recorded


@pytest.mark.parametrize(
    ("failure", "code"), [(httpx.ReadTimeout, TIMED_OUT), (httpx.ReadError, UNEXPECTED)]
)
def test_a_lost_answer_to_an_upload_may_have_been_recorded(
    failure: type[httpx.HTTPError], code: str
) -> None:
    client = client_raising(failure)

    error = upload_error(client)

    assert (error.code, error.maybe_recorded) == (code, True)
    with pytest.raises(ApiError) as caught:
        client.list_recent(20)
    assert not caught.value.maybe_recorded  # reading changes nothing


@pytest.mark.parametrize(
    ("status", "body", "maybe_recorded"),
    [
        (500, {"text": "Internal Server Error"}, True),
        (404, {"json": {"detail": "Not Found"}}, False),
        (200, {"json": SUMMARY}, False),  # an upload must answer 201
        (201, {"text": "<html>another server</html>"}, True),
        (422, {"json": {"detail": [{"unexpected": 1}]}}, False),
    ],
)
def test_unexpected_answers_do_not_crash(
    status: int, body: dict[str, object], maybe_recorded: bool
) -> None:
    error = upload_error(client_returning(status, **body))

    assert error.code == UNEXPECTED
    assert error.maybe_recorded is maybe_recorded
