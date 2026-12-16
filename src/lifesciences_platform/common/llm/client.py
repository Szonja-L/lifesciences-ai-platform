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
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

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
                raise LLMOutputInvalidError(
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
            return result(
                output_or_error,
                call_id=call_id,
                source=call_id,
                hit=False,
                req=response.request_id,
                eur=real_eur,
            )

        if response.stop_reason == "refusal":
            self._finish(call_id, outcome(LLMCallStatus.REFUSED))
            raise LLMRefusalError(call_id=call_id, category=response.refusal_category)
        if response.stop_reason == "max_tokens":
            self._finish(call_id, outcome(LLMCallStatus.TRUNCATED))
            raise LLMTruncatedError(
                f"The output was cut off at max_tokens={max_tokens} (LLM_MAX_TOKENS); "
                "not retried automatically",
                call_id=call_id,
                stop_reason="max_tokens",
            )
        if response.stop_reason == "model_context_window_exceeded":
            self._finish(call_id, outcome(LLMCallStatus.CONTEXT_EXCEEDED))
            raise LLMContextTooLongError(
                "The request exceeded the model's context window",
                call_id=call_id,
                stop_reason=response.stop_reason,
            )
        # tool_use, pause_turn, stop_sequence, null, or a value added to the API later:
        # this client sends no tools and no stop sequences, so none of them is expected.
        self._finish(call_id, outcome(LLMCallStatus.UNEXPECTED_STOP))
        raise LLMUnexpectedStopError(
            f"Unexpected stop_reason {response.stop_reason!r}",
            call_id=call_id,
            stop_reason=response.stop_reason,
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


def _validate[T: BaseModel](response: RawResponse, output_model: type[T]) -> T | str:
    """The validated output, or a short reason it is invalid (never the output text)."""
    if len(response.text_blocks) != 1:
        return f"expected exactly one text block, got {len(response.text_blocks)}"
    try:
        return output_model.model_validate_json(response.text_blocks[0])
    except ValidationError as error:
        return f"{error.error_count()} validation error(s)"
