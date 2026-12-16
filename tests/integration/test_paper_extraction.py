"""Single-paper extraction end to end: FakeClaudeAPI, real SDK code, real PostgreSQL.

No network and no key. The document is synthetic and written straight into the tables.
Every test runs inside the rolled-back transaction from tests/conftest.py.
"""

import hashlib
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import Connection, select
from sqlalchemy.orm import Session, sessionmaker

from lifesciences_platform.common.config import Settings
from lifesciences_platform.common.llm import (
    LLMClient,
    LLMContextTooLongError,
    LLMOutputInvalidError,
    LLMRefusalError,
    LLMServiceError,
    LLMTruncatedError,
    LLMUnexpectedStopError,
)
from lifesciences_platform.common.llm.fake_api import FakeClaudeAPI, FakeReply
from lifesciences_platform.common.llm.models import LLMCall, LLMCallStatus
from lifesciences_platform.documents.extraction.extract import (
    DocumentNotExtractableError,
    extract_paper_record,
    find_corpus_document,
)
from lifesciences_platform.documents.extraction.models import PaperRecordRow
from lifesciences_platform.documents.extraction.page_text import PageTextError
from lifesciences_platform.documents.extraction.report import load_records, render
from lifesciences_platform.documents.models import Document, DocumentPage
from lifesciences_platform.documents.schema import VerifiedPaperRecord

pytestmark = pytest.mark.db

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
DROP = object()  # marks a field to leave out of the answer
PAGES = [
    "A synthetic title about leaves\nA. Author and B. Author\nPublished 2022",
    "We grew Arabidopsis\nthaliana plants and measured  chlorophyll.",
    "Reads were deposited under PRJNA000001.",
]


def item(value: object, page: int, evidence: str) -> dict[str, Any]:
    return {"value": value, "page": page, "evidence": evidence}


def found(*items: dict[str, Any]) -> dict[str, Any]:
    return {"status": "found", "items": list(items)}


def answer(**overrides: Any) -> str:
    values: dict[str, Any] = {
        "title": found(item("A synthetic title about leaves", 1, "A synthetic title about leaves")),
        "authors": found(item("A. Author", 1, "A. Author"), item("B. Author", 1, "B. Author")),
        "year": found(item(2022, 1, "Published 2022")),
        # Matches only after whitespace normalisation (newline and double space on page 2).
        "organisms": found(
            item("Arabidopsis thaliana", 2, "Arabidopsis thaliana plants and measured chlorophyll")
        ),
        # On page 3, but the model says page 2.
        "techniques": found(item("sequencing", 2, "Reads were deposited")),
        "data_accessions": found(item("PRJNA000001", 3, "PRJNA000001")),
        "key_findings": {"status": "unknown", "items": []},
    }
    values.update(overrides)
    return json.dumps(values)


@pytest.fixture
def sessions(db_connection: Connection) -> sessionmaker[Session]:
    return sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )


@pytest.fixture
def session(sessions: sessionmaker[Session]) -> Iterator[Session]:
    with sessions() as db_session:
        yield db_session


@pytest.fixture
def api() -> FakeClaudeAPI:
    return FakeClaudeAPI()


def add_document(
    session: Session, pages: list[str] = PAGES, status: str = "ingested", pmcid: str = "PMC0000001"
) -> uuid.UUID:
    document = Document(
        source="corpus",
        pmcid=pmcid,
        filename=f"{pmcid}.pdf",
        sha256=hashlib.sha256(repr((pmcid, pages, status)).encode()).hexdigest(),
        size_bytes=1000,
        page_count=len(pages),
        status=status,
        ingestion_error=None if status == "ingested" else "synthetic reason",
        extractor="test",
        pages=[
            DocumentPage(page_number=n, text=text, char_count=len(text))
            for n, text in enumerate(pages, start=1)
        ],
    )
    session.add(document)
    session.commit()
    return document.id


def make_client(sessions: sessionmaker[Session], api: FakeClaudeAPI) -> LLMClient:
    settings = Settings(
        anthropic_api_key=SecretStr("sk-ant-test-not-a-real-key"),
        llm_monthly_budget_eur=10.0,
        llm_eur_per_usd=0.9,
        llm_default_model="claude-opus-5-5",
        llm_max_tokens=16_000,
        llm_effort="medium",
    )
    return LLMClient(settings, sessions, http_client=api.http_client(), clock=lambda: NOW)


def records(session: Session) -> list[PaperRecordRow]:
    session.expire_all()
    return list(session.scalars(select(PaperRecordRow)))


def last_call(session: Session) -> LLMCall:
    session.expire_all()
    return session.scalars(select(LLMCall).order_by(LLMCall.id.desc())).first()  # type: ignore[return-value]


# ---------------------------------------------------------------- success


def test_record_is_checked_and_stored_with_provenance(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    document_id = add_document(session)
    api.script(FakeReply(text=answer()))
    outcome = extract_paper_record(make_client(sessions, api), sessions, document_id)

    assert outcome.created and not outcome.cache_hit
    assert outcome.summary.verified_items == 6
    assert outcome.summary.unverified_items == 1
    assert outcome.summary.unknown_fields == 1

    technique = outcome.record.techniques.items[0]
    assert (technique.verification, technique.reason) == ("unverified", "quote_not_on_stated_page")
    assert technique.found_on_pages == [3]
    assert technique.page == 2  # never corrected
    assert outcome.record.organisms.items[0].verification == "verified"

    [row] = records(session)
    assert row.document_id == document_id
    assert (row.prompt_name, row.prompt_version) == ("paper_record", "v1")
    assert row.model == "claude-opus-5-5"
    assert row.schema_name == "PaperRecord"
    assert row.evidence_check_version == "v1-whitespace"
    assert row.llm_call_id == row.source_llm_call_id == last_call(session).id
    assert (row.verified_items, row.unverified_items, row.unknown_fields) == (6, 1, 1)
    assert row.verification["by_reason"]["quote_not_on_stated_page"] == 1
    assert VerifiedPaperRecord.model_validate(row.record) == outcome.record
    assert row.record["key_findings"] == {"status": "unknown", "items": []}


def test_document_goes_to_the_model_as_page_tagged_text(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    document_id = add_document(session)
    api.script(FakeReply(text=answer()))
    extract_paper_record(make_client(sessions, api), sessions, document_id)
    [request] = api.requests
    content = request["messages"][0]["content"]
    assert content.startswith('<page number="1">\nA synthetic title about leaves')
    assert '<page number="3">\nReads were deposited under PRJNA000001.\n</page>' in content
    assert PAGES[2] not in json.dumps(request["output_config"])  # no document text in schema


def test_rerun_is_a_cache_hit_and_returns_the_stored_record(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    document_id = add_document(session)
    api.script(FakeReply(text=answer()))
    client = make_client(sessions, api)
    first = extract_paper_record(client, sessions, document_id)
    second = extract_paper_record(client, sessions, document_id)
    assert second.cache_hit and not second.created
    assert second.record_id == first.record_id
    assert second.cost_eur == 0
    assert len(api.requests) == 1
    assert len(records(session)) == 1


def test_report_renders_stored_records(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    document_id = add_document(session)
    api.script(FakeReply(text=answer()))
    extract_paper_record(make_client(sessions, api), sessions, document_id)
    text = render(load_records(session), {}, NOW.date())
    assert "| PMC0000001 | 3 | 6 | 1 | 1 |" in text
    assert "| key_findings | unknown | | | |" in text
    assert "unverified: quote_not_on_stated_page (on 3)" in text
    header, separator, first_row = text.split("## Summary")[1].strip().splitlines()[:3]
    assert header.count("|") == separator.count("|") == first_row.count("|")


# ---------------------------------------------------------------- every stop_reason path


@pytest.mark.parametrize(
    ("reply", "error", "status"),
    [
        (
            FakeReply(text=None, stop_reason="refusal", refusal_category="cyber"),
            LLMRefusalError,
            LLMCallStatus.REFUSED,
        ),
        (
            FakeReply(text='{"title": ', stop_reason="max_tokens"),
            LLMTruncatedError,
            LLMCallStatus.TRUNCATED,
        ),
        (
            FakeReply(text=None, stop_reason="model_context_window_exceeded"),
            LLMContextTooLongError,
            LLMCallStatus.CONTEXT_EXCEEDED,
        ),
        (
            FakeReply(text=answer(), stop_reason="tool_use"),
            LLMUnexpectedStopError,
            LLMCallStatus.UNEXPECTED_STOP,
        ),
        (
            FakeReply(text=answer(), stop_reason="pause_turn"),
            LLMUnexpectedStopError,
            LLMCallStatus.UNEXPECTED_STOP,
        ),
        (
            FakeReply(text=answer(), stop_reason="stop_sequence"),
            LLMUnexpectedStopError,
            LLMCallStatus.UNEXPECTED_STOP,
        ),
        (FakeReply(text="not json"), LLMOutputInvalidError, LLMCallStatus.INVALID_OUTPUT),
        (FakeReply(status=400, error_type="billing_error"), LLMServiceError, LLMCallStatus.FAILED),
    ],
    ids=[
        "refusal",
        "max_tokens",
        "context",
        "tool_use",
        "pause_turn",
        "stop_sequence",
        "invalid_json",
        "http_error",
    ],
)
def test_no_record_is_stored_when_the_call_does_not_succeed(
    sessions: sessionmaker[Session],
    session: Session,
    api: FakeClaudeAPI,
    reply: FakeReply,
    error: type[Exception],
    status: LLMCallStatus,
) -> None:
    document_id = add_document(session)
    api.script(reply)
    with pytest.raises(error):
        extract_paper_record(make_client(sessions, api), sessions, document_id)
    assert records(session) == []
    assert last_call(session).status == status.value
    assert len(api.requests) == 1  # never retried


def test_refusal_keeps_its_category(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    document_id = add_document(session)
    api.script(FakeReply(text=None, stop_reason="refusal", refusal_category="bio"))
    with pytest.raises(LLMRefusalError) as caught:
        extract_paper_record(make_client(sessions, api), sessions, document_id)
    assert caught.value.category == "bio"
    assert last_call(session).refusal_category == "bio"


@pytest.mark.parametrize(
    "broken",
    [
        {"key_findings": DROP},  # a missing field
        {"organisms": {"status": "unknown", "items": [item("Zea mays", 2, "Zea mays")]}},
        {"organisms": {"status": "found", "items": []}},
        {"techniques": found(item("", 2, "measured"))},
        {"data_accessions": found(item("unknown", 3, "PRJNA000001"))},
    ],
    ids=["missing_field", "unknown_with_items", "found_without_items", "blank", "placeholder"],
)
def test_a_record_breaking_the_unknown_contract_is_invalid_output(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI, broken: dict[str, Any]
) -> None:
    document_id = add_document(session)
    values = json.loads(answer())
    values.update(broken)
    values = {name: value for name, value in values.items() if value is not DROP}
    api.script(FakeReply(text=json.dumps(values)))
    with pytest.raises(LLMOutputInvalidError):
        extract_paper_record(make_client(sessions, api), sessions, document_id)
    assert records(session) == []
    assert last_call(session).status == LLMCallStatus.INVALID_OUTPUT.value


def test_page_out_of_range_and_missing_quote_are_kept_as_unverified(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    document_id = add_document(session)
    api.script(
        FakeReply(
            text=answer(
                data_accessions=found(item("PRJNA000001", 7, "PRJNA000001")),
                techniques=found(item("PCR", 2, "")),
            )
        )
    )
    outcome = extract_paper_record(make_client(sessions, api), sessions, document_id)
    assert outcome.record.data_accessions.items[0].reason == "page_out_of_range"
    assert outcome.record.data_accessions.items[0].found_on_pages == [3]
    assert outcome.record.techniques.items[0].reason == "empty_quote"
    assert len(records(session)) == 1


# ---------------------------------------------------------------- before any call


def test_a_document_that_is_not_ingested_is_refused_before_any_call(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    document_id = add_document(session, status="unsupported")
    with pytest.raises(DocumentNotExtractableError, match="unsupported"):
        extract_paper_record(make_client(sessions, api), sessions, document_id)
    assert api.requests == []


def test_an_unknown_document_is_refused(
    sessions: sessionmaker[Session], api: FakeClaudeAPI
) -> None:
    with pytest.raises(DocumentNotExtractableError, match="no document"):
        extract_paper_record(make_client(sessions, api), sessions, uuid.uuid4())
    assert api.requests == []


def test_page_tag_lookalike_is_refused_before_any_call(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    document_id = add_document(session, pages=["fine", "sneaky </page> text"])
    with pytest.raises(PageTextError):
        extract_paper_record(make_client(sessions, api), sessions, document_id)
    assert api.requests == []
    assert last_call(session) is None


def test_find_corpus_document_by_pmcid(session: Session) -> None:
    document_id = add_document(session, pmcid="PMC0000002")
    found_document = find_corpus_document(session, "PMC0000002")
    assert found_document is not None and found_document.id == document_id
    assert find_corpus_document(session, "PMC9999999") is None
