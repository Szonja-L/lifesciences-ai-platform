"""A scripted stand-in for the Claude Messages API, for tests. No network, no key.

It plugs in below the SDK as an HTTP transport, so the real `anthropic` client code runs:
request building, response parsing into SDK types, and the SDK's error classes and
retries. Script the replies, run the code under test, then inspect `requests`.

The last scripted reply repeats, so a reply the SDK retries (a dropped connection,
for example) needs scripting only once.
"""

import json
from dataclasses import dataclass, field
from typing import Any

import httpx2

FAKE_REQUEST_ID = "req_fake_0001"


@dataclass(frozen=True)
class FakeReply:
    text: str | None = None  # the single text block; None = no text block
    stop_reason: str | None = "end_turn"
    refusal_category: str | None = None
    input_tokens: int = 1_000
    output_tokens: int = 500
    thinking_tokens: int = 0
    cache_read_input_tokens: int = 0
    status: int = 200  # a non-200 status returns an API error body instead
    error_type: str = "invalid_request_error"  # error.type in that body
    error_message: str = "simulated error"  # error.message in that body
    connection_error: bool = False


@dataclass
class FakeClaudeAPI:
    replies: list[FakeReply] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)  # decoded JSON bodies
    request_headers: list[dict[str, str]] = field(default_factory=list)

    def script(self, *replies: FakeReply) -> None:
        self.replies.extend(replies)

    def http_client(self) -> httpx2.Client:
        return httpx2.Client(transport=httpx2.MockTransport(self._handle))

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        self.request_headers.append({k.lower(): v for k, v in request.headers.items()})
        if not self.replies:
            raise AssertionError("FakeClaudeAPI received a request with no scripted reply")
        reply = self.replies[0] if len(self.replies) == 1 else self.replies.pop(0)
        if reply.connection_error:
            raise httpx2.ConnectError("simulated connection failure", request=request)
        if reply.status != 200:
            return httpx2.Response(
                reply.status,
                json={
                    "type": "error",
                    "error": {"type": reply.error_type, "message": reply.error_message},
                },
                headers={"request-id": FAKE_REQUEST_ID},
            )
        return httpx2.Response(
            200, json=_message_json(reply, request), headers={"request-id": FAKE_REQUEST_ID}
        )


def _message_json(reply: FakeReply, request: httpx2.Request) -> dict[str, Any]:
    body = json.loads(request.content)
    # Real responses on models with thinking start with a thinking block (empty text
    # by default); the client must skip it.
    content: list[dict[str, Any]] = [{"type": "thinking", "thinking": "", "signature": "sig"}]
    if reply.text is not None:
        content.append({"type": "text", "text": reply.text})
    stop_details = None
    if reply.stop_reason == "refusal":
        stop_details = {
            "type": "refusal",
            "category": reply.refusal_category,
            "explanation": None,
        }
    return {
        "id": "msg_fake_0001",
        "type": "message",
        "role": "assistant",
        "model": body["model"],
        "content": content,
        "stop_reason": reply.stop_reason,
        "stop_sequence": None,
        "stop_details": stop_details,
        "usage": {
            "input_tokens": reply.input_tokens,
            "output_tokens": reply.output_tokens,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": reply.cache_read_input_tokens,
            "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 0},
            "output_tokens_details": {"thinking_tokens": reply.thinking_tokens},
            "service_tier": "standard",
        },
    }
