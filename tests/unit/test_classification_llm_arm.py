"""The LLM arm with a stub client: every outcome is mapped, nothing is hidden (ADR 0023).

No network, no key, no database: the stub stands in for LLMClient. The real client is
exercised against the fake Claude API in tests/integration/test_classification_llm.py.
"""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from lifesciences_platform.common.llm import (
    BudgetExceededError,
    BudgetNotConfiguredError,
    LLMContextTooLongError,
    LLMNotConfiguredError,
    LLMOutputInvalidError,
    LLMRefusalError,
    LLMResult,
    LLMServiceError,
    LLMTruncatedError,
    LLMUnexpectedStopError,
    Prompt,
)
from lifesciences_platform.documents.classification.data import (
    CONDITION_AS_SELECTED,
    CONDITION_MASKED,
    ClassificationInputError,
    LabelledDocument,
)
from lifesciences_platform.documents.classification.llm_arm import (
    EXPECTED_CLASSES,
    CostCeilingReachedError,
    TopicAnswer,
    classify_documents,
    load_topic_prompt,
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
)

MODEL = "claude-haiku-5-5"


def documents() -> list[LabelledDocument]:
    return [
        LabelledDocument("PMC111", "Synthetic title one", "photosynthesis"),
        LabelledDocument("PMC222", "Synthetic title two", "plant-genomics"),
    ]


class StubClient:
    """Replies with scripted answers or raises scripted errors, in order."""

    def __init__(self, *replies: TopicAnswer | Exception) -> None:
        self.replies = list(replies)
        self.sent: list[tuple[str, str, str | None]] = []  # (prompt text, document text, model)

    def parse(
        self,
        *,
        prompt: Prompt,
        document_text: str,
        output_model: type[TopicAnswer],
        model: str | None = None,
    ) -> LLMResult[TopicAnswer]:
        self.sent.append((prompt.text, document_text, model))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return LLMResult(
            output=reply,
            model=model or "default-model",
            prompt_ref=prompt.ref,
            prompt_sha256=prompt.sha256,
            cache_key="k" * 64,
            cache_hit=False,
            call_id=7,
            source_call_id=7,
            request_id="req_stub",
            cost_eur=Decimal("0.000123"),
        )


def run(client: StubClient, docs: list[LabelledDocument] | None = None, **kwargs: object):  # type: ignore[no-untyped-def]
    return classify_documents(
        client,
        docs or documents(),
        CONDITION_AS_SELECTED,
        model=MODEL,
        prompt=load_topic_prompt(),
        **kwargs,  # type: ignore[arg-type]
    )


def test_answers_carry_label_confidence_and_provenance() -> None:
    client = StubClient(
        TopicAnswer(label="photosynthesis", confidence=0.9),
        TopicAnswer(label="unclear", confidence=0.4),
    )

    first, second = run(client)

    assert (first.status, first.predicted_label, first.confidence) == (
        STATUS_ANSWERED,
        "photosynthesis",
        0.9,
    )
    assert (second.status, second.predicted_label) == (STATUS_UNCLEAR, "unclear")
    assert first.true_label == "photosynthesis" and first.pmcid == "PMC111"
    assert first.model == MODEL
    assert first.prompt_ref == "doc_topic@v1"
    assert len(first.prompt_sha256) == 64
    assert first.request_id == "req_stub" and first.cost_eur == Decimal("0.000123")


def test_only_the_title_text_goes_to_the_client_not_the_label_or_the_id() -> None:
    client = StubClient(
        TopicAnswer(label="photosynthesis", confidence=0.9),
        TopicAnswer(label="plant-genomics", confidence=0.9),
    )

    run(client)

    for _prompt_text, document_text, model in client.sent:
        assert document_text in {"Synthetic title one", "Synthetic title two"}
        assert model == MODEL
    # the label names appear in the prompt as the allowed answers, never next to a title
    assert all("PMC" not in prompt_text for prompt_text, _, _ in client.sent)


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (LLMRefusalError(call_id=1, category="x"), STATUS_REFUSED),
        (LLMTruncatedError("cut", call_id=1), STATUS_TRUNCATED),
        (LLMContextTooLongError("long", call_id=1), STATUS_CONTEXT_TOO_LONG),
        (LLMOutputInvalidError("bad", call_id=1), STATUS_INVALID_OUTPUT),
        (LLMUnexpectedStopError("stop", call_id=1), STATUS_UNEXPECTED_STOP),
        (LLMServiceError("down", call_id=1), STATUS_SERVICE_ERROR),
    ],
)
def test_a_failed_call_is_recorded_with_its_status_and_no_label(
    error: Exception, status: str
) -> None:
    client = StubClient(error, TopicAnswer(label="plant-genomics", confidence=0.8))

    failed, answered = run(client)

    assert failed.status == status
    assert failed.predicted_label == "" and failed.confidence is None and failed.cost_eur is None
    assert failed.true_label == "photosynthesis"
    assert answered.status == STATUS_ANSWERED  # the run goes on


@pytest.mark.parametrize(
    "error",
    [
        BudgetNotConfiguredError("unset"),
        BudgetExceededError(
            cap_eur=Decimal(1), committed_eur=Decimal(1), worst_case_eur=Decimal("0.1")
        ),
        LLMNotConfiguredError("no key"),
    ],
)
def test_budget_and_configuration_errors_stop_the_run(error: Exception) -> None:
    client = StubClient(error)

    with pytest.raises(type(error)):
        run(client)


def test_a_title_emptied_by_masking_is_not_sent() -> None:
    client = StubClient(TopicAnswer(label="plant-genomics", confidence=0.7))
    docs = [
        LabelledDocument("PMC111", "Rubisco", "photosynthesis"),
        LabelledDocument("PMC222", "Synthetic title two", "plant-genomics"),
    ]

    empty, answered = classify_documents(
        client, docs, CONDITION_MASKED, model=MODEL, prompt=load_topic_prompt()
    )

    assert empty.status == STATUS_NO_TEXT and empty.cost_eur is None
    assert len(client.sent) == 1
    assert answered.status == STATUS_ANSWERED


def test_the_run_stops_before_a_call_that_would_start_past_the_ceiling() -> None:
    client = StubClient(
        TopicAnswer(label="photosynthesis", confidence=0.9),
        TopicAnswer(label="plant-genomics", confidence=0.9),
    )
    spent = iter([Decimal("0.5"), Decimal("1.5")])

    with pytest.raises(CostCeilingReachedError, match="after 1 of 2"):
        run(client, spent_eur=lambda: next(spent), ceiling_eur=Decimal(1))

    assert len(client.sent) == 1


def test_documents_with_other_topics_are_refused() -> None:
    docs = [LabelledDocument("PMC1", "t", "kelp"), LabelledDocument("PMC2", "t", "granite")]

    with pytest.raises(ClassificationInputError, match="written for the topics"):
        run(StubClient(), docs)


def test_the_answer_model_rejects_bad_labels_and_confidences() -> None:
    with pytest.raises(ValidationError):
        TopicAnswer(label="geology", confidence=0.5)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        TopicAnswer(label="photosynthesis", confidence=1.5)
    with pytest.raises(ValidationError):
        TopicAnswer(label="photosynthesis", confidence=-0.1)


def test_the_prompt_names_every_label_and_asks_for_a_confidence() -> None:
    prompt = load_topic_prompt()

    assert prompt.ref == "doc_topic@v1"
    for label in [*EXPECTED_CLASSES, "unclear"]:
        assert label in prompt.text
    assert "confidence" in prompt.text
    assert "PMC" not in prompt.text
