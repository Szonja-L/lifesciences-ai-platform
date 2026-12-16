"""LLMClient end to end: real SDK code, FakeClaudeAPI, real PostgreSQL (ADR 0014).

No network and no API key: the key below is a placeholder the fake never checks.
Every test runs inside the rolled-back transaction from tests/conftest.py.
"""

import logging
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import BaseModel, SecretStr
from sqlalchemy import Connection, func, select
from sqlalchemy.orm import Session, sessionmaker

from lifesciences_platform.common.config import Settings
from lifesciences_platform.common.llm import (
    BudgetExceededError,
    BudgetNotConfiguredError,
    LLMClient,
    LLMContextTooLongError,
    LLMNotConfiguredError,
    LLMOutputInvalidError,
    LLMRefusalError,
    LLMServiceError,
    LLMTruncatedError,
    LLMUnexpectedStopError,
    UnknownModelPriceError,
    load_prompt,
)
from lifesciences_platform.common.llm.fake_api import FAKE_REQUEST_ID, FakeClaudeAPI, FakeReply
from lifesciences_platform.common.llm.models import LLMCacheEntry, LLMCall, LLMCallStatus

pytestmark = pytest.mark.db

FAKE_KEY = "sk-ant-test-not-a-real-key"
NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
DOCUMENT = "Synthetic test document about leaf chlorophyll. It has two sentences."
VALID_JSON = (
    '{"first_sentence": "Synthetic test document about leaf chlorophyll.", "sentence_count": 2}'
)
PROMPT = load_prompt("smoke_test", "v1")

# FakeReply defaults: 1,000 input and 500 output tokens on Opus 5.5
# = (1,000 x 4 + 500 x 20) / 1M = 0.014 USD; at 0.9 EUR/USD = 0.0126 EUR.
EXPECTED_USD = Decimal("0.014")
EXPECTED_EUR = Decimal("0.0126")


class SmokeAnswer(BaseModel):
    first_sentence: str
    sentence_count: int


@pytest.fixture
def sessions(db_connection: Connection) -> sessionmaker[Session]:
    # Commits inside the client become savepoints; the test's rollback undoes them all.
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


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "anthropic_api_key": SecretStr(FAKE_KEY),
        "llm_monthly_budget_eur": 10.0,
        "llm_eur_per_usd": 0.9,
        "llm_default_model": "claude-opus-5-5",
        "llm_max_tokens": 16_000,
        "llm_effort": "medium",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def make_client(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, **overrides: object
) -> LLMClient:
    return LLMClient(
        make_settings(**overrides), sessions, http_client=api.http_client(), clock=lambda: NOW
    )


def ask(client: LLMClient, document: str = DOCUMENT, model: str | None = None) -> SmokeAnswer:
    return client.parse(
        prompt=PROMPT, document_text=document, output_model=SmokeAnswer, model=model
    ).output


def calls(session: Session) -> list[LLMCall]:
    session.expire_all()
    return list(session.scalars(select(LLMCall).order_by(LLMCall.id)))


def add_spend(session: Session, cost_eur: str, when: datetime, status: str = "succeeded") -> None:
    session.add(
        LLMCall(
            created_at=when,
            status=status,
            model="claude-opus-5-5",
            prompt_name="smoke_test",
            prompt_version="v1",
            prompt_sha256="0" * 64,
            output_schema_name="SmokeAnswer",
            input_sha256="0" * 64,
            cache_key="0" * 64,
            max_tokens=16_000,
            effort="medium",
            reserved_eur=Decimal(cost_eur),
            cost_eur=Decimal(cost_eur),
        )
    )
    session.commit()


# ---------------------------------------------------------------- success and cache


def test_success_returns_output_logs_cost_and_caches(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    api.script(FakeReply(text=VALID_JSON, thinking_tokens=200))
    result = make_client(sessions, api).parse(
        prompt=PROMPT, document_text=DOCUMENT, output_model=SmokeAnswer
    )

    assert result.output == SmokeAnswer(
        first_sentence="Synthetic test document about leaf chlorophyll.", sentence_count=2
    )
    assert result.cache_hit is False
    assert result.model == "claude-opus-5-5"
    assert result.prompt_ref == "smoke_test@v1"
    assert result.request_id == FAKE_REQUEST_ID
    assert result.cost_eur == EXPECTED_EUR

    [row] = calls(session)
    assert row.status == LLMCallStatus.SUCCEEDED.value
    assert (row.input_tokens, row.output_tokens, row.thinking_tokens) == (1_000, 500, 200)
    assert row.cost_usd == EXPECTED_USD
    assert row.cost_eur == EXPECTED_EUR
    assert row.eur_per_usd == Decimal("0.9")
    assert row.reserved_eur > row.cost_eur  # the worst case was booked, then replaced
    assert row.prompt_sha256 == PROMPT.sha256
    assert row.stop_reason == "end_turn"

    entry = session.get_one(LLMCacheEntry, result.cache_key)
    assert entry.llm_call_id == row.id
    assert entry.output == result.output.model_dump(mode="json")


def test_identical_request_is_served_from_cache_at_zero_cost(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    api.script(FakeReply(text=VALID_JSON))
    client = make_client(sessions, api)
    first = client.parse(prompt=PROMPT, document_text=DOCUMENT, output_model=SmokeAnswer)
    second = client.parse(prompt=PROMPT, document_text=DOCUMENT, output_model=SmokeAnswer)

    assert len(api.requests) == 1  # the second call never reached the API
    assert second.cache_hit is True
    assert second.output == first.output
    assert second.cost_eur == 0
    assert second.source_call_id == first.call_id
    assert second.request_id is None
    statuses = [row.status for row in calls(session)]
    assert statuses == [LLMCallStatus.SUCCEEDED.value, LLMCallStatus.CACHE_HIT.value]


def test_cache_hit_needs_neither_key_nor_budget(
    sessions: sessionmaker[Session], api: FakeClaudeAPI
) -> None:
    api.script(FakeReply(text=VALID_JSON))
    ask(make_client(sessions, api))
    unconfigured = make_client(
        sessions,
        api,
        anthropic_api_key=None,
        llm_monthly_budget_eur=None,
        llm_eur_per_usd=None,
    )
    assert ask(unconfigured).sentence_count == 2
    assert len(api.requests) == 1


def test_other_document_or_model_is_not_a_cache_hit(
    sessions: sessionmaker[Session], api: FakeClaudeAPI
) -> None:
    api.script(FakeReply(text=VALID_JSON))
    client = make_client(sessions, api)
    ask(client)
    ask(client, document=DOCUMENT + " Changed.")
    ask(client, model="claude-haiku-5-5")
    assert len(api.requests) == 3
    assert api.requests[2]["model"] == "claude-haiku-5-5"


# ---------------------------------------------------------------- budget (acceptance)


@pytest.mark.parametrize("unset", [{"llm_monthly_budget_eur": None}, {"llm_eur_per_usd": None}])
def test_refuses_when_budget_is_not_configured(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI, unset: dict[str, None]
) -> None:
    with pytest.raises(BudgetNotConfiguredError):
        ask(make_client(sessions, api, **unset))
    assert api.requests == []
    assert calls(session) == []


def test_refuses_a_call_that_could_pass_the_cap(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    # Worst case of one call here is about 0.29 EUR (16,000 output tokens at $20/M,
    # plus the input bound, at 0.9 EUR/USD). 9.80 already spent leaves less than that.
    add_spend(session, "9.80", NOW)
    with pytest.raises(BudgetExceededError) as caught:
        ask(make_client(sessions, api))
    assert caught.value.committed_eur == Decimal("9.80")
    assert caught.value.cap_eur == Decimal("10.0")
    assert api.requests == []
    assert len(calls(session)) == 1  # nothing was booked for the refused call


def test_open_reservations_count_against_the_cap(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    add_spend(session, "9.80", NOW, status=LLMCallStatus.RESERVED.value)  # crashed mid-call
    with pytest.raises(BudgetExceededError):
        ask(make_client(sessions, api))
    assert api.requests == []


def test_last_months_spend_does_not_count(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    add_spend(session, "9.80", datetime(2026, 11, 30, 23, 59, tzinfo=UTC))
    api.script(FakeReply(text=VALID_JSON))
    assert ask(make_client(sessions, api)).sentence_count == 2


def test_zero_cap_refuses_every_live_call(
    sessions: sessionmaker[Session], api: FakeClaudeAPI
) -> None:
    with pytest.raises(BudgetExceededError):
        ask(make_client(sessions, api, llm_monthly_budget_eur=0.0))
    assert api.requests == []


def test_calls_stop_once_real_spend_reaches_the_cap(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    """Spend accumulates across calls, and the client stops before the cap, not after."""
    api.script(FakeReply(text=VALID_JSON))
    client = make_client(sessions, api, llm_monthly_budget_eur=0.35, llm_max_tokens=1_000)
    made = 0
    with pytest.raises(BudgetExceededError):
        for i in range(100):
            ask(client, document=f"{DOCUMENT} Variant {i}.")
            made += 1
    total = session.scalar(select(func.sum(LLMCall.cost_eur)))
    assert made > 1
    assert total is not None and total <= Decimal("0.35")


# ---------------------------------------------------------------- stop reasons


def test_refusal_is_logged_with_cost_and_not_cached(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    api.script(FakeReply(text=None, stop_reason="refusal", refusal_category="bio"))
    with pytest.raises(LLMRefusalError) as caught:
        ask(make_client(sessions, api))
    assert caught.value.category == "bio"
    [row] = calls(session)
    assert row.status == LLMCallStatus.REFUSED.value
    assert row.refusal_category == "bio"
    assert row.cost_eur == EXPECTED_EUR  # refusals are billed
    assert session.scalar(select(func.count()).select_from(LLMCacheEntry)) == 0


def test_max_tokens_is_not_cached_or_retried(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    api.script(FakeReply(text='{"first_sentence": "Synth', stop_reason="max_tokens"))
    client = make_client(sessions, api)
    with pytest.raises(LLMTruncatedError, match="LLM_MAX_TOKENS"):
        ask(client)
    assert len(api.requests) == 1  # no automatic retry
    with pytest.raises(LLMTruncatedError):
        ask(client)  # not cached, so a second attempt goes to the API again
    assert len(api.requests) == 2
    assert {row.status for row in calls(session)} == {LLMCallStatus.TRUNCATED.value}


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ('{"first_sentence": "A."}', "1 validation error"),
        ("not json at all", "validation error"),
        (None, "exactly one text block, got 0"),
    ],
)
def test_end_turn_with_invalid_output(
    sessions: sessionmaker[Session],
    session: Session,
    api: FakeClaudeAPI,
    text: str | None,
    reason: str,
) -> None:
    api.script(FakeReply(text=text))
    with pytest.raises(LLMOutputInvalidError, match=reason):
        ask(make_client(sessions, api))
    [row] = calls(session)
    assert row.status == LLMCallStatus.INVALID_OUTPUT.value
    assert row.cost_eur == EXPECTED_EUR


def test_context_window_exceeded(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    api.script(FakeReply(text=None, stop_reason="model_context_window_exceeded"))
    with pytest.raises(LLMContextTooLongError):
        ask(make_client(sessions, api))
    assert calls(session)[0].status == LLMCallStatus.CONTEXT_EXCEEDED.value


@pytest.mark.parametrize("stop_reason", ["tool_use", "pause_turn", "stop_sequence"])
def test_stop_reasons_this_client_never_asks_for(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI, stop_reason: str
) -> None:
    api.script(FakeReply(text=VALID_JSON, stop_reason=stop_reason))
    with pytest.raises(LLMUnexpectedStopError, match=stop_reason):
        ask(make_client(sessions, api))
    assert calls(session)[0].status == LLMCallStatus.UNEXPECTED_STOP.value


# ---------------------------------------------------------------- failures around the call


def test_api_error_releases_the_reservation(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    api.script(FakeReply(status=400))
    with pytest.raises(LLMServiceError, match="HTTP 400"):
        ask(make_client(sessions, api))
    [row] = calls(session)
    assert row.status == LLMCallStatus.FAILED.value
    assert row.cost_eur == 0  # an error status is not billed
    assert row.api_error_type == "invalid_request_error"
    assert row.api_error_message == "simulated error"


def test_billing_error_is_told_apart_from_a_malformed_request(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    api.script(
        FakeReply(status=400, error_type="billing_error", error_message="credit balance too low")
    )
    with pytest.raises(LLMServiceError, match="billing_error"):
        ask(make_client(sessions, api))
    [row] = calls(session)
    assert row.error_type == "BadRequestError (HTTP 400)"
    assert (row.api_error_type, row.api_error_message) == (
        "billing_error",
        "credit balance too low",
    )
    assert DOCUMENT not in (row.api_error_message or "")


def test_connection_failure_keeps_the_reservation(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    api.script(FakeReply(connection_error=True))
    with pytest.raises(LLMServiceError, match="APIConnectionError"):
        ask(make_client(sessions, api))
    [row] = calls(session)
    assert row.status == LLMCallStatus.FAILED.value
    assert row.cost_eur == row.reserved_eur > 0  # it may have been billed: stay safe


def test_missing_key_is_refused_before_anything_is_booked(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    with pytest.raises(LLMNotConfiguredError, match="ANTHROPIC_API_KEY"):
        ask(make_client(sessions, api, anthropic_api_key=None))
    assert calls(session) == []


def test_unpriced_model_is_refused(sessions: sessionmaker[Session], api: FakeClaudeAPI) -> None:
    with pytest.raises(UnknownModelPriceError):
        ask(make_client(sessions, api), model="claude-imaginary")
    assert api.requests == []


# ---------------------------------------------------------------- privacy


def test_key_and_document_never_reach_logs_or_errors(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)  # as if someone set LOG_LEVEL=DEBUG globally
    api.script(FakeReply(text=VALID_JSON), FakeReply(text=None, stop_reason="refusal"))
    client = make_client(sessions, api)
    ask(client)
    with pytest.raises(LLMRefusalError) as caught:
        ask(client, document=DOCUMENT + " Second.")

    assert caplog.records, "expected the client's own id-and-cost log lines"
    for text in (caplog.text, str(caught.value)):
        assert FAKE_KEY not in text
        assert "leaf chlorophyll" not in text
        assert PROMPT.text.splitlines()[0] not in text
