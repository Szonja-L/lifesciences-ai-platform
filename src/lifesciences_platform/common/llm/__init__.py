"""LLM access for the whole codebase (plan section 5.4, ADR 0014).

Use `LLMClient` with a prompt from `load_prompt`. Nothing outside this package imports
the anthropic SDK.
"""

from lifesciences_platform.common.llm.client import (
    BatchCollection,
    BatchEstimate,
    BatchItem,
    BatchRequestOutcome,
    BatchStatus,
    BatchSubmission,
    LLMClient,
    LLMResult,
)
from lifesciences_platform.common.llm.errors import (
    BudgetExceededError,
    BudgetNotConfiguredError,
    LLMBatchError,
    LLMBatchNotFinishedError,
    LLMBatchRequestCanceledError,
    LLMBatchRequestExpiredError,
    LLMBatchSubmitError,
    LLMCallError,
    LLMContextTooLongError,
    LLMError,
    LLMNotConfiguredError,
    LLMOutputInvalidError,
    LLMRefusalError,
    LLMServiceError,
    LLMTruncatedError,
    LLMUnexpectedStopError,
    PromptNotFoundError,
    UnknownModelPriceError,
)
from lifesciences_platform.common.llm.prompts import Prompt, load_prompt

__all__ = [
    "BatchCollection",
    "BatchEstimate",
    "BatchItem",
    "BatchRequestOutcome",
    "BatchStatus",
    "BatchSubmission",
    "BudgetExceededError",
    "BudgetNotConfiguredError",
    "LLMBatchError",
    "LLMBatchNotFinishedError",
    "LLMBatchRequestCanceledError",
    "LLMBatchRequestExpiredError",
    "LLMBatchSubmitError",
    "LLMCallError",
    "LLMClient",
    "LLMContextTooLongError",
    "LLMError",
    "LLMNotConfiguredError",
    "LLMOutputInvalidError",
    "LLMRefusalError",
    "LLMResult",
    "LLMServiceError",
    "LLMTruncatedError",
    "LLMUnexpectedStopError",
    "Prompt",
    "PromptNotFoundError",
    "UnknownModelPriceError",
    "load_prompt",
]
