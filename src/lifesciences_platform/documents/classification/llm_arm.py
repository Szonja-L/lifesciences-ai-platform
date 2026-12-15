"""The LLM arm: classify a title with Claude through the LLMClient (ADR 0014, ADR 0024).

Every call goes through `LLMClient.parse`, so it is cached, costed and capped by the monthly
budget like every other call; this module never imports the SDK. The model id comes from
settings, never from this file.

What is sent: the paper's public title (CC BY article metadata) and the versioned prompt.
Never the label, the PMC id or anything else about the paper.

The answer is a label and a stated confidence. Claude returns no token probabilities, so
the confidence is the model's own statement, not a probability, and its calibration is
measured like any other number rather than assumed.

Outcomes other than a valid answer are recorded, not hidden: a refusal, a cut-off, an
invalid answer, a context error or a service failure becomes a row with a status and no
label, and counts as an error in the headline score. Problems that make the whole run
meaningless (no budget configured, budget exceeded, no API key, unknown model price)
propagate and stop the run; the answers already received are cached, so a rerun is free.
"""

import logging
from collections.abc import Callable
from decimal import Decimal
from typing import Literal, Protocol

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from lifesciences_platform.common.llm import (
    LLMContextTooLongError,
    LLMError,
    LLMOutputInvalidError,
    LLMRefusalError,
    LLMResult,
    LLMServiceError,
    LLMTruncatedError,
    LLMUnexpectedStopError,
    Prompt,
    load_prompt,
)
from lifesciences_platform.common.llm.models import LLMCall
from lifesciences_platform.documents.classification.data import (
    ClassificationInputError,
    LabelledDocument,
    class_labels,
    text_for,
)
from lifesciences_platform.documents.classification.predictions import (
    STATUS_ANSWERED,
    STATUS_CONTEXT_TOO_LONG,
    STATUS_INVALID_OUTPUT,
    STATUS_NO_TEXT,
    STATUS_REFUSED,
    STATUS_SERVICE_ERROR,
    STATUS_TRUNCATED,
    STATUS_UNCLEAR,
    STATUS_UNEXPECTED_STOP,
    LLMPrediction,
)

logger = logging.getLogger(__name__)

PROMPT_NAME = "doc_topic"
PROMPT_VERSION = "v1"
# The prompt names exactly these topics; documents with other labels cannot use it.
EXPECTED_CLASSES = ["photosynthesis", "plant-genomics"]
UNCLEAR_LABEL = "unclear"

# A synthetic title for the one-call smoke test: not a corpus title, not a real paper.
SMOKE_TITLE = "Seasonal changes in the pigment content of leaves of an imaginary shrub"


class TopicAnswer(BaseModel):
    """What the model must return. The range of `confidence` is checked in code."""

    label: Literal["photosynthesis", "plant-genomics", "unclear"]
    confidence: float = Field(ge=0.0, le=1.0)


class TopicClient(Protocol):
    """The part of LLMClient this module uses (a stub stands in for it in unit tests)."""

    def parse(
        self,
        *,
        prompt: Prompt,
        document_text: str,
        output_model: type[TopicAnswer],
        model: str | None = None,
    ) -> LLMResult[TopicAnswer]: ...


class CostCeilingReachedError(Exception):
    """The task's logged spend reached its ceiling, so no further call was made."""


def logged_spend_eur(sessions: sessionmaker[Session]) -> Decimal:
    """Everything this task's prompt has cost so far, failed and refused calls included.

    Read from the cost log (`llm_calls`), whose rows count what the budget counts: the real
    cost once a call has finished and the worst-case reservation while one is in flight.
    """
    with sessions() as session:
        total = session.scalar(
            select(func.coalesce(func.sum(LLMCall.cost_eur), 0)).where(
                LLMCall.prompt_name == PROMPT_NAME
            )
        )
    return Decimal(total or 0)


def load_topic_prompt() -> Prompt:
    return load_prompt(PROMPT_NAME, PROMPT_VERSION)


def _failure(
    document: LabelledDocument,
    condition: str,
    status: str,
    *,
    model: str,
    prompt: Prompt,
) -> LLMPrediction:
    return LLMPrediction(
        condition=condition,
        pmcid=document.pmcid,
        true_label=document.label,
        status=status,
        predicted_label="",
        confidence=None,
        model=model,
        prompt_ref=prompt.ref,
        prompt_sha256=prompt.sha256,
        cache_hit=False,
        request_id="",
        cost_eur=None,
    )


def classify_documents(
    client: TopicClient,
    documents: list[LabelledDocument],
    condition: str,
    *,
    model: str,
    prompt: Prompt,
    spent_eur: Callable[[], Decimal] | None = None,
    ceiling_eur: Decimal | None = None,
) -> list[LLMPrediction]:
    """One prediction per document, in the documents' order.

    `spent_eur` and `ceiling_eur` together stop the run before a call that would start past
    the ceiling (CostCeilingReachedError). Call it with the task's logged spend, so failed
    calls count too.
    """
    if class_labels(documents) != EXPECTED_CLASSES:
        raise ClassificationInputError(
            f"The prompt {prompt.ref} is written for the topics {EXPECTED_CLASSES}; "
            f"the documents have {class_labels(documents)}."
        )
    predictions: list[LLMPrediction] = []
    for document in documents:
        text = text_for(document, condition)
        if not text:
            predictions.append(
                _failure(document, condition, STATUS_NO_TEXT, model=model, prompt=prompt)
            )
            continue
        if spent_eur is not None and ceiling_eur is not None and spent_eur() >= ceiling_eur:
            raise CostCeilingReachedError(
                f"Logged spend reached the ceiling of {ceiling_eur} EUR after "
                f"{len(predictions)} of {len(documents)} documents; stopped before the next call."
            )
        predictions.append(_classify_one(client, document, text, condition, model, prompt))
    logger.info(
        "classified %d documents, condition=%s, answered=%d",
        len(predictions),
        condition,
        sum(p.status in (STATUS_ANSWERED, STATUS_UNCLEAR) for p in predictions),
    )
    return predictions


_FAILURE_STATUS: tuple[tuple[type[LLMError], str], ...] = (
    (LLMRefusalError, STATUS_REFUSED),
    (LLMTruncatedError, STATUS_TRUNCATED),
    (LLMContextTooLongError, STATUS_CONTEXT_TOO_LONG),
    (LLMOutputInvalidError, STATUS_INVALID_OUTPUT),
    (LLMUnexpectedStopError, STATUS_UNEXPECTED_STOP),
    (LLMServiceError, STATUS_SERVICE_ERROR),
)


def _classify_one(
    client: TopicClient,
    document: LabelledDocument,
    text: str,
    condition: str,
    model: str,
    prompt: Prompt,
) -> LLMPrediction:
    try:
        result = client.parse(
            prompt=prompt, document_text=text, output_model=TopicAnswer, model=model
        )
    except LLMError as error:
        for error_type, status in _FAILURE_STATUS:
            if isinstance(error, error_type):
                return _failure(document, condition, status, model=model, prompt=prompt)
        raise  # budget, configuration, price or prompt problems: the run must stop
    answer = result.output
    return LLMPrediction(
        condition=condition,
        pmcid=document.pmcid,
        true_label=document.label,
        status=STATUS_UNCLEAR if answer.label == UNCLEAR_LABEL else STATUS_ANSWERED,
        predicted_label=answer.label,
        confidence=answer.confidence,
        model=result.model,
        prompt_ref=result.prompt_ref,
        prompt_sha256=result.prompt_sha256,
        cache_hit=result.cache_hit,
        request_id=result.request_id or "",
        cost_eur=result.cost_eur,
    )
