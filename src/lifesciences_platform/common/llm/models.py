"""ORM models for the LLM cost log and response cache (migration 0002, ADR 0014).

Neither table ever holds the API key, prompt text or document text: only hashes, token
counts, costs, ids and (in the cache) the validated structured output.

`llm_calls.cost_eur` is the amount counted against the monthly budget: the worst-case
reservation while a call is in flight (status `reserved`), the real cost once known.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import CHAR, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from lifesciences_platform.common.db import Base

# 6 decimal places: a single small call can cost well under a cent.
MONEY = Numeric(14, 6)


class LLMCallStatus(StrEnum):
    RESERVED = "reserved"  # budget reserved, call in flight (or crashed: still counted)
    SUCCEEDED = "succeeded"  # end_turn and the output validated; result cached
    CACHE_HIT = "cache_hit"  # answered from llm_cache; no API call, cost 0
    REFUSED = "refused"  # stop_reason refusal
    TRUNCATED = "truncated"  # stop_reason max_tokens
    CONTEXT_EXCEEDED = "context_exceeded"  # stop_reason model_context_window_exceeded
    INVALID_OUTPUT = "invalid_output"  # end_turn, but the output failed validation
    UNEXPECTED_STOP = "unexpected_stop"  # any stop_reason this client never asks for
    FAILED = "failed"  # the API could not be reached or returned an error
    # Batch-only outcomes (migration 0006): the request was never run, so it is not billed.
    EXPIRED = "expired"  # the batch reached its 24-hour limit before this request was sent
    CANCELED = "canceled"  # the batch was canceled before this request was sent


class LLMBatchStatus(StrEnum):
    SUBMITTING = "submitting"  # budget reserved, batch not yet created at Anthropic
    IN_PROGRESS = "in_progress"  # Anthropic's own processing_status values
    CANCELING = "canceling"
    ENDED = "ended"
    FAILED = "failed"  # the batch could not be created (HTTP error); reservations released


_STATUS_SQL = "status IN ({})".format(", ".join(f"'{s.value}'" for s in LLMCallStatus))


_BATCH_STATUS_SQL = "status IN ({})".format(", ".join(f"'{s.value}'" for s in LLMBatchStatus))


class LLMCall(Base):
    """One attempt to get a structured answer: the cost log row."""

    __tablename__ = "llm_calls"
    __table_args__ = (
        CheckConstraint(_STATUS_SQL, name="status_allowed"),
        CheckConstraint("cost_eur >= 0", name="cost_eur_non_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    # The batch this request was sent in (migration 0006); null for a synchronous call. The
    # request's custom_id is "call-<id>", so it is not stored again.
    batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("llm_batches.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    status: Mapped[str] = mapped_column(String(32))

    # What was asked (provenance). Hashes only, never the text itself.
    model: Mapped[str] = mapped_column(String(64))
    prompt_name: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(16))
    prompt_sha256: Mapped[str] = mapped_column(CHAR(64))
    output_schema_name: Mapped[str] = mapped_column(String(128))
    input_sha256: Mapped[str] = mapped_column(CHAR(64))
    cache_key: Mapped[str] = mapped_column(CHAR(64), index=True)
    max_tokens: Mapped[int] = mapped_column(Integer)
    effort: Mapped[str] = mapped_column(String(16))

    # What came back. Null when there was no response (cache hit, service failure).
    request_id: Mapped[str | None] = mapped_column(String(128))
    stop_reason: Mapped[str | None] = mapped_column(String(64))
    refusal_category: Mapped[str | None] = mapped_column(String(64))
    error_type: Mapped[str | None] = mapped_column(String(64))  # exception class name only
    # Anthropic's error.type and error.message from an error response (migration 0005),
    # for example "billing_error". Text written by the API about the request, never the
    # prompt or document; the message is cut to 300 characters.
    api_error_type: Mapped[str | None] = mapped_column(String(64))
    api_error_message: Mapped[str | None] = mapped_column(String(300))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)  # thinking included
    thinking_tokens: Mapped[int | None] = mapped_column(Integer)
    cache_read_input_tokens: Mapped[int | None] = mapped_column(Integer)
    cache_write_input_tokens: Mapped[int | None] = mapped_column(Integer)

    # Money. USD is what Anthropic bills; EUR is what the budget counts.
    reserved_eur: Mapped[Decimal] = mapped_column(MONEY)  # worst case booked before the call
    cost_usd: Mapped[Decimal | None] = mapped_column(MONEY)  # real cost, once known
    eur_per_usd: Mapped[Decimal | None] = mapped_column(MONEY)  # rate used for this row
    cost_eur: Mapped[Decimal] = mapped_column(MONEY)  # counted against the budget


class LLMBatch(Base):
    """One Message Batch: what a later session needs to collect it (migration 0006, ADR 0014).

    `llm_calls` rows with this `batch_id` are its requests. Holds no prompt or document text.
    """

    __tablename__ = "llm_batches"
    __table_args__ = (
        CheckConstraint(_BATCH_STATUS_SQL, name="status_allowed"),
        CheckConstraint("request_count > 0", name="request_count_positive"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    # Null only while status is `submitting` (or `failed`): Anthropic assigns the id.
    anthropic_batch_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(16))
    model: Mapped[str] = mapped_column(String(64))
    prompt_name: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(16))
    request_count: Mapped[int] = mapped_column(Integer)
    reserved_eur: Mapped[Decimal] = mapped_column(MONEY)  # the whole batch's worst case
    # Anthropic's own timestamps and tallies, for the per-batch wall time.
    api_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    api_ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    request_counts: Mapped[dict[str, int] | None] = mapped_column(JSONB)
    collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LLMCacheEntry(Base):
    """A validated structured output, reusable for identical requests (ADR 0014)."""

    __tablename__ = "llm_cache"

    cache_key: Mapped[str] = mapped_column(CHAR(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # The call that produced it, for provenance (model, prompt version, request id, cost).
    llm_call_id: Mapped[int] = mapped_column(ForeignKey("llm_calls.id", ondelete="RESTRICT"))
    output: Mapped[dict[str, Any]] = mapped_column(JSONB)
