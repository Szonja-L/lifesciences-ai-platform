# ADR 0014: LLMClient, response cache, cost log and budget cap

- Status: proposed (amendment 1, Message Batches, task 2.6, 2026-12-17: proposed)
- Date: 2026-12-05
- Task: 2.3; amended by 2.4 (error columns) and 2.6 (Message Batches)

## Context

Every Claude API call in this repository goes through one interface with caching, cost logging and a monthly budget cap (CLAUDE.md rule 13, plan section 5.4). Later tasks depend on it: single-paper extraction (2.4), Message Batches (2.6), entity spans (2.8) and grounded Q&A (2.10). The phase must stay under 30 EUR (`prompts/phase-2.md`). Only public CC BY text, synthetic test text and questions Szonja writes may be sent.

Facts about the API and SDK were checked against the sources at the end, on the dates given there. The SDK version is `anthropic` 2.16.0.

## Decision

### Interface

`common/llm/` has one public entry point:

```python
client = LLMClient(settings, sessions)
result = client.parse(prompt=load_prompt("smoke_test", "v1"),
                      document_text=text, output_model=SomePydanticModel)
```

`result` is an `LLMResult` holding:
- the validated Pydantic `output`;
- provenance: `model`, `prompt_ref` (`name@version`), `prompt_sha256` and `cache_key`;
- `cache_hit`, `call_id` and `source_call_id`;
- the API `request_id`;
- `cost_eur`.

Anything else raises a typed error from `common/llm/errors.py`. No error message carries prompt or document text.

| Module | Role |
|---|---|
| `client.py` | Order of checks, stop_reason handling, validation |
| `transport.py` | **The only module that imports `anthropic`** (enforced by a test) |
| `pricing.py` | USD price table, with source URL and check date |
| `budget.py` | Worst-case bound and the cap rule (pure functions) |
| `store.py` | Database side: advisory lock, reservation, finish, cache |
| `prompts.py` + `prompts/<name>/v<N>.md` | Versioned prompt files |
| `fake_api.py` | An HTTP-level fake of the Messages API for tests |

Model ids come from config: `LLM_DEFAULT_MODEL=claude-opus-5-5` and `LLM_COMPARISON_MODEL=claude-haiku-5-5`. The same goes for `LLM_MAX_TOKENS` (16,000) and `LLM_EFFORT` (`medium`).

### `messages.create()` plus the SDK schema transform, not `messages.parse()`

Plan section 5.4 names `messages.parse()`. In SDK 2.16, `parse()` validates the JSON inside the HTTP call. A refusal or a `max_tokens` stop therefore surfaces as a validation exception, and the response's `usage` and `stop_reason` are lost. Both of those calls are billed [A1], so they could not be costed or logged.

The client instead sends `messages.create()` with `output_config.format = {"type": "json_schema", "schema": anthropic.transform_schema(Model.model_json_schema())}`, the same schema `parse()` would send. It validates the text with `Model.model_validate_json` only after it has looked at `stop_reason`.

Structured outputs have limits [A2]: at most 24 optional parameters and 16 union-typed parameters per schema, and enum casing is not guaranteed. Output models are kept within these.

### Cache key

The cache key is the SHA-256 of canonical JSON (sorted keys, compact) built from:
- the scheme `llm-cache-v1`;
- the model id;
- the prompt name, version and **SHA-256 of the prompt file's bytes**;
- the SHA-256 of the output schema;
- the SHA-256 of the input text;
- `max_tokens` and `effort`.

Hashing the prompt bytes means an in-place edit without a version bump still misses the cache. `.gitattributes` keeps prompt files LF, so the hash is the same on every platform.

A cache hit:
- is re-validated against the current output model;
- is logged as its own `llm_calls` row at zero cost, pointing to the call that produced it;
- needs neither a key nor a budget.

Only `end_turn` results that pass validation are cached.

### Cost log (migration 0002)

`llm_calls` has one row per attempt. It holds:
- the status (`reserved`, `succeeded`, `cache_hit`, `refused`, `truncated`, `context_exceeded`, `invalid_output`, `unexpected_stop`, `failed`, and from 0006 `expired` and `canceled`);
- `batch_id` (migration 0006), set when the request was sent in a Message Batch;
- provenance: model, prompt name/version/sha256, schema name, input sha256, cache key, max_tokens, effort;
- `request_id`, `stop_reason`, `refusal_category` and `error_type`;
- `api_error_type` and `api_error_message` (added by migration 0005, task 2.4, ADR 0016): Anthropic's own `error.type` and `error.message` from an error response, the message cut to 300 characters, so a billing refusal is told apart from a malformed request;
- token counts: input, output, thinking, cache read, cache write;
- `reserved_eur`, `cost_usd`, `eur_per_usd` and `cost_eur`.

`llm_cache` holds the validated output as JSONB, with a foreign key to the call that produced it.

The cost is computed from `usage` with the price table in `pricing.py`:
- Thinking tokens are already inside `output_tokens`, so they are not billed twice.
- Cache writes are split into 5-minute and 1-hour writes when `usage.cache_creation` gives the split. Without it they are priced at the 1-hour rate, the higher one.
- Haiku 5.5 changes price tier above 100,000 prompt tokens. Prompt tokens are input + cache read + cache write.

### Budget: fail closed, in EUR, with an explicit rate

The cap is `LLM_MONTHLY_BUDGET_EUR`, per UTC calendar month. Prices are in USD, so the exchange rate is a setting, `LLM_EUR_PER_USD`, chosen by Szonja and stored on every row. The code holds no hidden rate.

- **Unset cap or rate:** every live call is refused (`BudgetNotConfiguredError`). Cache hits still work.
- **Cap of 0:** every live call is refused.
- **Before each live call:**
  1. The client computes a worst-case cost: UTF-8 bytes of the prompt and document plus a 2,000-token allowance as input (a token is never shorter than a byte), and `max_tokens` as output, priced at the tier that bound falls in.
  2. Under a Postgres advisory transaction lock, it checks `committed this month + worst case <= cap`. Committed means real costs plus open reservations.
  3. It writes a `reserved` row costing the worst case, and commits.
  4. After the call, the row gets the real cost.
- **Call fails with an HTTP error status:** the API did not process it, so the reservation is released (cost 0).
- **Connection fails:** the request may have reached the API, so the worst case is kept.

The bound is loose, about 3-4 times a real call, so the cap is reached early rather than late. That is the intended direction.

### stop_reason handling

| stop_reason | Status | Raised | Cached |
|---|---|---|---|
| `end_turn`, valid JSON | `succeeded` | none | yes |
| `end_turn`, invalid or not exactly one text block | `invalid_output` | `LLMOutputInvalidError` | no |
| `refusal` | `refused`, with `stop_details.category` | `LLMRefusalError` | no |
| `max_tokens` | `truncated` | `LLMTruncatedError` | no |
| `model_context_window_exceeded` | `context_exceeded` | `LLMContextTooLongError` | no |
| anything else (`tool_use`, `pause_turn`, `stop_sequence`, new values) | `unexpected_stop` | `LLMUnexpectedStopError` | no |

Every row keeps its tokens and cost. Nothing is retried automatically, except that the SDK retries connection errors twice. A caller who wants a retry makes a new, separately budgeted call.

### No server-side refusal fallback

The API can be asked to fall back to another model on a refusal. This is off: the request sends no `fallbacks`, and a test checks that. With a fallback, the answer could come from a model the cache key, the cost log and the evaluation did not choose. Opus vs Haiku comparisons (2.7) would then be mixed silently. A refusal is a result to record, not to hide. Tools, thinking configuration, fast mode, `inference_geo` and stop sequences are also not sent.

### Logging and privacy

- **Logs:** carry ids, statuses, token counts and costs only.
- **SDK logger:** the SDK logs full request options at DEBUG, so `transport.py` pins the `anthropic` logger to INFO. A test runs a call with logging at DEBUG and checks that neither the key, the prompt nor the document text appears in logs or errors.
- **API key:** SDK 2.x sends it as an `Authorization: Bearer` header. It is read only from the environment (`ANTHROPIC_API_KEY`, a `SecretStr`).

**What Anthropic keeps** (checked 2026-12-05):
- **Default:** API inputs and outputs are deleted "within 30 days of receipt or generation". Exceptions are services under the customer's control (such as the Files API), separate agreements, Usage Policy enforcement, and legal requirements [R1].
- **Flagged content:** "if a chat or session is flagged, Anthropic may retain inputs and outputs for up to 2 years" [R2].
- **Structured-output schemas:** cached "for up to 24 hours since last use" [R2]. Schemas must therefore never contain document content.
- **Batch jobs:** stored with "29-day retention" [R2]. This matters for 2.6.
- **Training:** the docs say retained data "is never used for model training without your express permission" [R2].

[R1] and [R2] word the default differently: [R2] says content "is not retained by default", except for Covered Models. This ADR relies on [R1], the more conservative statement. Only public and synthetic text is sent, so neither reading changes what may be sent.

### Amendment 1: Message Batches (task 2.6, migration 0006)

Facts below were read from the SDK (`anthropic` 2.22.0, installed in the 2.6 worktree; the rest of this ADR was checked against 2.16.0) and from the batch-processing and pricing pages on 2026-12-17 [A3].

**What the API does.**
- `client.messages.batches.create(requests=[{custom_id, params}])` takes the same parameters as one Messages request, `output_config` included. `retrieve` gives `processing_status` (`in_progress`, `canceling`, `ended`), `request_counts`, `created_at`, `ended_at` and `results_url`. `results` streams JSONL, one line per request, `{custom_id, result}`, with `result.type` `succeeded`, `errored`, `canceled` or `expired`.
- Results can arrive in any order: they are matched on `custom_id` only.
- Limits: 100,000 requests or 256 MB per batch; a batch that has not finished in 24 hours expires (most finish within an hour); results stay available for 29 days after creation.
- Errored, expired and canceled requests are not billed. Succeeded ones cost 50 % of standard, tier first: Opus 5.5 at 2 / 10 USD per MTok, Haiku 5.5 at 0.05 / 0.25 (0.25 / 1.25 above 100,000 prompt tokens).
- Not allowed in a batch: `stream`, `speed`, `fallbacks` and `max_tokens: 0`. The client sends none of them (a test checks the request).
- **Structured outputs in a batch:** the structured-outputs page lists batch processing as supported. That line reached this ADR through a page-reading helper whose report said part of its answer came from a summary, not from verbatim text, and `effort` in a batch is not mentioned on either page. Both were therefore left to the first live batch rather than assumed. **Confirmed live:** a batch of 45 Haiku 5.5 requests and four batches of 12/12/12/9 Opus 5.5 requests, all carrying `output_config` (JSON schema format plus `effort: medium`), were accepted, and all 90 requests succeeded with `stop_reason` `end_turn` (`docs/evaluation/bulk-extraction.md`).

**Interface.** On `LLMClient`:

| Method | Does |
|---|---|
| `estimate_batch` | Cache hits, new requests and the worst-case reservation. No reservation, no call, no key. |
| `submit_batch` | Cache hits are answered and logged at cost 0, and left out. The budget is checked for the whole batch under the same advisory lock, and every request's worst case is booked in one step. Then the batch is created and its id stored. |
| `poll_batch`, `wait_batch` | One status check, or a loop with an injectable sleep and clock. A timeout leaves everything stored and collectable. |
| `collect_batch` | Settles every request of an ended batch on its own. Returns one outcome per request and never raises for a model outcome, so one refusal, errored or expired request cannot lose the others. |
| `open_batches` | Created batches not yet fully collected. |

**Where the batch id lives (migration 0006).** `llm_batches` holds Anthropic's batch id, the model, prompt, request count, the whole batch's reserved EUR, Anthropic's `created_at` and `ended_at` (the batch's wall time), the tallies and `collected_at`. `llm_calls.batch_id` links each request to it. A request's `custom_id` is `call-<llm_calls.id>`: the row exists before the batch, so nothing else needs storing. A later session finds unfinished work with `open_batches()` and needs only the database and the key. No document text is stored: callers match a collected row back to its document by recomputing the input hash.

**Statuses.** `llm_calls.status` gains `expired` and `canceled`. An `errored` result is `failed`, with Anthropic's `error.type` and `error.message` in the 0005 columns. `llm_batches.status` is `submitting`, `in_progress`, `canceling`, `ended` or `failed`.

**Budget.**
- The worst case of a request is the same bound as before, halved because batch prices are half.
- Each request's worst case is rounded **up** to the 6 decimals the log keeps, so the batch total equals the sum of its rows.
- All of it is checked against the cap and booked before the batch is sent; a refusal books nothing and sends nothing.
- When the batch ends, each reservation is replaced by the real cost, and an errored, expired or canceled request by 0.
- If the API refuses to create the batch (an HTTP error status), every reservation is released. If the connection drops during creation, the batch may exist, so the worst cases stay reserved and the error says to check the console.
- A request with no result line stays reserved and is reported as missing; a result line that matches no request is ignored and reported.

**Why one batch can be too big for the cap.** The bound is loose by design (one token per byte of input, `max_tokens` of output). Over the 45 corpus papers it is 14.46 USD for Opus 5.5 at batch prices, against an expected cost of about 4 USD, and more than a 10 USD console limit allows. The bulk run therefore submits Opus in sequential batches of about 12 papers, each reserved whole and replaced by its real cost before the next is submitted (`documents/extraction/bulk.py`). A caller picks the batch size; the client does not split a batch by itself.

**Why a table, not a column.** One batch has facts of its own (Anthropic's id and timestamps, its tallies, whether it was collected) that would repeat on every row. A batch id column alone could not give the batch time.

**Refactor.** The stop_reason handling is one function used by both `parse()` and `collect_batch()`, so a request is treated the same whichever way it was sent. The existing 2.3 tests ran unchanged.

**Privacy.** The batch is stored by Anthropic for 29 days [A3, and R2 above]. Only public CC BY text is sent. Logs carry ids, statuses and counts (a test checks DEBUG logging).

## Consequences

- Every later API task gets caching, cost and budget enforcement without writing any.
- The tests need no network and no key: `FakeClaudeAPI` answers at the HTTP level, so the real SDK code (request building, retries, response parsing) runs in the tests.
- Price changes require editing `pricing.py`, the test that pins the prices, and the check date. The check date shows when the prices were last checked.
- The advisory lock serialises budget checks across processes on one database. This is fine at this scale, but it would be a bottleneck for many parallel callers.
- The SDK is pinned to `>=2.16,<3`. A new major version needs a deliberate upgrade with the transport tests.

## Alternatives considered

- **`messages.parse()`:** simpler, but it loses usage on refusals and truncation (see above).
- **A cap in USD:** simpler, but the phase budget is in EUR. An explicit stored rate makes every row reproducible.
- **Counting tokens with the token-counting endpoint before each call:** a tighter bound, but an extra request per call. The byte bound is free and safe.
- **A cache keyed only on prompt version:** an unversioned prompt edit would return stale answers.

## Sources

- [A1] Pricing, https://platform.claude.com/docs/en/about-claude/pricing, checked 2026-12-03:
  - Opus 5.5 USD per million tokens: 4 input, 20 output, 0.20 cache read, 5 / 8 for 5-minute / 1-hour cache writes.
  - Haiku 5.5: 0.10 / 0.50 up to 100,000 prompt tokens, 0.50 / 2.50 above.
  - Batch is 50 % off.
  - Refused and truncated responses are billed for the tokens used.
- [A2] Structured outputs, https://platform.claude.com/docs/en/build-with-claude/structured-outputs, checked 2026-12-03 (limits, schema caching).
- [A3] Batch processing, https://platform.claude.com/docs/en/build-with-claude/batch-processing, and the Batch section of the pricing page, read 2026-12-17 (limits, 24-hour expiry, 29-day results, billing by result type, 50 % prices); SDK `anthropic` 2.22.0 `resources/messages/batches.py` and `types/messages/`, read the same day.
- [R1] "How long do you store my organization's data?", https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data, dated 2026-07-01, checked 2026-12-05.
- [R2] API and data retention, https://platform.claude.com/docs/en/manage-claude/api-and-data-retention, checked 2026-12-05.
- SDK: `anthropic` 2.16.0, `anthropic/_client.py` (bearer authentication) and `lib/_parse` behaviour, read in the installed package on 2026-12-03 and 2026-12-05.
