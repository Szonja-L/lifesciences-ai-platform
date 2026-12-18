"""LLMClient Message Batches end to end: real SDK code, FakeClaudeAPI batch endpoints, PostgreSQL.

No network and no API key. Every test runs inside the rolled-back transaction from
tests/conftest.py. Prices checked here are batch prices (50 % of standard, ADR 0014).
"""

import json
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
    BatchItem,
    BudgetExceededError,
    LLMBatchNotFinishedError,
    LLMBatchSubmitError,
    LLMClient,
    load_prompt,
)
from lifesciences_platform.common.llm.fake_api import (
    FAKE_BATCH_CREATED_AT,
    FakeBatch,
    FakeBatchOutcome,
    FakeClaudeAPI,
    FakeReply,
)
from lifesciences_platform.common.llm.models import LLMBatch, LLMCall, LLMCallStatus

pytestmark = pytest.mark.db

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
PROMPT = load_prompt("smoke_test", "v1")
# 1,000 input and 500 output tokens on Opus 5.5 at BATCH prices (2 / 10 USD per MTok)
# = (1,000 x 2 + 500 x 10) / 1M = 0.007 USD; at 0.9 EUR/USD = 0.0063 EUR.
BATCH_USD = Decimal("0.007")
BATCH_EUR = Decimal("0.0063")


class Answer(BaseModel):
    first_sentence: str
    sentence_count: int


def document(i: int) -> str:
    return f"Synthetic document number {i} about leaf chlorophyll."


def reply(i: int, **overrides: object) -> FakeReply:
    text = json.dumps({"first_sentence": f"doc {i}", "sentence_count": i})
    return FakeReply(text=text, **overrides)  # type: ignore[arg-type]


def items(count: int) -> list[BatchItem]:
    return [BatchItem(key=f"k{i}", document_text=document(i)) for i in range(count)]


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "anthropic_api_key": SecretStr("sk-ant-test-not-a-real-key"),
        "llm_monthly_budget_eur": 10.0,
        "llm_eur_per_usd": 0.9,
        "llm_default_model": "claude-opus-5-5",
        "llm_max_tokens": 16_000,
        "llm_effort": "medium",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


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


def make_client(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, **overrides: object
) -> LLMClient:
    return LLMClient(
        make_settings(**overrides), sessions, http_client=api.http_client(), clock=lambda: NOW
    )


def rows(session: Session) -> dict[int, LLMCall]:
    session.expire_all()
    return {row.id: row for row in session.scalars(select(LLMCall))}


def submit_and_end(client: LLMClient, api: FakeClaudeAPI, batch: FakeBatch, count: int = 3):  # type: ignore[no-untyped-def]
    api.script_batch(batch)
    submission = client.submit_batch(prompt=PROMPT, items=items(count), output_model=Answer)
    assert submission.batch_id is not None
    client.poll_batch(submission.batch_id)
    return submission


# ------------------------------------------------------------------ the happy path


def test_results_out_of_order_are_matched_by_custom_id(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, session: Session
) -> None:
    client = make_client(sessions, api)
    batch = FakeBatch(
        outcomes=[FakeBatchOutcome(reply=reply(i)) for i in range(3)],
        result_order=[2, 0, 1],  # the API may return lines in any order
        polls_before_end=0,
    )

    submission = submit_and_end(client, api, batch)
    collection = client.collect_batch(submission.batch_id or 0, output_model=Answer)

    assert [o.status for o in collection.outcomes] == ["succeeded"] * 3
    for i in range(3):
        call_id = submission.pending[f"k{i}"]
        outcome = next(o for o in collection.outcomes if o.call_id == call_id)
        assert outcome.result is not None
        assert outcome.result.output.sentence_count == i  # not the neighbour's answer
        assert outcome.cost_eur == BATCH_EUR
    assert collection.unmatched_custom_ids == []
    assert collection.missing_call_ids == []


def test_batch_rows_carry_batch_price_cost_batch_id_and_wall_time(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, session: Session
) -> None:
    client = make_client(sessions, api)
    batch = FakeBatch(outcomes=[FakeBatchOutcome(reply=reply(i)) for i in range(2)])
    api.script_batch(batch)

    submission = client.submit_batch(prompt=PROMPT, items=items(2), output_model=Answer)
    status = client.wait_batch(submission.batch_id or 0, poll_seconds=0, sleep=lambda _: None)
    client.collect_batch(submission.batch_id or 0, output_model=Answer)

    logged = rows(session)
    assert len(logged) == 2
    for row in logged.values():
        assert row.status == LLMCallStatus.SUCCEEDED.value
        assert row.batch_id == submission.batch_id
        assert row.cost_usd == BATCH_USD
        assert row.cost_eur == BATCH_EUR
        assert row.reserved_eur > BATCH_EUR  # the worst case was booked first
        assert (row.input_tokens, row.output_tokens) == (1_000, 500)
    stored = session.get_one(LLMBatch, submission.batch_id)
    assert stored.status == "ended"
    assert stored.anthropic_batch_id == "msgbatch_fake_0001"
    assert stored.collected_at is not None
    assert stored.api_ended_at is not None and stored.api_created_at is not None
    assert (stored.api_ended_at - stored.api_created_at).total_seconds() == 20 * 60 + 30
    assert status.ended_at is not None
    assert status.created_at.isoformat().startswith(FAKE_BATCH_CREATED_AT[:10])
    assert stored.request_counts is not None and stored.request_counts["succeeded"] == 2


def test_requests_are_plain_structured_messages_without_stream_or_fallbacks(
    sessions: sessionmaker[Session], api: FakeClaudeAPI
) -> None:
    client = make_client(sessions, api)
    api.script_batch(FakeBatch(outcomes=[FakeBatchOutcome(reply=reply(0))]))

    submission = client.submit_batch(prompt=PROMPT, items=items(1), output_model=Answer)

    sent = api.requests[0]["requests"]
    assert len(sent) == 1
    assert sent[0]["custom_id"] == f"call-{submission.pending['k0']}"
    params = sent[0]["params"]
    assert params["model"] == "claude-opus-5-5"
    assert params["output_config"]["format"]["type"] == "json_schema"
    assert params["output_config"]["effort"] == "medium"
    for forbidden in ("stream", "fallbacks", "speed", "tools"):
        assert forbidden not in params
    assert params["max_tokens"] == 16_000


# ------------------------------------------------------------------ one failure loses nothing


def test_partial_failure_settles_every_request_on_its_own(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, session: Session
) -> None:
    client = make_client(sessions, api)
    outcomes = [
        FakeBatchOutcome(reply=reply(0)),
        FakeBatchOutcome("errored", FakeReply(error_type="overloaded_error", error_message="x")),
        FakeBatchOutcome(
            reply=FakeReply(text=None, stop_reason="refusal", refusal_category="cyber")
        ),
        FakeBatchOutcome(reply=FakeReply(text="{", stop_reason="max_tokens", output_tokens=16_000)),
        FakeBatchOutcome(reply=reply(4)),
    ]
    submission = submit_and_end(client, api, FakeBatch(outcomes=outcomes, polls_before_end=0), 5)

    collection = client.collect_batch(submission.batch_id or 0, output_model=Answer)

    by_key = {
        key: next(o for o in collection.outcomes if o.call_id == call_id)
        for key, call_id in submission.pending.items()
    }
    assert by_key["k0"].status == "succeeded" and by_key["k4"].status == "succeeded"
    assert by_key["k1"].status == "failed"
    assert by_key["k1"].cost_eur == 0  # an errored request is not billed
    assert by_key["k2"].status == "refused"
    assert by_key["k3"].status == "truncated"
    assert by_key["k2"].result is None and by_key["k2"].error is not None
    # The survivors are intact and cached; the refusal and the cut-off are billed, not cached.
    logged = rows(session)
    errored = logged[submission.pending["k1"]]
    assert (errored.error_type, errored.api_error_type) == ("errored", "overloaded_error")
    assert logged[submission.pending["k2"]].refusal_category == "cyber"
    assert logged[submission.pending["k2"]].cost_eur > 0
    cached = session.scalar(
        select(func.count()).select_from(LLMCall).where(LLMCall.status == "succeeded")
    )
    assert cached == 2
    assert all(row.cost_eur < row.reserved_eur for row in logged.values())  # reservations settled


def test_an_expired_request_is_logged_unbilled_and_does_not_hide_the_others(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, session: Session
) -> None:
    client = make_client(sessions, api)
    outcomes = [
        FakeBatchOutcome(reply=reply(0)),
        FakeBatchOutcome("expired"),
        FakeBatchOutcome("canceled"),
    ]
    submission = submit_and_end(client, api, FakeBatch(outcomes=outcomes, polls_before_end=0))

    collection = client.collect_batch(submission.batch_id or 0, output_model=Answer)

    statuses = {
        key: next(o for o in collection.outcomes if o.call_id == cid).status
        for key, cid in submission.pending.items()
    }
    assert statuses == {"k0": "succeeded", "k1": "expired", "k2": "canceled"}
    logged = rows(session)
    assert logged[submission.pending["k1"]].cost_eur == 0
    assert logged[submission.pending["k1"]].error_type == "expired"
    assert logged[submission.pending["k2"]].cost_eur == 0
    assert logged[submission.pending["k0"]].cost_eur == BATCH_EUR


def test_a_request_without_a_result_line_stays_reserved_and_unknown_ids_are_ignored(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, session: Session
) -> None:
    client = make_client(sessions, api)
    batch = FakeBatch(
        outcomes=[FakeBatchOutcome(reply=reply(i)) for i in range(3)],
        omit=frozenset({1}),
        extra_custom_ids=("call-999999",),
        polls_before_end=0,
    )
    submission = submit_and_end(client, api, batch)

    collection = client.collect_batch(submission.batch_id or 0, output_model=Answer)

    assert collection.missing_call_ids == [submission.pending["k1"]]
    assert collection.unmatched_custom_ids == ["call-999999"]
    missing = rows(session)[submission.pending["k1"]]
    assert missing.status == "reserved"
    assert missing.cost_eur == missing.reserved_eur  # still counted against the budget
    assert session.get_one(LLMBatch, submission.batch_id).collected_at is None


def test_collecting_twice_does_not_pay_or_log_twice(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, session: Session
) -> None:
    client = make_client(sessions, api)
    batch = FakeBatch(
        outcomes=[FakeBatchOutcome(reply=reply(0)), FakeBatchOutcome("expired")],
        polls_before_end=0,
    )
    submission = submit_and_end(client, api, batch, 2)
    first = client.collect_batch(submission.batch_id or 0, output_model=Answer)
    spend = session.scalar(select(func.sum(LLMCall.cost_eur)))

    second = client.collect_batch(submission.batch_id or 0, output_model=Answer)

    assert session.scalar(select(func.sum(LLMCall.cost_eur))) == spend
    assert session.scalar(select(func.count()).select_from(LLMCall)) == 2
    assert [o.status for o in second.outcomes] == [o.status for o in first.outcomes]
    again = next(o for o in second.outcomes if o.status == "succeeded")
    assert again.result is not None and again.result.output.sentence_count == 0


# ------------------------------------------------------------------ cache, budget, session break


def test_cache_hits_are_skipped_before_submitting(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, session: Session
) -> None:
    client = make_client(sessions, api)
    # Document 0 was answered earlier by an ordinary call, so its cache entry exists.
    api.script(reply(0))
    first = client.parse(prompt=PROMPT, document_text=document(0), output_model=Answer)
    api.script_batch(FakeBatch(outcomes=[FakeBatchOutcome(reply=reply(1))], polls_before_end=0))

    submission = client.submit_batch(prompt=PROMPT, items=items(2), output_model=Answer)

    sent = api.requests[-1]["requests"]
    assert len(sent) == 1  # only document 1 was sent
    hit = submission.cache_hits["k0"]
    assert hit.cache_hit and hit.cost_eur == 0 and hit.source_call_id == first.call_id
    assert hit.output.sentence_count == 0
    assert set(submission.pending) == {"k1"}
    hit_row = rows(session)[hit.call_id]
    assert (hit_row.status, hit_row.batch_id) == ("cache_hit", None)
    assert hit_row.cost_eur == 0


def test_an_all_cached_batch_makes_no_api_call_and_needs_no_key(
    sessions: sessionmaker[Session], api: FakeClaudeAPI
) -> None:
    client = make_client(sessions, api)
    api.script(reply(0))
    client.parse(prompt=PROMPT, document_text=document(0), output_model=Answer)
    calls_before = len(api.requests)
    keyless = make_client(sessions, api, anthropic_api_key=None, llm_monthly_budget_eur=None)

    submission = keyless.submit_batch(prompt=PROMPT, items=items(1), output_model=Answer)

    assert submission.batch_id is None and set(submission.cache_hits) == {"k0"}
    assert len(api.requests) == calls_before


def test_budget_is_checked_for_the_whole_batch_and_refusal_books_nothing(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, session: Session
) -> None:
    probe = make_client(sessions, api)
    one = probe.estimate_batch(prompt=PROMPT, items=items(1), output_model=Answer)
    assert one.worst_case_eur is not None
    # Room for one request's worst case, not for three.
    cap = float(one.worst_case_eur * Decimal("1.5"))
    client = make_client(sessions, api, llm_monthly_budget_eur=cap)

    with pytest.raises(BudgetExceededError) as refused:
        client.submit_batch(prompt=PROMPT, items=items(3), output_model=Answer)

    assert refused.value.worst_case_eur > Decimal(str(cap)) - refused.value.committed_eur
    assert api.requests == []  # nothing was sent
    assert rows(session) == {}  # and nothing was reserved
    assert session.scalar(select(func.count()).select_from(LLMBatch)) == 0


def test_the_reservation_covers_the_whole_batch_before_anything_is_sent(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, session: Session
) -> None:
    client = make_client(sessions, api)
    api.script_batch(FakeBatch(outcomes=[FakeBatchOutcome(reply=reply(i)) for i in range(3)]))

    submission = client.submit_batch(prompt=PROMPT, items=items(3), output_model=Answer)

    stored = session.get_one(LLMBatch, submission.batch_id)
    logged = rows(session)
    assert (
        stored.reserved_eur
        == submission.reserved_eur
        == sum(r.reserved_eur for r in logged.values())
    )
    assert all(r.status == "reserved" and r.cost_eur == r.reserved_eur for r in logged.values())
    # Worst case at batch prices is half the standard-price bound for the same request.
    estimate = client.estimate_batch(prompt=PROMPT, items=items(3), output_model=Answer)
    assert estimate.new_requests == 3
    assert estimate.worst_case_eur == submission.reserved_eur


def test_a_new_session_can_collect_a_batch_submitted_by_an_earlier_one(
    sessions: sessionmaker[Session], api: FakeClaudeAPI
) -> None:
    api.script_batch(
        FakeBatch(outcomes=[FakeBatchOutcome(reply=reply(i)) for i in range(2)], polls_before_end=1)
    )
    earlier = make_client(sessions, api)
    submission = earlier.submit_batch(prompt=PROMPT, items=items(2), output_model=Answer)
    del earlier  # the session that submitted is gone; only the database remains

    later = make_client(sessions, api)
    assert later.open_batches() == [submission.batch_id]
    with pytest.raises(LLMBatchNotFinishedError):
        later.collect_batch(submission.batch_id or 0, output_model=Answer)  # still in progress
    later.poll_batch(submission.batch_id or 0)
    collection = later.collect_batch(submission.batch_id or 0, output_model=Answer)

    assert sorted(o.status for o in collection.outcomes) == ["succeeded", "succeeded"]
    assert later.open_batches() == []


# ------------------------------------------------------------------ create failures


def test_a_refused_create_releases_every_reservation(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, session: Session
) -> None:
    client = make_client(sessions, api)
    api.script_batch(FakeBatch(outcomes=[FakeBatchOutcome()] * 2, create_status=400))

    with pytest.raises(LLMBatchSubmitError, match="not created"):
        client.submit_batch(prompt=PROMPT, items=items(2), output_model=Answer)

    logged = rows(session)
    assert len(logged) == 2
    assert all(r.status == "failed" and r.cost_eur == 0 for r in logged.values())
    assert all(r.api_error_type == "invalid_request_error" for r in logged.values())
    assert session.scalars(select(LLMBatch.status)).all() == ["failed"]
    assert client.open_batches() == []


def test_a_dropped_connection_on_create_keeps_the_worst_case_reserved(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, session: Session
) -> None:
    client = make_client(sessions, api)
    api.script_batch(FakeBatch(outcomes=[FakeBatchOutcome()], create_connection_error=True))

    with pytest.raises(LLMBatchSubmitError, match="may or may not exist"):
        client.submit_batch(prompt=PROMPT, items=items(1), output_model=Answer)

    (row,) = rows(session).values()
    assert row.status == "reserved" and row.cost_eur == row.reserved_eur > 0


# ------------------------------------------------------------------ waiting and guards


def test_wait_polls_until_the_batch_ends(
    sessions: sessionmaker[Session], api: FakeClaudeAPI
) -> None:
    client = make_client(sessions, api)
    api.script_batch(FakeBatch(outcomes=[FakeBatchOutcome(reply=reply(0))], polls_before_end=2))
    submission = client.submit_batch(prompt=PROMPT, items=items(1), output_model=Answer)
    slept: list[float] = []

    status = client.wait_batch(submission.batch_id or 0, poll_seconds=30, sleep=slept.append)

    assert status.processing_status == "ended"
    assert slept == [30, 30]


def test_wait_gives_up_after_the_timeout_and_leaves_the_batch_collectable(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, session: Session
) -> None:
    client = make_client(sessions, api)
    api.script_batch(FakeBatch(outcomes=[FakeBatchOutcome(reply=reply(0))], polls_before_end=99))
    submission = client.submit_batch(prompt=PROMPT, items=items(1), output_model=Answer)
    clock = iter(range(0, 10_000, 100))

    with pytest.raises(LLMBatchNotFinishedError, match="collect it later"):
        client.wait_batch(
            submission.batch_id or 0,
            poll_seconds=0,
            timeout_seconds=250,
            sleep=lambda _: None,
            monotonic=lambda: float(next(clock)),
        )

    assert client.open_batches() == [submission.batch_id]
    assert all(r.status == "reserved" for r in rows(session).values())


def test_duplicate_keys_and_repeated_texts_are_refused_before_anything_happens(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, session: Session
) -> None:
    client = make_client(sessions, api)
    with pytest.raises(ValueError, match="unique"):
        client.submit_batch(
            prompt=PROMPT,
            items=[BatchItem("a", "one"), BatchItem("a", "two")],
            output_model=Answer,
        )
    with pytest.raises(ValueError, match="repeats the text"):
        client.submit_batch(
            prompt=PROMPT,
            items=[BatchItem("a", "same"), BatchItem("b", "same")],
            output_model=Answer,
        )
    with pytest.raises(ValueError, match="at least one"):
        client.submit_batch(prompt=PROMPT, items=[], output_model=Answer)
    assert api.requests == [] and rows(session) == {}


def test_logs_never_carry_document_text_or_the_key(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    client = make_client(sessions, api)
    api.script_batch(FakeBatch(outcomes=[FakeBatchOutcome(reply=reply(0))], polls_before_end=0))

    submission = client.submit_batch(prompt=PROMPT, items=items(1), output_model=Answer)
    client.poll_batch(submission.batch_id or 0)
    client.collect_batch(submission.batch_id or 0, output_model=Answer)

    logged = caplog.text
    assert document(0) not in logged and "sk-ant-test-not-a-real-key" not in logged
    assert PROMPT.text[:40] not in logged


def test_without_a_budget_setting_or_a_key_a_batch_is_refused_before_anything_is_booked(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, session: Session
) -> None:
    from lifesciences_platform.common.llm import BudgetNotConfiguredError, LLMNotConfiguredError

    no_rate = make_client(sessions, api, llm_eur_per_usd=None)
    with pytest.raises(BudgetNotConfiguredError):
        no_rate.submit_batch(prompt=PROMPT, items=items(2), output_model=Answer)
    no_key = make_client(sessions, api, anthropic_api_key=None)
    with pytest.raises(LLMNotConfiguredError):
        no_key.submit_batch(prompt=PROMPT, items=items(2), output_model=Answer)

    assert api.requests == [] and rows(session) == {}
    assert session.scalar(select(func.count()).select_from(LLMBatch)) == 0
