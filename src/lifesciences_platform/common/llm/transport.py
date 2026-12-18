"""The only module that imports the anthropic SDK (plan section 5.4, ADR 0014).

It turns a `StructuredRequest` into one Messages API call and the SDK's response into
a plain `RawResponse`, so the rest of the codebase never touches SDK types.

Why `messages.create()` and not `messages.parse()`: in anthropic 2.16 `parse()` validates
every text block against the schema inside the HTTP call, whatever the stop_reason. A
refusal or a `max_tokens` cut-off then raises a ValidationError and the response is lost,
including its `usage`, so the call could neither be costed nor handled by stop_reason.
We send exactly what `parse()` sends (the SDK's public `transform_schema`, which moves
unsupported constraints into descriptions) and validate with the same Pydantic model
afterwards, once the stop_reason says there is a complete answer to validate.
"""

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

import anthropic
import httpx2
from anthropic.types import Message, MessageParam, OutputConfigParam
from anthropic.types.messages import MessageBatch
from pydantic import BaseModel, SecretStr

from lifesciences_platform.common.config import LLMEffort
from lifesciences_platform.common.llm.pricing import TokenUsage

# At DEBUG the SDK logs every request's options, which include the prompt and the
# document text. Pinned to INFO (retry notices still appear) so that a global DEBUG
# setting, or ANTHROPIC_LOG=debug, can never write document contents to a log.
SDK_LOGGER_NAME = "anthropic"
SDK_LOG_LEVEL = logging.INFO


@dataclass(frozen=True)
class StructuredRequest:
    model: str
    max_tokens: int
    effort: LLMEffort
    system: str
    user_text: str
    output_format: dict[str, Any]  # the `output_config.format` value


@dataclass(frozen=True)
class RawResponse:
    request_id: str | None
    stop_reason: str | None
    refusal_category: str | None
    text_blocks: list[str]  # the text blocks, in order (thinking blocks are left out)
    usage: TokenUsage


@dataclass(frozen=True)
class BatchRequest:
    """One request of a Message Batch. `custom_id` is how its result is matched back."""

    custom_id: str
    request: StructuredRequest


BatchProcessingStatus = Literal["in_progress", "canceling", "ended"]
BatchResultKind = Literal["succeeded", "errored", "canceled", "expired"]


@dataclass(frozen=True)
class RawBatch:
    batch_id: str
    processing_status: BatchProcessingStatus
    created_at: datetime
    ended_at: datetime | None
    request_counts: dict[str, int]  # processing, succeeded, errored, canceled, expired


@dataclass(frozen=True)
class RawBatchResult:
    """One line of a batch's results. `response` is set only when `kind` is succeeded."""

    custom_id: str
    kind: BatchResultKind
    response: RawResponse | None = None
    api_error_type: str | None = None
    api_error_message: str | None = None


# Longest API error message kept in the cost log. Anthropic's messages are short and
# describe the request ("credit balance is too low", "prompt is too long: ..."); the cap
# bounds the row even if one ever is not.
API_ERROR_MESSAGE_MAX_CHARS = 300


class TransportFailure(Exception):
    """The call failed without a usable response. Carries no request or document content.

    `api_error_type` and `api_error_message` are Anthropic's own `error.type` and
    `error.message` from an error response (for example `billing_error`), so a billing
    refusal can be told apart from a malformed request. Both are None when there was no
    error body (a dropped connection, or a body in an unexpected shape).
    """

    def __init__(
        self,
        error_type: str,
        *,
        may_have_been_billed: bool,
        api_error_type: str | None = None,
        api_error_message: str | None = None,
    ):
        self.error_type = error_type
        # A dropped connection or timeout may have happened after the API did the work,
        # so its reservation is kept. An error status from the API is not billed.
        self.may_have_been_billed = may_have_been_billed
        self.api_error_type = api_error_type
        self.api_error_message = api_error_message
        super().__init__(error_type)


def api_error_details(body: object) -> tuple[str | None, str | None]:
    """Anthropic's (error.type, error.message) from an error body, or Nones.

    The body shape is `{"type": "error", "error": {"type": ..., "message": ...}}`. Anything
    else gives (None, None) rather than guessing. The message is cut to
    API_ERROR_MESSAGE_MAX_CHARS.
    """
    if not isinstance(body, dict):
        return None, None
    error = body.get("error")
    if not isinstance(error, dict):
        return None, None
    error_type = error.get("type")
    message = error.get("message")
    return (
        error_type[:64] if isinstance(error_type, str) and error_type else None,
        message[:API_ERROR_MESSAGE_MAX_CHARS] if isinstance(message, str) and message else None,
    )


def structured_output_format(output_model: type[BaseModel]) -> dict[str, Any]:
    """The `output_config.format` that `messages.parse(output_format=...)` would send."""
    schema = anthropic.transform_schema(output_model.model_json_schema())
    return {"type": "json_schema", "schema": schema}


def canonical_json(value: Any) -> str:
    """Stable serialisation, so equal values always hash equally."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class AnthropicTransport:
    """Wraps one SDK client. `http_client` is for tests (a mock transport, no network)."""

    def __init__(self, api_key: SecretStr, *, http_client: httpx2.Client | None = None):
        logging.getLogger(SDK_LOGGER_NAME).setLevel(SDK_LOG_LEVEL)
        # The key is unwrapped only here, at the moment the SDK needs it.
        self._client = anthropic.Anthropic(
            api_key=api_key.get_secret_value(),
            http_client=http_client,
        )

    def send(self, request: StructuredRequest) -> RawResponse:
        output_config, user_message = _request_parts(request)
        try:
            message = self._client.messages.create(
                model=request.model,
                max_tokens=request.max_tokens,
                system=request.system,
                messages=[user_message],
                output_config=output_config,
            )
        except anthropic.APIConnectionError as error:  # includes APITimeoutError
            raise TransportFailure(type(error).__name__, may_have_been_billed=True) from None
        except anthropic.APIStatusError as error:
            api_type, api_message = api_error_details(error.body)
            raise TransportFailure(
                f"{type(error).__name__} (HTTP {error.status_code})",
                may_have_been_billed=False,
                api_error_type=api_type,
                api_error_message=api_message,
            ) from None
        return _to_raw_response(message)

    # ---- Message Batches (ADR 0014, amendment 1) ----

    def create_batch(self, requests: Sequence[BatchRequest]) -> RawBatch:
        """Submit a batch. Every request is a plain Messages request: no stream, no fallbacks."""
        items = []
        for item in requests:
            output_config, user_message = _request_parts(item.request)
            items.append(
                {
                    "custom_id": item.custom_id,
                    "params": {
                        "model": item.request.model,
                        "max_tokens": item.request.max_tokens,
                        "system": item.request.system,
                        "messages": [user_message],
                        "output_config": output_config,
                    },
                }
            )
        try:
            batch = self._client.messages.batches.create(requests=items)  # type: ignore[arg-type]
        except anthropic.APIConnectionError as error:
            # The batch may exist on the server although no id came back.
            raise TransportFailure(type(error).__name__, may_have_been_billed=True) from None
        except anthropic.APIStatusError as error:
            raise _status_failure(error) from None
        return _to_raw_batch(batch)

    def get_batch(self, batch_id: str) -> RawBatch:
        try:
            return _to_raw_batch(self._client.messages.batches.retrieve(batch_id))
        except anthropic.APIConnectionError as error:
            raise TransportFailure(type(error).__name__, may_have_been_billed=False) from None
        except anthropic.APIStatusError as error:
            raise _status_failure(error) from None

    def batch_results(self, batch_id: str) -> list[RawBatchResult]:
        """All result lines of an ended batch, in the order the API sent them (any order)."""
        results: list[RawBatchResult] = []
        try:
            for line in self._client.messages.batches.results(batch_id):
                result = line.result
                if result.type == "succeeded":
                    results.append(
                        RawBatchResult(
                            line.custom_id, "succeeded", _to_raw_response(result.message)
                        )
                    )
                elif result.type == "errored":
                    api_type, api_message = api_error_details(result.error.model_dump())
                    results.append(
                        RawBatchResult(
                            line.custom_id,
                            "errored",
                            api_error_type=api_type,
                            api_error_message=api_message,
                        )
                    )
                else:  # canceled or expired
                    results.append(RawBatchResult(line.custom_id, result.type))
        except anthropic.APIConnectionError as error:
            raise TransportFailure(type(error).__name__, may_have_been_billed=False) from None
        except anthropic.APIStatusError as error:
            raise _status_failure(error) from None
        except anthropic.AnthropicError as error:  # no results_url yet, or a bad line
            raise TransportFailure(type(error).__name__, may_have_been_billed=False) from None
        return results


def _request_parts(request: StructuredRequest) -> tuple[OutputConfigParam, MessageParam]:
    output_config: OutputConfigParam = {
        "effort": request.effort,
        "format": {"type": "json_schema", "schema": request.output_format["schema"]},
    }
    user_message: MessageParam = {"role": "user", "content": request.user_text}
    return output_config, user_message


def _status_failure(error: anthropic.APIStatusError) -> TransportFailure:
    api_type, api_message = api_error_details(error.body)
    return TransportFailure(
        f"{type(error).__name__} (HTTP {error.status_code})",
        may_have_been_billed=False,
        api_error_type=api_type,
        api_error_message=api_message,
    )


def _to_raw_batch(batch: MessageBatch) -> RawBatch:
    return RawBatch(
        batch_id=batch.id,
        processing_status=batch.processing_status,
        created_at=batch.created_at,
        ended_at=batch.ended_at,
        request_counts=batch.request_counts.model_dump(),
    )


def _to_raw_response(message: Message) -> RawResponse:
    category = None
    if message.stop_details is not None:
        category = message.stop_details.category
    return RawResponse(
        # A message inside a batch result line has no HTTP response of its own, so the SDK
        # never sets this private attribute on it: absent means None.
        request_id=getattr(message, "_request_id", None),
        stop_reason=message.stop_reason,
        refusal_category=category,
        text_blocks=[block.text for block in message.content if block.type == "text"],
        usage=_to_token_usage(message),
    )


def _to_token_usage(message: Message) -> TokenUsage:
    usage = message.usage
    write_5m = write_1h = 0
    if usage.cache_creation is not None:
        write_5m = usage.cache_creation.ephemeral_5m_input_tokens
        write_1h = usage.cache_creation.ephemeral_1h_input_tokens
    elif usage.cache_creation_input_tokens:
        # No breakdown given: price every write at the dearer 1-hour rate.
        write_1h = usage.cache_creation_input_tokens
    thinking = 0
    if usage.output_tokens_details is not None:
        thinking = usage.output_tokens_details.thinking_tokens
    return TokenUsage(
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_input_tokens=usage.cache_read_input_tokens or 0,
        cache_write_5m_input_tokens=write_5m,
        cache_write_1h_input_tokens=write_1h,
        thinking_tokens=thinking,
    )
