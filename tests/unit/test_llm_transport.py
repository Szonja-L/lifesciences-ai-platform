"""The SDK boundary, run against FakeClaudeAPI: real SDK code, no network, no key (ADR 0014)."""

import re
from pathlib import Path

import pytest
from pydantic import BaseModel, SecretStr

from lifesciences_platform.common.llm.fake_api import FAKE_REQUEST_ID, FakeClaudeAPI, FakeReply
from lifesciences_platform.common.llm.transport import (
    API_ERROR_MESSAGE_MAX_CHARS,
    AnthropicTransport,
    StructuredRequest,
    TransportFailure,
    api_error_details,
    structured_output_format,
)

FAKE_KEY = "sk-ant-test-not-a-real-key"
SRC = Path(__file__).resolve().parents[2] / "src"


class Answer(BaseModel):
    first_sentence: str
    sentence_count: int


def make_request() -> StructuredRequest:
    return StructuredRequest(
        model="claude-opus-5-5",
        max_tokens=1_000,
        effort="medium",
        system="system prompt text",
        user_text="Synthetic document. Two sentences.",
        output_format=structured_output_format(Answer),
    )


def send(api: FakeClaudeAPI) -> object:
    transport = AnthropicTransport(SecretStr(FAKE_KEY), http_client=api.http_client())
    return transport.send(make_request())


def test_only_transport_imports_the_sdk() -> None:
    """Plan section 5.4: nothing else in the codebase imports the anthropic SDK."""
    importers = [
        path.relative_to(SRC).as_posix()
        for path in SRC.rglob("*.py")
        if re.search(r"^\s*(import anthropic|from anthropic)\b", path.read_text("utf-8"), re.M)
    ]
    assert importers == ["lifesciences_platform/common/llm/transport.py"]


def test_request_body_has_schema_effort_and_nothing_unrequested() -> None:
    api = FakeClaudeAPI()
    api.script(FakeReply(text='{"first_sentence": "Synthetic document.", "sentence_count": 2}'))
    send(api)

    body = api.requests[0]
    assert body["model"] == "claude-opus-5-5"
    assert body["max_tokens"] == 1_000
    assert body["system"] == "system prompt text"
    assert body["messages"] == [{"role": "user", "content": "Synthetic document. Two sentences."}]
    assert body["output_config"]["effort"] == "medium"
    schema_format = body["output_config"]["format"]
    assert schema_format["type"] == "json_schema"
    assert schema_format["schema"]["additionalProperties"] is False
    assert set(schema_format["schema"]["required"]) == {"first_sentence", "sentence_count"}
    # Deliberately absent: fallbacks (ADR 0014), tools, thinking config, fast mode, US-only geo.
    for absent in ("fallbacks", "tools", "thinking", "speed", "inference_geo", "stop_sequences"):
        assert absent not in body
    # SDK 2.x sends the API key as a bearer token (anthropic/_client.py, _api_key_auth).
    assert api.request_headers[0]["authorization"] == f"Bearer {FAKE_KEY}"


def test_response_maps_text_usage_and_request_id() -> None:
    api = FakeClaudeAPI()
    api.script(
        FakeReply(
            text='{"first_sentence": "A.", "sentence_count": 1}',
            input_tokens=1_234,
            output_tokens=567,
            thinking_tokens=300,
            cache_read_input_tokens=10,
        )
    )
    response = AnthropicTransport(SecretStr(FAKE_KEY), http_client=api.http_client()).send(
        make_request()
    )
    assert response.request_id == FAKE_REQUEST_ID
    assert response.stop_reason == "end_turn"
    assert response.text_blocks == ['{"first_sentence": "A.", "sentence_count": 1}']  # no thinking
    assert response.usage.input_tokens == 1_234
    assert response.usage.output_tokens == 567
    assert response.usage.thinking_tokens == 300
    assert response.usage.cache_read_input_tokens == 10


def test_refusal_category_is_mapped() -> None:
    api = FakeClaudeAPI()
    api.script(FakeReply(text=None, stop_reason="refusal", refusal_category="bio"))
    response = AnthropicTransport(SecretStr(FAKE_KEY), http_client=api.http_client()).send(
        make_request()
    )
    assert response.stop_reason == "refusal"
    assert response.refusal_category == "bio"
    assert response.text_blocks == []


def test_api_error_status_is_not_billed() -> None:
    api = FakeClaudeAPI()
    api.script(FakeReply(status=400))
    with pytest.raises(TransportFailure) as caught:
        send(api)
    assert caught.value.may_have_been_billed is False
    assert "HTTP 400" in caught.value.error_type
    assert FAKE_KEY not in str(caught.value)
    assert len(api.requests) == 1  # a 400 is not retried


def test_api_error_keeps_anthropics_error_type_and_message() -> None:
    api = FakeClaudeAPI()
    api.script(
        FakeReply(
            status=400,
            error_type="billing_error",
            error_message="Your credit balance is too low to access the Anthropic API.",
        )
    )
    with pytest.raises(TransportFailure) as caught:
        send(api)
    assert caught.value.api_error_type == "billing_error"
    assert caught.value.api_error_message == (
        "Your credit balance is too low to access the Anthropic API."
    )


def test_api_error_message_is_cut_to_the_cap() -> None:
    api = FakeClaudeAPI()
    api.script(FakeReply(status=400, error_message="x" * 1_000))
    with pytest.raises(TransportFailure) as caught:
        send(api)
    assert caught.value.api_error_message == "x" * API_ERROR_MESSAGE_MAX_CHARS


@pytest.mark.parametrize(
    "body",
    [None, "text", {"type": "error"}, {"error": "flat"}, {"error": {"type": 3, "message": ""}}],
)
def test_unexpected_error_bodies_give_no_details(body: object) -> None:
    assert api_error_details(body) == (None, None)


def test_connection_failure_has_no_api_error_details() -> None:
    api = FakeClaudeAPI()
    api.script(FakeReply(connection_error=True))
    with pytest.raises(TransportFailure) as caught:
        send(api)
    assert (caught.value.api_error_type, caught.value.api_error_message) == (None, None)


def test_connection_failure_may_have_been_billed() -> None:
    api = FakeClaudeAPI()
    api.script(FakeReply(connection_error=True))
    with pytest.raises(TransportFailure) as caught:
        send(api)  # the SDK retries twice (about 1-2 s of backoff) before giving up
    assert caught.value.may_have_been_billed is True
    assert caught.value.error_type == "APIConnectionError"
    assert len(api.requests) == 3
