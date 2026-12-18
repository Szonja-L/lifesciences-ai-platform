"""A scripted stand-in for the Claude Messages API, for tests. No network, no key.

It plugs in below the SDK as an HTTP transport, so the real `anthropic` client code runs:
request building, response parsing into SDK types, and the SDK's error classes and
retries. Script the replies, run the code under test, then inspect `requests`.

The last scripted reply repeats, so a reply the SDK retries (a dropped connection,
for example) needs scripting only once.
"""

import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx2

FAKE_REQUEST_ID = "req_fake_0001"
FAKE_BATCH_CREATED_AT = "2026-12-17T10:00:00Z"
FAKE_BATCH_ENDED_AT = "2026-12-17T10:20:30Z"  # 20 min 30 s after creation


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


@dataclass(frozen=True)
class FakeBatchOutcome:
    """What one request of a scripted batch ends as (matched by its position in the batch)."""

    kind: Literal["succeeded", "errored", "canceled", "expired"] = "succeeded"
    reply: FakeReply = field(default_factory=FakeReply)  # the message, or the error text


@dataclass
class FakeBatch:
    """One scripted Message Batch. Results are served only after `polls_before_end` polls."""

    outcomes: list[FakeBatchOutcome]  # by request position
    polls_before_end: int = 1
    result_order: list[int] | None = None  # positions, in the order the lines are served
    omit: frozenset[int] = frozenset()  # positions with no result line at all
    extra_custom_ids: tuple[str, ...] = ()  # result lines for requests that were never sent
    create_status: int = 200  # a non-200 status refuses the batch with an API error body
    create_connection_error: bool = False
    custom_ids: list[str] = field(default_factory=list)  # filled in when the batch is created
    sent: dict[str, Any] = field(default_factory=dict)  # custom_id -> params, likewise
    polls: int = 0


@dataclass
class FakeClaudeAPI:
    replies: list[FakeReply] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)  # decoded JSON bodies
    request_headers: list[dict[str, str]] = field(default_factory=list)
    batches: list[FakeBatch] = field(default_factory=list)  # scripted, used in order
    created_batches: dict[str, FakeBatch] = field(default_factory=dict)

    def script(self, *replies: FakeReply) -> None:
        self.replies.extend(replies)

    def script_batch(self, batch: FakeBatch) -> None:
        self.batches.append(batch)

    def http_client(self) -> httpx2.Client:
        return httpx2.Client(transport=httpx2.MockTransport(self._handle))

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content) if request.content else {})
        self.request_headers.append({k.lower(): v for k, v in request.headers.items()})
        if "/v1/messages/batches" in request.url.path:
            return self._handle_batch(request)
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

    # ---- Message Batches ----

    def _handle_batch(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if request.method == "POST" and path.endswith("/v1/messages/batches"):
            return self._create_batch(request)
        match = re.fullmatch(r"/v1/messages/batches/([^/]+)(/results)?", path)
        if request.method != "GET" or match is None or match.group(1) not in self.created_batches:
            raise AssertionError(f"FakeClaudeAPI: unexpected batch request {request.method} {path}")
        batch_id = match.group(1)
        batch = self.created_batches[batch_id]
        if match.group(2):
            return self._batch_results(batch)
        batch.polls += 1
        return httpx2.Response(
            200,
            json=_batch_json(batch_id, batch, ended=batch.polls > batch.polls_before_end),
            headers={"request-id": FAKE_REQUEST_ID},
        )

    def _create_batch(self, request: httpx2.Request) -> httpx2.Response:
        if not self.batches:
            raise AssertionError("FakeClaudeAPI received a batch with no scripted FakeBatch")
        batch = self.batches[0] if len(self.batches) == 1 else self.batches.pop(0)
        if batch.create_connection_error:
            raise httpx2.ConnectError("simulated connection failure", request=request)
        if batch.create_status != 200:
            return httpx2.Response(
                batch.create_status,
                json={
                    "type": "error",
                    "error": {"type": "invalid_request_error", "message": "simulated refusal"},
                },
                headers={"request-id": FAKE_REQUEST_ID},
            )
        sent = json.loads(request.content)["requests"]
        batch.custom_ids = [item["custom_id"] for item in sent]
        batch.sent = {item["custom_id"]: item["params"] for item in sent}
        if len(batch.outcomes) != len(sent):
            raise AssertionError(
                f"FakeBatch scripted {len(batch.outcomes)} outcomes for {len(sent)} requests"
            )
        batch_id = f"msgbatch_fake_{len(self.created_batches) + 1:04d}"
        self.created_batches[batch_id] = batch
        return httpx2.Response(
            200,
            json=_batch_json(batch_id, batch, ended=False),
            headers={"request-id": FAKE_REQUEST_ID},
        )

    def _batch_results(self, batch: FakeBatch) -> httpx2.Response:
        order = batch.result_order or list(range(len(batch.outcomes)))
        lines: list[dict[str, Any]] = []
        for position in order:
            if position in batch.omit:
                continue
            outcome = batch.outcomes[position]
            custom_id = batch.custom_ids[position]
            params: dict[str, Any] = batch.sent[custom_id]
            if outcome.kind == "succeeded":
                result: dict[str, Any] = {
                    "type": "succeeded",
                    "message": _message_dict(outcome.reply, params["model"]),
                }
            elif outcome.kind == "errored":
                result = {
                    "type": "errored",
                    "error": {
                        "type": "error",
                        "error": {
                            "type": outcome.reply.error_type,
                            "message": outcome.reply.error_message,
                        },
                    },
                }
            else:
                result = {"type": outcome.kind}
            lines.append({"custom_id": custom_id, "result": result})
        for custom_id in batch.extra_custom_ids:
            lines.append({"custom_id": custom_id, "result": {"type": "expired"}})
        body = "\n".join(json.dumps(line) for line in lines) + "\n"
        return httpx2.Response(200, content=body.encode(), headers={"request-id": FAKE_REQUEST_ID})


def _batch_json(batch_id: str, batch: FakeBatch, *, ended: bool) -> dict[str, Any]:
    counts = {"processing": 0, "succeeded": 0, "errored": 0, "canceled": 0, "expired": 0}
    for position, outcome in enumerate(batch.outcomes):
        if not ended:
            counts["processing"] += 1
        elif position not in batch.omit:
            counts[outcome.kind] += 1
    return {
        "id": batch_id,
        "type": "message_batch",
        "processing_status": "ended" if ended else "in_progress",
        "request_counts": counts,
        "created_at": FAKE_BATCH_CREATED_AT,
        "expires_at": "2026-12-18T10:00:00Z",
        "ended_at": FAKE_BATCH_ENDED_AT if ended else None,
        "archived_at": None,
        "cancel_initiated_at": None,
        "results_url": f"https://api.anthropic.com/v1/messages/batches/{batch_id}/results"
        if ended
        else None,
    }


def _message_json(reply: FakeReply, request: httpx2.Request) -> dict[str, Any]:
    return _message_dict(reply, json.loads(request.content)["model"])


def _message_dict(reply: FakeReply, model: str) -> dict[str, Any]:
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
        "model": model,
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
