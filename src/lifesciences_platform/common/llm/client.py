"""LLMClient: the one way this codebase calls Claude (plan section 5.4, ADR 0014).

One public method, `parse`: a versioned prompt plus a document in, a validated Pydantic
object plus provenance out. In order, it:

1. looks the request up in the response cache (a hit costs nothing and is logged);
2. refuses unless the budget is configured and the call's worst-case cost fits under
   the monthly cap, and books that worst case as a reservation;
3. makes one Messages API call with a structured-output schema;
4. replaces the reservation with the real cost and handles every stop_reason
   explicitly. Only a complete, schema-valid answer is returned and cached.

Logs carry ids, statuses and costs only: never the key, the prompt or the document.
"""

import hashlib
import logging
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_UP, Decimal

import httpx2
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session, sessionmaker

from lifesciences_platform.common.config import Settings
from lifesciences_platform.common.llm import store
from lifesciences_platform.common.llm.budget import (
    require_budget_settings,
    usd_to_eur,
    worst_case_cost_usd,
    worst_case_input_tokens,
)
from lifesciences_platform.common.llm.errors import (
    LLMBatchNotFinishedError,
    LLMBatchRequestCanceledError,
    LLMBatchRequestExpiredError,
    LLMBatchSubmitError,
    LLMCallError,
    LLMContextTooLongError,
    LLMNotConfiguredError,
    LLMOutputInvalidError,
    LLMRefusalError,
    LLMServiceError,
    LLMTruncatedError,
    LLMUnexpectedStopError,
)
from lifesciences_platform.common.llm.models import LLMCallStatus
from lifesciences_platform.common.llm.pricing import cost_usd, price_for
from lifesciences_platform.common.llm.prompts import Prompt
from lifesciences_platform.common.llm.transport import (
    AnthropicTransport,
    BatchRequest,
    RawBatchResult,
    RawResponse,
    StructuredRequest,
    TransportFailure,
    canonical_json,
    structured_output_format,
)

logger = logging.getLogger(__name__)

# Bump when the cache key's ingredients change, so old entries can never match.
CACHE_KEY_SCHEME = "llm-cache-v1"


@dataclass(frozen=True)
class LLMResult[OutputT: BaseModel]:
    """A validated answer and where it came from."""

    output: OutputT
    model: str
    prompt_ref: str  # e.g. "smoke_test@v1"
    prompt_sha256: str
    cache_key: str
    cache_hit: bool
    call_id: int  # this request's row in llm_calls
    source_call_id: int  # the row that produced the output (differs on a cache hit)
    request_id: str | None  # Anthropic's request id; None on a cache hit
    cost_eur: Decimal  # what this request cost; 0 on a cache hit


# Message Batch limits (batch-processing docs, read 2026-12-17): 100,000 requests or 256 MB.
MAX_BATCH_REQUESTS = 100_000
MAX_BATCH_BYTES = 256 * 1024 * 1024
_CUSTOM_ID = re.compile(r"call-(\d+)")


_CENT_FRACTION = Decimal("0.000001")  # the cost log keeps 6 decimal places


def _reserved_eur(worst_usd: Decimal, eur_per_usd: Decimal) -> Decimal:
    """A worst case in EUR, rounded UP to what the log stores, so rows and total agree."""
    return usd_to_eur(worst_usd, eur_per_usd).quantize(_CENT_FRACTION, rounding=ROUND_UP)


def custom_id_for(call_id: int) -> str:
    """The id a request carries in its batch: the row in `llm_calls`, so nothing else is stored."""
    return f"call-{call_id}"


@dataclass(frozen=True)
class BatchItem:
    """One document for a batch. `key` is the caller's own label (not sent, not stored)."""

    key: str
    document_text: str


@dataclass(frozen=True)
class BatchEstimate:
    """What a batch would do, worked out without reserving or calling anything."""

    cache_hits: int
    new_requests: int
    worst_case_usd: Decimal  # at batch prices, for the new requests only
    worst_case_eur: Decimal | None  # None while LLM_EUR_PER_USD is unset


@dataclass(frozen=True)
class BatchSubmission[OutputT: BaseModel]:
    batch_id: int | None  # `llm_batches.id`; None when every item was a cache hit
    cache_hits: dict[str, LLMResult[OutputT]]  # item key -> result (logged at cost 0)
    pending: dict[str, int]  # item key -> `llm_calls.id`, to be collected
    reserved_eur: Decimal


@dataclass(frozen=True)
class BatchStatus:
    batch_id: int
    anthropic_batch_id: str
    processing_status: str  # in_progress | canceling | ended
    request_counts: dict[str, int]
    created_at: datetime  # Anthropic's timestamps: ended_at - created_at is the batch time
    ended_at: datetime | None


@dataclass(frozen=True)
class BatchRequestOutcome[OutputT: BaseModel]:
    """One request's end state. Never raised: one failure must not lose the others."""

    call_id: int
    input_sha256: str
    status: str  # an LLMCallStatus value; "reserved" if the API sent no result for it
    stop_reason: str | None
    result: LLMResult[OutputT] | None  # only for a valid answer
    error: str | None  # the reason, when this call settled the request as a failure
    cost_eur: Decimal


@dataclass(frozen=True)
class BatchCollection[OutputT: BaseModel]:
    batch_id: int
    outcomes: list[BatchRequestOutcome[OutputT]]  # in `llm_calls` order, not result order
    unmatched_custom_ids: list[str]  # result lines that match no request (ignored)
    missing_call_ids: list[int]  # requests with no result line (left reserved)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_cache_key(
    *,
    model: str,
    prompt: Prompt,
    output_format: dict[str, object],
    input_sha256: str,
    max_tokens: int,
    effort: str,
) -> str:
    """Same ingredients, same key. Anything that can change the answer is included."""
    ingredients = {
        "scheme": CACHE_KEY_SCHEME,
        "model": model,
        "prompt_name": prompt.name,
        "prompt_version": prompt.version,
        "prompt_sha256": prompt.sha256,
        "schema_sha256": sha256_text(canonical_json(output_format)),
        "input_sha256": input_sha256,
        "max_tokens": max_tokens,
        "effort": effort,
    }
    return sha256_text(canonical_json(ingredients))


def _utc_now() -> datetime:
    return datetime.now(UTC)


class LLMClient:
    def __init__(
        self,
        settings: Settings,
        sessions: sessionmaker[Session],
        *,
        http_client: httpx2.Client | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ):
        """`http_client` and `clock` exist for tests: a mock transport and a fixed time."""
        self._settings = settings
        self._sessions = sessions
        self._http_client = http_client
        self._clock = clock
        self._transport: AnthropicTransport | None = None

    def parse[OutputT: BaseModel](
        self,
        *,
        prompt: Prompt,
        document_text: str,
        output_model: type[OutputT],
        model: str | None = None,
    ) -> LLMResult[OutputT]:
        """Ask `model` (default: LLM_DEFAULT_MODEL) for an `output_model` about the document.

        Raises an LLMError subclass for every outcome other than a valid answer.
        """
        model_id = model or self._settings.llm_default_model
        price_for(model_id)  # an unpriced model is refused before anything else happens
        max_tokens = self._settings.llm_max_tokens
        effort = self._settings.llm_effort
        output_format = structured_output_format(output_model)
        input_sha256 = sha256_text(document_text)
        cache_key = make_cache_key(
            model=model_id,
            prompt=prompt,
            output_format=output_format,
            input_sha256=input_sha256,
            max_tokens=max_tokens,
            effort=effort,
        )
        call = store.CallDescription(
            model=model_id,
            prompt_name=prompt.name,
            prompt_version=prompt.version,
            prompt_sha256=prompt.sha256,
            output_schema_name=output_model.__name__,
            input_sha256=input_sha256,
            cache_key=cache_key,
            max_tokens=max_tokens,
            effort=effort,
        )

        def result(
            output: OutputT, *, call_id: int, source: int, hit: bool, req: str | None, eur: Decimal
        ) -> LLMResult[OutputT]:
            return LLMResult(
                output=output,
                model=model_id,
                prompt_ref=prompt.ref,
                prompt_sha256=prompt.sha256,
                cache_key=cache_key,
                cache_hit=hit,
                call_id=call_id,
                source_call_id=source,
                request_id=req,
                cost_eur=eur,
            )

        # 1. Cache. Needs neither a key nor a budget.
        cached = store.find_cached(self._sessions, cache_key)
        if cached is not None:
            output = output_model.model_validate(cached.output)
            call_id = store.record_cache_hit(self._sessions, call, self._clock())
            logger.info(
                "llm cache hit call_id=%s source_call_id=%s", call_id, cached.source_call_id
            )
            return result(
                output,
                call_id=call_id,
                source=cached.source_call_id,
                hit=True,
                req=None,
                eur=Decimal(0),
            )

        # 2. Budget (fail closed), then the key, then the reservation.
        cap_eur, eur_per_usd = require_budget_settings(
            self._settings.llm_monthly_budget_eur, self._settings.llm_eur_per_usd
        )
        worst_usd = worst_case_cost_usd(
            model_id,
            input_tokens=worst_case_input_tokens(
                prompt.text, document_text, canonical_json(output_format)
            ),
            max_tokens=max_tokens,
        )
        worst_eur = usd_to_eur(worst_usd, eur_per_usd)
        transport = self._get_transport()
        call_id = store.reserve(
            self._sessions,
            call,
            now=self._clock(),
            cap_eur=cap_eur,
            worst_case_eur=worst_eur,
            eur_per_usd=eur_per_usd,
        )
        logger.info(
            "llm call reserved call_id=%s model=%s worst_case_eur=%s", call_id, model_id, worst_eur
        )

        # 3. The call.
        request = StructuredRequest(
            model=model_id,
            max_tokens=max_tokens,
            effort=effort,
            system=prompt.text,
            user_text=document_text,
            output_format=output_format,
        )
        try:
            response = transport.send(request)
        except TransportFailure as failure:
            kept = worst_eur if failure.may_have_been_billed else Decimal(0)
            self._finish(
                call_id,
                store.CallOutcome(
                    status=LLMCallStatus.FAILED,
                    cost_eur=kept,
                    error_type=failure.error_type,
                    api_error_type=failure.api_error_type,
                    api_error_message=failure.api_error_message,
                ),
            )
            # Anthropic's error type goes in the message (billing_error reads differently
            # from invalid_request_error); its message stays in the log row only.
            kind = f", {failure.api_error_type}" if failure.api_error_type else ""
            raise LLMServiceError(
                f"The Claude API call failed: {failure.error_type}{kind}", call_id=call_id
            ) from None

        # 4. Real cost, then the stop_reason decides what happens.
        real_usd = cost_usd(model_id, response.usage)
        real_eur = usd_to_eur(real_usd, eur_per_usd)
        settled = self._settle(
            call_id=call_id,
            response=response,
            output_model=output_model,
            real_usd=real_usd,
            real_eur=real_eur,
            max_tokens=max_tokens,
        )
        if isinstance(settled, LLMCallError):
            raise settled
        return result(
            settled,
            call_id=call_id,
            source=call_id,
            hit=False,
            req=response.request_id,
            eur=real_eur,
        )

    def _settle[OutputT: BaseModel](
        self,
        *,
        call_id: int,
        response: RawResponse,
        output_model: type[OutputT],
        real_usd: Decimal,
        real_eur: Decimal,
        max_tokens: int,
    ) -> OutputT | LLMCallError:
        """Log a response's real cost and handle its stop_reason (one place, sync and batch).

        Returns the validated output (also cached), or the error to raise. Never raises for
        a model outcome, so a batch can settle every request before reporting any failure.
        """

        def outcome(status: LLMCallStatus, error_type: str | None = None) -> store.CallOutcome:
            return store.CallOutcome(
                status=status,
                cost_eur=real_eur,
                cost_usd=real_usd,
                request_id=response.request_id,
                stop_reason=response.stop_reason,
                refusal_category=response.refusal_category,
                error_type=error_type,
                usage=response.usage,
            )

        if response.stop_reason == "end_turn":
            output_or_error = _validate(response, output_model)
            if isinstance(output_or_error, str):
                self._finish(call_id, outcome(LLMCallStatus.INVALID_OUTPUT, output_or_error))
                return LLMOutputInvalidError(
                    f"The model's output did not validate against {output_model.__name__}: "
                    f"{output_or_error}",
                    call_id=call_id,
                    stop_reason="end_turn",
                )
            self._finish(
                call_id,
                outcome(LLMCallStatus.SUCCEEDED),
                cache_output=output_or_error.model_dump(mode="json"),
            )
            return output_or_error

        if response.stop_reason == "refusal":
            self._finish(call_id, outcome(LLMCallStatus.REFUSED))
            return LLMRefusalError(call_id=call_id, category=response.refusal_category)
        if response.stop_reason == "max_tokens":
            self._finish(call_id, outcome(LLMCallStatus.TRUNCATED))
            return LLMTruncatedError(
                f"The output was cut off at max_tokens={max_tokens} (LLM_MAX_TOKENS); "
                "not retried automatically",
                call_id=call_id,
                stop_reason="max_tokens",
            )
        if response.stop_reason == "model_context_window_exceeded":
            self._finish(call_id, outcome(LLMCallStatus.CONTEXT_EXCEEDED))
            return LLMContextTooLongError(
                "The request exceeded the model's context window",
                call_id=call_id,
                stop_reason=response.stop_reason,
            )
        # tool_use, pause_turn, stop_sequence, null, or a value added to the API later:
        # this client sends no tools and no stop sequences, so none of them is expected.
        self._finish(call_id, outcome(LLMCallStatus.UNEXPECTED_STOP))
        return LLMUnexpectedStopError(
            f"Unexpected stop_reason {response.stop_reason!r}",
            call_id=call_id,
            stop_reason=response.stop_reason,
        )

    # ------------------------------------------------------------ Message Batches (ADR 0014)

    def estimate_batch(
        self,
        *,
        prompt: Prompt,
        items: Sequence[BatchItem],
        output_model: type[BaseModel],
        model: str | None = None,
    ) -> BatchEstimate:
        """Cache hits, new requests and the worst-case reservation. No reservation, no call."""
        prepared = self._prepare_batch(prompt, items, output_model, model)
        new = [p for p in prepared if not p.cached]
        worst_usd = sum((p.worst_usd for p in new), Decimal(0))
        rate = self._settings.llm_eur_per_usd
        worst_eur = None
        if rate is not None:
            worst_eur = sum(
                (_reserved_eur(p.worst_usd, Decimal(str(rate))) for p in new), Decimal(0)
            )
        return BatchEstimate(
            cache_hits=len(prepared) - len(new),
            new_requests=len(new),
            worst_case_usd=worst_usd,
            worst_case_eur=worst_eur,
        )

    def submit_batch[OutputT: BaseModel](
        self,
        *,
        prompt: Prompt,
        items: Sequence[BatchItem],
        output_model: type[OutputT],
        model: str | None = None,
    ) -> BatchSubmission[OutputT]:
        """Send the items not already cached as one Message Batch, at batch prices.

        In order: cache hits are answered and logged (cost 0) and left out; the budget is
        checked for the whole batch and every request's worst case is reserved in one step
        (BudgetExceededError books nothing); the batch is created; its id is stored. A
        refusal by the API releases every reservation. A dropped connection keeps them,
        because the batch may exist.
        """
        model_id = model or self._settings.llm_default_model
        prepared = self._prepare_batch(prompt, items, output_model, model)
        hits: dict[str, LLMResult[OutputT]] = {}
        for p in prepared:
            if p.cached is not None:
                call_id = store.record_cache_hit(self._sessions, p.call, self._clock())
                hits[p.key] = LLMResult(
                    output=output_model.model_validate(p.cached.output),
                    model=model_id,
                    prompt_ref=prompt.ref,
                    prompt_sha256=prompt.sha256,
                    cache_key=p.call.cache_key,
                    cache_hit=True,
                    call_id=call_id,
                    source_call_id=p.cached.source_call_id,
                    request_id=None,
                    cost_eur=Decimal(0),
                )
        new = [p for p in prepared if p.cached is None]
        if not new:
            return BatchSubmission(None, hits, {}, Decimal(0))
        if len(new) > MAX_BATCH_REQUESTS:
            raise ValueError(f"a batch holds at most {MAX_BATCH_REQUESTS} requests")
        if sum(p.size_bytes for p in new) > MAX_BATCH_BYTES:
            raise ValueError("a batch is limited to 256 MB; submit fewer documents")

        cap_eur, eur_per_usd = require_budget_settings(
            self._settings.llm_monthly_budget_eur, self._settings.llm_eur_per_usd
        )
        transport = self._get_transport()
        batch_row_id, call_ids = store.reserve_batch(
            self._sessions,
            [(p.call, _reserved_eur(p.worst_usd, eur_per_usd)) for p in new],
            now=self._clock(),
            cap_eur=cap_eur,
            eur_per_usd=eur_per_usd,
        )
        reserved = sum((_reserved_eur(p.worst_usd, eur_per_usd) for p in new), Decimal(0))
        logger.info(
            "llm batch reserved batch_id=%s requests=%s worst_case_eur=%s",
            batch_row_id,
            len(new),
            reserved,
        )
        requests = [
            BatchRequest(custom_id_for(call_id), p.request)
            for call_id, p in zip(call_ids, new, strict=True)
        ]
        try:
            raw = transport.create_batch(requests)
        except TransportFailure as failure:
            kind = f", {failure.api_error_type}" if failure.api_error_type else ""
            if failure.may_have_been_billed:
                logger.error("llm batch create unconfirmed batch_id=%s", batch_row_id)
                raise LLMBatchSubmitError(
                    f"The batch may or may not exist at Anthropic ({failure.error_type}); "
                    "its worst case stays reserved. Check the console before resubmitting",
                    batch_id=batch_row_id,
                ) from None
            store.fail_batch(
                self._sessions,
                batch_row_id,
                error_type=failure.error_type,
                api_error_type=failure.api_error_type,
                api_error_message=failure.api_error_message,
            )
            raise LLMBatchSubmitError(
                f"The batch was not created: {failure.error_type}{kind}", batch_id=batch_row_id
            ) from None
        store.update_batch(self._sessions, batch_row_id, raw)
        logger.info(
            "llm batch created batch_id=%s anthropic_batch_id=%s", batch_row_id, raw.batch_id
        )
        return BatchSubmission(
            batch_row_id, hits, {p.key: cid for cid, p in zip(call_ids, new, strict=True)}, reserved
        )

    def poll_batch(self, batch_id: int) -> BatchStatus:
        """Ask Anthropic where the batch stands, and store it. One request, no waiting."""
        record = store.get_batch_record(self._sessions, batch_id)
        if record.anthropic_batch_id is None:
            raise LLMBatchSubmitError("The batch was never created at Anthropic", batch_id=batch_id)
        try:
            raw = self._get_transport().get_batch(record.anthropic_batch_id)
        except TransportFailure as failure:
            raise LLMBatchSubmitError(
                f"Could not read the batch: {failure.error_type}", batch_id=batch_id
            ) from None
        store.update_batch(self._sessions, batch_id, raw)
        return BatchStatus(
            batch_id=batch_id,
            anthropic_batch_id=raw.batch_id,
            processing_status=raw.processing_status,
            request_counts=raw.request_counts,
            created_at=raw.created_at,
            ended_at=raw.ended_at,
        )

    def wait_batch(
        self,
        batch_id: int,
        *,
        poll_seconds: float = 60.0,
        timeout_seconds: float = 3600.0,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> BatchStatus:
        """Poll until the batch has ended; LLMBatchNotFinishedError after `timeout_seconds`.

        A timeout leaves everything reserved and stored: a later session can collect.
        """
        deadline = monotonic() + timeout_seconds
        while True:
            status = self.poll_batch(batch_id)
            if status.processing_status == "ended":
                return status
            if monotonic() >= deadline:
                raise LLMBatchNotFinishedError(
                    f"Still {status.processing_status} after {timeout_seconds:.0f} s; "
                    "collect it later",
                    batch_id=batch_id,
                )
            sleep(poll_seconds)

    def open_batches(self) -> list[int]:
        """Ids of created batches that have not been fully collected (a session may have ended)."""
        return store.open_batch_ids(self._sessions)

    def collect_batch[OutputT: BaseModel](
        self, batch_id: int, *, output_model: type[OutputT]
    ) -> BatchCollection[OutputT]:
        """Settle every request of an ended batch, matching results by custom_id.

        Results arrive in any order. Each request is settled on its own: a refusal, an
        errored or expired request never stops the others. Billing: a succeeded request is
        priced at batch prices; errored, expired and canceled requests cost 0. Safe to call
        again: requests already settled are read back, not paid for twice.
        """
        record = store.get_batch_record(self._sessions, batch_id)
        status = self.poll_batch(batch_id)
        if status.processing_status != "ended":
            raise LLMBatchNotFinishedError(
                f"The batch is {status.processing_status}, not ended", batch_id=batch_id
            )
        assert record.anthropic_batch_id is not None  # poll_batch refused otherwise
        try:
            raw_results = self._get_transport().batch_results(record.anthropic_batch_id)
        except TransportFailure as failure:
            raise LLMBatchSubmitError(
                f"Could not read the batch results: {failure.error_type}", batch_id=batch_id
            ) from None
        by_id: dict[str, RawBatchResult] = {}
        for raw_result in raw_results:
            by_id.setdefault(raw_result.custom_id, raw_result)  # a repeated id: first wins

        calls = store.batch_calls(self._sessions, batch_id)
        known = {custom_id_for(c.call_id) for c in calls}
        outcomes: list[BatchRequestOutcome[OutputT]] = []
        missing: list[int] = []
        for call in calls:
            if call.status != LLMCallStatus.RESERVED.value:
                outcomes.append(self._read_back(record, call, output_model))
                continue
            result_line = by_id.get(custom_id_for(call.call_id))
            if result_line is None:
                missing.append(call.call_id)
                outcomes.append(
                    BatchRequestOutcome(
                        call.call_id,
                        call.input_sha256,
                        LLMCallStatus.RESERVED.value,
                        None,
                        None,
                        "no result line for this request",
                        call.cost_eur,
                    )
                )
                continue
            outcomes.append(self._settle_batch_result(record, call, result_line, output_model))
        if not missing:
            store.mark_batch_collected(self._sessions, batch_id, self._clock())
        unmatched = sorted(cid for cid in by_id if cid not in known)
        logger.info(
            "llm batch collected batch_id=%s requests=%s missing=%s unmatched=%s",
            batch_id,
            len(calls),
            len(missing),
            len(unmatched),
        )
        return BatchCollection(batch_id, outcomes, unmatched, missing)

    def _prepare_batch(
        self,
        prompt: Prompt,
        items: Sequence[BatchItem],
        output_model: type[BaseModel],
        model: str | None,
    ) -> list["_Prepared"]:
        if not items:
            raise ValueError("a batch needs at least one item")
        if len({i.key for i in items}) != len(items):
            raise ValueError("item keys must be unique")
        model_id = model or self._settings.llm_default_model
        price_for(model_id)
        max_tokens = self._settings.llm_max_tokens
        effort = self._settings.llm_effort
        output_format = structured_output_format(output_model)
        format_text = canonical_json(output_format)
        prepared: list[_Prepared] = []
        seen: set[str] = set()
        for item in items:
            input_sha256 = sha256_text(item.document_text)
            if input_sha256 in seen:
                raise ValueError(f"item {item.key!r} repeats the text of an earlier item")
            seen.add(input_sha256)
            cache_key = make_cache_key(
                model=model_id,
                prompt=prompt,
                output_format=output_format,
                input_sha256=input_sha256,
                max_tokens=max_tokens,
                effort=effort,
            )
            call = store.CallDescription(
                model=model_id,
                prompt_name=prompt.name,
                prompt_version=prompt.version,
                prompt_sha256=prompt.sha256,
                output_schema_name=output_model.__name__,
                input_sha256=input_sha256,
                cache_key=cache_key,
                max_tokens=max_tokens,
                effort=effort,
            )
            worst_usd = worst_case_cost_usd(
                model_id,
                input_tokens=worst_case_input_tokens(prompt.text, item.document_text, format_text),
                max_tokens=max_tokens,
                batch=True,
            )
            prepared.append(
                _Prepared(
                    key=item.key,
                    call=call,
                    cached=store.find_cached(self._sessions, cache_key),
                    worst_usd=worst_usd,
                    size_bytes=len(prompt.text.encode()) + len(item.document_text.encode()),
                    request=StructuredRequest(
                        model=model_id,
                        max_tokens=max_tokens,
                        effort=effort,
                        system=prompt.text,
                        user_text=item.document_text,
                        output_format=output_format,
                    ),
                )
            )
        return prepared

    def _settle_batch_result[OutputT: BaseModel](
        self,
        record: store.BatchRecord,
        call: store.BatchCallRecord,
        raw_result: RawBatchResult,
        output_model: type[OutputT],
    ) -> BatchRequestOutcome[OutputT]:
        """Settle one request from its result line. Never raises for a model outcome."""
        zero = Decimal(0)
        status_: LLMCallStatus
        error: LLMCallError
        if raw_result.kind == "succeeded" and raw_result.response is not None:
            assert call.eur_per_usd is not None  # set when the budget was reserved
            response = raw_result.response
            real_usd = cost_usd(record.model, response.usage, batch=True)
            real_eur = usd_to_eur(real_usd, call.eur_per_usd)
            settled = self._settle(
                call_id=call.call_id,
                response=response,
                output_model=output_model,
                real_usd=real_usd,
                real_eur=real_eur,
                max_tokens=call.max_tokens,
            )
            status = store.get_call_status(self._sessions, call.call_id)
            if isinstance(settled, LLMCallError):
                return BatchRequestOutcome(
                    call.call_id,
                    call.input_sha256,
                    status,
                    response.stop_reason,
                    None,
                    str(settled),
                    real_eur,
                )
            result = LLMResult(
                output=settled,
                model=record.model,
                prompt_ref=f"{record.prompt_name}@{record.prompt_version}",
                prompt_sha256=call.prompt_sha256,
                cache_key=call.cache_key,
                cache_hit=False,
                call_id=call.call_id,
                source_call_id=call.call_id,
                request_id=response.request_id,
                cost_eur=real_eur,
            )
            return BatchRequestOutcome(
                call.call_id, call.input_sha256, status, "end_turn", result, None, real_eur
            )

        # Not run, or run into an error: none of these is billed, so the reservation is
        # replaced by 0 and the reason is kept.
        if raw_result.kind == "expired":
            status_, error = (
                LLMCallStatus.EXPIRED,
                LLMBatchRequestExpiredError(
                    "The batch expired before this request was run", call_id=call.call_id
                ),
            )
        elif raw_result.kind == "canceled":
            status_, error = (
                LLMCallStatus.CANCELED,
                LLMBatchRequestCanceledError(
                    "The batch was canceled before this request was run", call_id=call.call_id
                ),
            )
        else:
            status_, error = (
                LLMCallStatus.FAILED,
                LLMServiceError(
                    "The batch request errored"
                    + (f" ({raw_result.api_error_type})" if raw_result.api_error_type else ""),
                    call_id=call.call_id,
                ),
            )
        self._finish(
            call.call_id,
            store.CallOutcome(
                status=status_,
                cost_eur=zero,
                cost_usd=zero,
                error_type=raw_result.kind,
                api_error_type=raw_result.api_error_type,
                api_error_message=raw_result.api_error_message,
            ),
        )
        return BatchRequestOutcome(
            call.call_id, call.input_sha256, status_.value, None, None, str(error), zero
        )

    def _read_back[OutputT: BaseModel](
        self,
        record: store.BatchRecord,
        call: store.BatchCallRecord,
        output_model: type[OutputT],
    ) -> BatchRequestOutcome[OutputT]:
        """A request settled by an earlier collect: rebuild its outcome from the log."""
        result: LLMResult[OutputT] | None = None
        if call.status == LLMCallStatus.SUCCEEDED.value:
            cached = store.find_cached(self._sessions, call.cache_key)
            if cached is not None:
                result = LLMResult(
                    output=output_model.model_validate(cached.output),
                    model=record.model,
                    prompt_ref=f"{record.prompt_name}@{record.prompt_version}",
                    prompt_sha256=call.prompt_sha256,
                    cache_key=call.cache_key,
                    cache_hit=False,
                    call_id=call.call_id,
                    source_call_id=cached.source_call_id,
                    request_id=None,
                    cost_eur=call.cost_eur,
                )
        return BatchRequestOutcome(
            call.call_id,
            call.input_sha256,
            call.status,
            call.stop_reason,
            result,
            None,
            call.cost_eur,
        )

    def _get_transport(self) -> AnthropicTransport:
        if self._transport is None:
            if self._settings.anthropic_api_key is None:
                raise LLMNotConfiguredError(
                    "ANTHROPIC_API_KEY is not set, so no live call can be made."
                )
            self._transport = AnthropicTransport(
                self._settings.anthropic_api_key, http_client=self._http_client
            )
        return self._transport

    def _finish(
        self,
        call_id: int,
        outcome: store.CallOutcome,
        cache_output: dict[str, object] | None = None,
    ) -> None:
        store.finish(self._sessions, call_id, outcome, cache_output)
        logger.info(
            "llm call finished call_id=%s status=%s stop_reason=%s cost_eur=%s",
            call_id,
            outcome.status.value,
            outcome.stop_reason,
            outcome.cost_eur,
        )


@dataclass(frozen=True)
class _Prepared:
    """One item of a batch, with everything worked out before anything is reserved."""

    key: str
    call: store.CallDescription
    cached: store.CachedOutput | None
    worst_usd: Decimal
    size_bytes: int
    request: StructuredRequest


def _validate[T: BaseModel](response: RawResponse, output_model: type[T]) -> T | str:
    """The validated output, or a short reason it is invalid (never the output text)."""
    if len(response.text_blocks) != 1:
        return f"expected exactly one text block, got {len(response.text_blocks)}"
    try:
        return output_model.model_validate_json(response.text_blocks[0])
    except ValidationError as error:
        return f"{error.error_count()} validation error(s)"
