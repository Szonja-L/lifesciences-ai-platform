"""Errors raised by the LLMClient (ADR 0014).

Every failure has its own type, so callers can tell "the budget stopped me" from
"the model refused" from "the service was down". Messages never contain the API key,
the prompt text or the document text.
"""

from decimal import Decimal


class LLMError(Exception):
    """Base class for every LLMClient error."""


# ---------------------------------------------------------------- before any call


class LLMNotConfiguredError(LLMError):
    """A setting the client needs for a live call is missing (for example the API key)."""


class BudgetNotConfiguredError(LLMError):
    """LLM_MONTHLY_BUDGET_EUR or LLM_EUR_PER_USD is unset, so live calls are refused."""


class BudgetExceededError(LLMError):
    """The worst-case cost of this call could take this month's spend past the cap."""

    def __init__(self, *, cap_eur: Decimal, committed_eur: Decimal, worst_case_eur: Decimal):
        self.cap_eur = cap_eur
        self.committed_eur = committed_eur
        self.worst_case_eur = worst_case_eur
        super().__init__(
            f"Refused: this month's committed LLM spend is {committed_eur:.4f} EUR and this "
            f"call could cost up to {worst_case_eur:.4f} EUR, which exceeds the cap of "
            f"{cap_eur:.4f} EUR (LLM_MONTHLY_BUDGET_EUR)."
        )


class UnknownModelPriceError(LLMError):
    """No price is recorded for the model, so its cost cannot be capped."""


class PromptNotFoundError(LLMError):
    """The named prompt version has no file, or the name or version is malformed."""


# ---------------------------------------------------------------- after a call was made


class LLMCallError(LLMError):
    """A call reached the API (or tried to) and did not produce a usable result.

    `call_id` is the row in `llm_calls` that records it, including its cost.
    """

    def __init__(self, message: str, *, call_id: int, stop_reason: str | None = None):
        self.call_id = call_id
        self.stop_reason = stop_reason
        super().__init__(f"{message} (llm_calls.id={call_id})")


class LLMRefusalError(LLMCallError):
    """stop_reason "refusal". The tokens generated are still billed."""

    def __init__(self, *, call_id: int, category: str | None):
        self.category = category
        super().__init__(
            f"The model declined the request (category: {category or 'none given'})",
            call_id=call_id,
            stop_reason="refusal",
        )


class LLMTruncatedError(LLMCallError):
    """stop_reason "max_tokens": the output was cut off. Not retried automatically."""


class LLMContextTooLongError(LLMCallError):
    """stop_reason "model_context_window_exceeded"."""


class LLMOutputInvalidError(LLMCallError):
    """The model finished, but its output does not validate against the schema."""


class LLMUnexpectedStopError(LLMCallError):
    """A stop_reason this client never asks for (tool_use, pause_turn, stop_sequence, ...)."""


class LLMServiceError(LLMCallError):
    """The API could not be reached or returned an error after the SDK's own retries."""


# ---------------------------------------------------------------- Message Batches (task 2.6)


class LLMBatchError(LLMError):
    """A batch-level problem. `batch_id` is the row in `llm_batches`."""

    def __init__(self, message: str, *, batch_id: int):
        self.batch_id = batch_id
        super().__init__(f"{message} (llm_batches.id={batch_id})")


class LLMBatchSubmitError(LLMBatchError):
    """The batch could not be created. Whether it exists at Anthropic is in the message."""


class LLMBatchNotFinishedError(LLMBatchError):
    """The batch has not ended yet (still in progress, or canceling)."""


class LLMBatchRequestExpiredError(LLMCallError):
    """The batch reached its 24-hour limit before this request was run. Not billed."""


class LLMBatchRequestCanceledError(LLMCallError):
    """The batch was canceled before this request was run. Not billed."""
