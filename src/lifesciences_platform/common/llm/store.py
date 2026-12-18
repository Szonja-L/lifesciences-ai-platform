"""Database operations for the cost log and the response cache (ADR 0014).

Each function opens and commits its own short transaction, because the budget
reservation must be visible to other processes *before* the slow API call starts.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from lifesciences_platform.common.llm.budget import ensure_within_budget, month_start
from lifesciences_platform.common.llm.models import (
    LLMBatch,
    LLMBatchStatus,
    LLMCacheEntry,
    LLMCall,
    LLMCallStatus,
)
from lifesciences_platform.common.llm.pricing import TokenUsage
from lifesciences_platform.common.llm.transport import RawBatch

# Arbitrary fixed id for the Postgres advisory lock that serialises budget checks, so
# two processes cannot both see room for one more call and both make it.
BUDGET_LOCK_ID = 7_201_400_014


@dataclass(frozen=True)
class CallDescription:
    """The provenance fields every log row carries."""

    model: str
    prompt_name: str
    prompt_version: str
    prompt_sha256: str
    output_schema_name: str
    input_sha256: str
    cache_key: str
    max_tokens: int
    effort: str


@dataclass(frozen=True)
class CachedOutput:
    output: dict[str, Any]
    source_call_id: int


def find_cached(sessions: sessionmaker[Session], cache_key: str) -> CachedOutput | None:
    with sessions() as session:
        entry = session.get(LLMCacheEntry, cache_key)
        if entry is None:
            return None
        return CachedOutput(output=entry.output, source_call_id=entry.llm_call_id)


def record_cache_hit(sessions: sessionmaker[Session], call: CallDescription, now: datetime) -> int:
    """Log a cache hit (cost 0), so re-runs are visible in the log."""
    zero = Decimal(0)
    with sessions() as session:
        row = LLMCall(
            **_fields(call),
            created_at=now,
            status=LLMCallStatus.CACHE_HIT.value,
            reserved_eur=zero,
            cost_usd=zero,
            cost_eur=zero,
        )
        session.add(row)
        session.commit()
        return row.id


def committed_spend_eur(session: Session, now: datetime) -> Decimal:
    """This calendar month's (UTC) real costs plus open reservations."""
    total = session.scalar(
        select(func.coalesce(func.sum(LLMCall.cost_eur), 0)).where(
            LLMCall.created_at >= month_start(now)
        )
    )
    return total if total is not None else Decimal(0)  # coalesce makes None impossible


def reserve(
    sessions: sessionmaker[Session],
    call: CallDescription,
    *,
    now: datetime,
    cap_eur: Decimal,
    worst_case_eur: Decimal,
    eur_per_usd: Decimal,
) -> int:
    """Check the budget and book the worst case, atomically. Returns the new row id.

    Raises BudgetExceededError (and books nothing) when the call does not fit.
    """
    with sessions() as session:
        # Held until commit or rollback; a second process waits here.
        session.execute(select(func.pg_advisory_xact_lock(BUDGET_LOCK_ID)))
        ensure_within_budget(
            cap_eur=cap_eur,
            committed_eur=committed_spend_eur(session, now),
            worst_case_eur=worst_case_eur,
        )
        row = LLMCall(
            **_fields(call),
            created_at=now,
            status=LLMCallStatus.RESERVED.value,
            reserved_eur=worst_case_eur,
            eur_per_usd=eur_per_usd,
            cost_eur=worst_case_eur,
        )
        session.add(row)
        session.commit()
        return row.id


@dataclass(frozen=True)
class CallOutcome:
    status: LLMCallStatus
    cost_eur: Decimal  # what stays counted against the budget
    cost_usd: Decimal | None = None
    request_id: str | None = None
    stop_reason: str | None = None
    refusal_category: str | None = None
    error_type: str | None = None
    api_error_type: str | None = None
    api_error_message: str | None = None
    usage: TokenUsage | None = None


def finish(
    sessions: sessionmaker[Session],
    call_id: int,
    outcome: CallOutcome,
    cache_output: dict[str, Any] | None = None,
) -> None:
    """Replace the reservation with the real outcome; optionally store the cache entry."""
    with sessions() as session:
        row = session.get_one(LLMCall, call_id)
        row.status = outcome.status.value
        row.cost_eur = outcome.cost_eur
        row.cost_usd = outcome.cost_usd
        row.request_id = outcome.request_id
        row.stop_reason = outcome.stop_reason
        row.refusal_category = outcome.refusal_category
        row.error_type = outcome.error_type
        row.api_error_type = outcome.api_error_type
        row.api_error_message = outcome.api_error_message
        if outcome.usage is not None:
            row.input_tokens = outcome.usage.input_tokens
            row.output_tokens = outcome.usage.output_tokens
            row.thinking_tokens = outcome.usage.thinking_tokens
            row.cache_read_input_tokens = outcome.usage.cache_read_input_tokens
            row.cache_write_input_tokens = (
                outcome.usage.cache_write_5m_input_tokens
                + outcome.usage.cache_write_1h_input_tokens
            )
        if cache_output is not None:
            # Two identical calls racing: the first stored answer wins, the second is kept
            # only in the log. Both answered the same request, so either is valid.
            session.execute(
                insert(LLMCacheEntry)
                .values(cache_key=row.cache_key, llm_call_id=call_id, output=cache_output)
                .on_conflict_do_nothing(index_elements=["cache_key"])
            )
        session.commit()


# ---------------------------------------------------------------- Message Batches (0006)


@dataclass(frozen=True)
class BatchRecord:
    id: int
    anthropic_batch_id: str | None
    status: str
    model: str
    prompt_name: str
    prompt_version: str
    request_count: int
    reserved_eur: Decimal
    collected: bool


@dataclass(frozen=True)
class BatchCallRecord:
    """A request of a batch, as logged. Enough to settle it or to rebuild its result."""

    call_id: int
    status: str
    input_sha256: str
    cache_key: str
    prompt_sha256: str
    max_tokens: int
    eur_per_usd: Decimal | None
    stop_reason: str | None
    error_type: str | None
    cost_eur: Decimal


def reserve_batch(
    sessions: sessionmaker[Session],
    calls: Sequence[tuple[CallDescription, Decimal]],
    *,
    now: datetime,
    cap_eur: Decimal,
    eur_per_usd: Decimal,
) -> tuple[int, list[int]]:
    """Check the budget for the WHOLE batch and book every request's worst case, atomically.

    `calls` pairs each request with its own worst-case cost in EUR (at batch prices). Returns
    the `llm_batches` id and the `llm_calls` ids in the same order. Raises BudgetExceededError
    and books nothing when the sum does not fit under the cap.
    """
    if not calls:
        raise ValueError("a batch needs at least one request")
    first = calls[0][0]
    total = sum((worst for _, worst in calls), Decimal(0))
    with sessions() as session:
        session.execute(select(func.pg_advisory_xact_lock(BUDGET_LOCK_ID)))
        ensure_within_budget(
            cap_eur=cap_eur, committed_eur=committed_spend_eur(session, now), worst_case_eur=total
        )
        batch = LLMBatch(
            status=LLMBatchStatus.SUBMITTING.value,
            model=first.model,
            prompt_name=first.prompt_name,
            prompt_version=first.prompt_version,
            request_count=len(calls),
            reserved_eur=total,
        )
        session.add(batch)
        session.flush()
        rows = [
            LLMCall(
                **_fields(call),
                batch_id=batch.id,
                created_at=now,
                status=LLMCallStatus.RESERVED.value,
                reserved_eur=worst,
                eur_per_usd=eur_per_usd,
                cost_eur=worst,
            )
            for call, worst in calls
        ]
        session.add_all(rows)
        session.flush()
        ids = [row.id for row in rows]
        batch_id = batch.id
        session.commit()
        return batch_id, ids


def update_batch(sessions: sessionmaker[Session], batch_row_id: int, raw: RawBatch) -> None:
    """Record Anthropic's id, status, timestamps and tallies for the batch."""
    with sessions() as session:
        batch = session.get_one(LLMBatch, batch_row_id)
        batch.anthropic_batch_id = raw.batch_id
        batch.status = raw.processing_status
        batch.api_created_at = raw.created_at
        batch.api_ended_at = raw.ended_at
        batch.request_counts = raw.request_counts
        session.commit()


def mark_batch_collected(sessions: sessionmaker[Session], batch_row_id: int, now: datetime) -> None:
    with sessions() as session:
        session.get_one(LLMBatch, batch_row_id).collected_at = now
        session.commit()


def fail_batch(
    sessions: sessionmaker[Session],
    batch_row_id: int,
    *,
    error_type: str,
    api_error_type: str | None,
    api_error_message: str | None,
) -> None:
    """The API refused to create the batch: nothing ran, so every reservation is released."""
    with sessions() as session:
        batch = session.get_one(LLMBatch, batch_row_id)
        batch.status = LLMBatchStatus.FAILED.value
        for row in session.scalars(select(LLMCall).where(LLMCall.batch_id == batch_row_id)):
            row.status = LLMCallStatus.FAILED.value
            row.cost_eur = Decimal(0)
            row.error_type = error_type
            row.api_error_type = api_error_type
            row.api_error_message = api_error_message
        session.commit()


def get_batch_record(sessions: sessionmaker[Session], batch_row_id: int) -> BatchRecord:
    with sessions() as session:
        batch = session.get_one(LLMBatch, batch_row_id)
        return BatchRecord(
            id=batch.id,
            anthropic_batch_id=batch.anthropic_batch_id,
            status=batch.status,
            model=batch.model,
            prompt_name=batch.prompt_name,
            prompt_version=batch.prompt_version,
            request_count=batch.request_count,
            reserved_eur=batch.reserved_eur,
            collected=batch.collected_at is not None,
        )


def open_batch_ids(sessions: sessionmaker[Session]) -> list[int]:
    """Batches that were created at Anthropic and not yet fully collected, oldest first."""
    with sessions() as session:
        return list(
            session.scalars(
                select(LLMBatch.id)
                .where(
                    LLMBatch.anthropic_batch_id.is_not(None),
                    LLMBatch.collected_at.is_(None),
                )
                .order_by(LLMBatch.id)
            )
        )


def batch_calls(sessions: sessionmaker[Session], batch_row_id: int) -> list[BatchCallRecord]:
    with sessions() as session:
        rows = session.scalars(
            select(LLMCall).where(LLMCall.batch_id == batch_row_id).order_by(LLMCall.id)
        )
        return [
            BatchCallRecord(
                call_id=row.id,
                status=row.status,
                input_sha256=row.input_sha256,
                cache_key=row.cache_key,
                prompt_sha256=row.prompt_sha256,
                max_tokens=row.max_tokens,
                eur_per_usd=row.eur_per_usd,
                stop_reason=row.stop_reason,
                error_type=row.error_type,
                cost_eur=row.cost_eur,
            )
            for row in rows
        ]


def get_call_status(sessions: sessionmaker[Session], call_id: int) -> str:
    with sessions() as session:
        return session.get_one(LLMCall, call_id).status


def _fields(call: CallDescription) -> dict[str, Any]:
    return {
        "model": call.model,
        "prompt_name": call.prompt_name,
        "prompt_version": call.prompt_version,
        "prompt_sha256": call.prompt_sha256,
        "output_schema_name": call.output_schema_name,
        "input_sha256": call.input_sha256,
        "cache_key": call.cache_key,
        "max_tokens": call.max_tokens,
        "effort": call.effort,
    }
