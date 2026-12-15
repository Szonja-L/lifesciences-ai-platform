"""The LLM arm through the real LLMClient, the fake Claude API and PostgreSQL (ADR 0014, 0024).

No network and no key: the key below is a placeholder the fake never checks. Needs the
database like the other `db` tests, and is skipped without it. Every test runs inside the
rolled-back transaction from tests/conftest.py. The database may already hold real calls
(the recorded live run of task 5.5), so each test looks only at the rows it created.
"""

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import SecretStr
from sqlalchemy import Connection, func, select
from sqlalchemy.orm import Session, sessionmaker

from lifesciences_platform.common.config import Settings
from lifesciences_platform.common.llm import BudgetNotConfiguredError, LLMClient
from lifesciences_platform.common.llm.fake_api import FAKE_REQUEST_ID, FakeClaudeAPI, FakeReply
from lifesciences_platform.common.llm.models import LLMCall, LLMCallStatus
from lifesciences_platform.documents.classification.data import (
    CONDITION_AS_SELECTED,
    LabelledDocument,
)
from lifesciences_platform.documents.classification.llm_arm import (
    PROMPT_NAME,
    CostCeilingReachedError,
    classify_documents,
    load_topic_prompt,
    logged_spend_eur,
)
from lifesciences_platform.documents.classification.predictions import (
    STATUS_ANSWERED,
    STATUS_REFUSED,
)

pytestmark = pytest.mark.db

MODEL = "claude-haiku-5-5"
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
TITLE = "Synthetic title about an imaginary shrub"


def documents() -> list[LabelledDocument]:
    return [
        LabelledDocument("PMC111", TITLE, "photosynthesis"),
        LabelledDocument("PMC222", "Another synthetic title", "plant-genomics"),
    ]


@pytest.fixture
def sessions(db_connection: Connection) -> sessionmaker[Session]:
    return sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )


@pytest.fixture
def api() -> FakeClaudeAPI:
    return FakeClaudeAPI()


def make_client(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, **overrides: object
) -> LLMClient:
    values: dict[str, object] = {
        "anthropic_api_key": SecretStr("sk-ant-test-not-a-real-key"),
        "llm_monthly_budget_eur": 10.0,
        "llm_eur_per_usd": 0.9,
        "llm_max_tokens": 512,
    }
    values.update(overrides)
    settings = Settings(**values)  # type: ignore[arg-type]
    return LLMClient(settings, sessions, http_client=api.http_client(), clock=lambda: NOW)


def answer(label: str, confidence: float) -> FakeReply:
    # Haiku 5.5: (500 x 0.10 + 40 x 0.50) / 1M = 0.00007 USD
    return FakeReply(
        text=json.dumps({"label": label, "confidence": confidence}),
        input_tokens=500,
        output_tokens=40,
    )


def last_logged_id(session: Session) -> int:
    return session.scalar(select(func.coalesce(func.max(LLMCall.id), 0))) or 0


def logged(session: Session, after_id: int) -> list[LLMCall]:
    session.expire_all()
    return list(session.scalars(select(LLMCall).where(LLMCall.id > after_id).order_by(LLMCall.id)))


@pytest.fixture
def session(sessions: sessionmaker[Session]) -> Iterator[Session]:
    with sessions() as db_session:
        yield db_session


def test_answers_are_costed_logged_and_sent_as_the_title_only(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    api.script(answer("photosynthesis", 0.92), answer("plant-genomics", 0.81))
    before = last_logged_id(session)

    predictions = classify_documents(
        make_client(sessions, api),
        documents(),
        CONDITION_AS_SELECTED,
        model=MODEL,
        prompt=load_topic_prompt(),
    )

    assert [(p.status, p.predicted_label) for p in predictions] == [
        (STATUS_ANSWERED, "photosynthesis"),
        (STATUS_ANSWERED, "plant-genomics"),
    ]
    assert predictions[0].request_id == FAKE_REQUEST_ID
    assert predictions[0].cost_eur == Decimal("0.00007") * Decimal("0.9")
    rows = logged(session, before)
    assert [row.status for row in rows] == [LLMCallStatus.SUCCEEDED] * 2
    assert {row.model for row in rows} == {MODEL}
    assert {row.prompt_name for row in rows} == {PROMPT_NAME}
    # What reached the API: the title alone as the user message. No label, no PMC id.
    assert [request["messages"] for request in api.requests] == [
        [{"role": "user", "content": TITLE}],
        [{"role": "user", "content": "Another synthetic title"}],
    ]
    assert "PMC" not in json.dumps(api.requests)


def test_a_second_identical_run_comes_from_the_cache_at_zero_cost(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    api.script(answer("photosynthesis", 0.92), answer("plant-genomics", 0.81))
    before = last_logged_id(session)
    client = make_client(sessions, api)
    for _ in range(2):
        predictions = classify_documents(
            client, documents(), CONDITION_AS_SELECTED, model=MODEL, prompt=load_topic_prompt()
        )

    assert [p.cache_hit for p in predictions] == [True, True]
    assert [p.cost_eur for p in predictions] == [Decimal(0), Decimal(0)]
    assert len(api.requests) == 2  # the second run made no API call
    assert len(logged(session, before)) == 4  # two calls plus two cache-hit rows


def test_a_refusal_is_a_recorded_failure_that_costs_what_it_cost(
    sessions: sessionmaker[Session], session: Session, api: FakeClaudeAPI
) -> None:
    api.script(
        FakeReply(stop_reason="refusal", refusal_category="other", input_tokens=500),
        answer("plant-genomics", 0.8),
    )
    before = last_logged_id(session)

    predictions = classify_documents(
        make_client(sessions, api),
        documents(),
        CONDITION_AS_SELECTED,
        model=MODEL,
        prompt=load_topic_prompt(),
    )

    assert predictions[0].status == STATUS_REFUSED and predictions[0].predicted_label == ""
    assert predictions[1].status == STATUS_ANSWERED
    assert logged(session, before)[0].status == LLMCallStatus.REFUSED


def test_the_logged_spend_stops_the_run_at_the_ceiling(
    sessions: sessionmaker[Session], api: FakeClaudeAPI
) -> None:
    api.script(answer("photosynthesis", 0.92), answer("plant-genomics", 0.81))
    already_spent = logged_spend_eur(sessions)  # the recorded live run, if this database has it

    # One answer costs 0.00007 USD x 0.9 = 0.000063 EUR, so a ceiling 0.00006 EUR above the
    # spend so far is passed after the first call and the second must not start.
    with pytest.raises(CostCeilingReachedError):
        classify_documents(
            make_client(sessions, api),
            documents(),
            CONDITION_AS_SELECTED,
            model=MODEL,
            prompt=load_topic_prompt(),
            spent_eur=lambda: logged_spend_eur(sessions),
            ceiling_eur=already_spent + Decimal("0.00006"),
        )

    assert len(api.requests) == 1
    assert logged_spend_eur(sessions) - already_spent == Decimal("0.000063")


def test_without_a_budget_the_run_stops_and_no_call_is_made(
    sessions: sessionmaker[Session], api: FakeClaudeAPI
) -> None:
    client = make_client(sessions, api, llm_monthly_budget_eur=None)

    with pytest.raises(BudgetNotConfiguredError):
        classify_documents(
            client, documents(), CONDITION_AS_SELECTED, model=MODEL, prompt=load_topic_prompt()
        )

    assert api.requests == []
