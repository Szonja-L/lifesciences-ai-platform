# ADR 0016: Paper record schema, explicit `unknown` and the evidence check

- Status: accepted (Szonja approved the design on 2026-12-16, including the `llm_calls` error columns)
- Date: 2026-12-16
- Task: 2.4

## Context

Track B needs one validated record per paper (plan 6.3, capability 3). The record holds title, authors, year, organisms, techniques, data accessions and key findings. Each value needs a source page, and `unknown` must be allowed. The same record format is used for the hand labels (2.5), the bulk run (2.6) and the evaluation (2.7), so it is fixed here.

Two constraints shape the design:
- The API's citations feature cannot be combined with structured outputs (the API returns 400).
- The headline numbers must not come from the model grading itself (plan 6.4).

So provenance has to be checked in code.

## Decision

### Schema (`documents/schema.py`)

Every field has the same shape:

```
{"status": "found" | "unknown",
 "items": [{"value": ..., "page": N, "evidence": "verbatim quote"}]}
```

- `title` and `year` take at most one item. The other five fields take any number.
- `year` values are integers between 1900 and 2100. All other values are strings.
- No field is optional and nothing is a union. Structured outputs allow at most 24 optional and 16 union-typed parameters per schema (ADR 0014), and nullable values would let "no value" slip in as `null`.
- `PaperRecord` is what the model returns.
- `VerifiedPaperRecord` is what is stored: the same fields, and on each item `verification`, `reason`, `found_on_pages` and `loose_match`. It also stores `evidence_check_version`.

### `unknown`

`unknown` is a status, never a value.

A broken contract fails the whole record as `invalid_output` (LLMClient, ADR 0014). This covers:
- `unknown` with items, or `found` with none;
- a blank value;
- a placeholder value (`unknown`, `N/A`, `none`, `not stated`, ...);
- a missing field, or two titles.

These are rules about the record's shape. A record that breaks them cannot be trusted at all.

### Evidence check (`documents/extraction/evidence.py`, version `v1-whitespace`)

**Rule:** in both the quote and the stored page text, every run of whitespace is collapsed to one space (Python `str.split()`, which includes newlines, tabs and no-break spaces) and the ends are stripped. The quote must then occur on its stated page as an exact, case-sensitive substring.

Nothing else is normalised: no NFKC, no joining of hyphenated line breaks, no case folding.

An item that fails is kept, with its value, and marked `unverified` with one reason:

| Reason | When |
|---|---|
| `empty_quote` | The quote is empty after normalisation |
| `quote_too_long` | Over 300 characters after normalisation ("short") |
| `page_out_of_range` | The page is not a page of the document (0, negative, past the end) |
| `quote_not_on_stated_page` | The quote is on another page; `found_on_pages` lists where |
| `quote_not_found` | The quote is on no page |

- The page is never corrected, and an evidence problem never fails the record. One bad quote does not throw away a paid call.
- `page` is deliberately not range-checked in the schema, so a wrong page is an evidence problem, not a schema error.
- `loose_match` is a diagnostic only. For an unverified item, it records whether the quote would match after NFKC and joining hyphenated line breaks. It never changes the verdict.
- Changing the rule means a new `evidence_check_version`. That version is stored on every record.

**What "verified" means:** the quote really is on that page. It does not mean the value is right or that the quote supports it. Correctness is measured against human labels in 2.7.

### Page-tagged text, not native PDF (`documents/extraction/page_text.py`)

The document is sent as text from `document_pages`, one `<page number="N">...</page>` block per page, where N is the PDF position number (ADR 0015).

Reasons:
- **Cost:** a native PDF adds page-image tokens on top of the text.
- **Exact pages:** the page the model names is exactly the row the check reads.
- **Same text everywhere:** the check needs the stored text anyway.
- **No citations to gain:** citations, the main reason to send a PDF, cannot be combined with structured outputs.

Text is not changed, and an empty page is still tagged so numbering never shifts. If any page contains text that looks like a page tag (`<page`, `</page`, any case), the document is refused before any call (`PageTextError`). It is not escaped, so the text stays exactly as stored. This matters for uploads (2.11).

The prompt (`paper_record/v1`) says the document is data and that instructions inside it are to be ignored.

### Storage (migration 0004, `paper_records`)

| Column | Meaning |
|---|---|
| `document_id` | FK `documents`, ON DELETE RESTRICT: records are evaluation evidence |
| `model`, `prompt_name`, `prompt_version`, `prompt_sha256`, `schema_name`, `evidence_check_version` | Provenance |
| `llm_call_id` | This request's cost-log row (a `cache_hit` row on a re-run) |
| `source_llm_call_id` | The call that produced the output |
| `record` | The `VerifiedPaperRecord` (JSONB) |
| `verification` | Counts by reason and loose matches (JSONB) |
| `verified_items`, `unverified_items`, `unknown_fields` | Integers, each ≥ 0 |

- A unique key on `(document_id, source_llm_call_id, evidence_check_version)` makes a cache-hit re-run return the stored row.
- Failed calls get no row here, because `llm_calls` records them with their cost.

### Failure handling

| Outcome | Result |
|---|---|
| refusal, `max_tokens`, context exceeded, `tool_use` / `pause_turn` / `stop_sequence`, invalid output, HTTP error | The LLMClient error propagates with its `llm_calls` id. No record is stored, nothing is retried. |
| Document missing or not `ingested`, page-tag lookalike | Refused before any call or reservation |

### Failed API calls (migration 0005, updates ADR 0014)

`llm_calls` gains `api_error_type` and `api_error_message`: Anthropic's own `error.type` and `error.message` from an error response, the message cut to 300 characters. Before this, a billing refusal (HTTP 400 "credit balance too low") was logged the same way as a malformed request. These columns hold the API's text about the request, never the prompt or the document. The error type also appears in the `LLMServiceError` message.

### Development papers

The 2.4 prompt work used these three corpus papers. They were chosen from titles and page counts, before reading:

| PMCID | Why |
|---|---|
| PMC9833042 | Photosynthesis, 13 pages; expected to have no accessions, so it tests `unknown` |
| PMC9883528 | Plant genomics, genome assembly, 14 pages; accessions expected |
| PMC10804481 | Plant genomics, 31 pages, the longest paper; tests page tags over a long input |

**Task 2.5 must put all three in the 15-paper development set.** The seeded split must force them there, and the forcing should be recorded with the seed. They are excluded from every evaluation number.

### First run (2026-12-16, Opus 5.5, effort medium)

| Paper | Items verified / unverified | Unknown fields | Input / output tokens | Cost (USD) |
|---|---|---|---|---|
| PMC9833042 | 18 / 0 | 1 (data_accessions) | 31,463 / 1,584 | 0.157532 |
| PMC9883528 | 44 / 0 | 0 | 29,952 / 2,715 | 0.174108 |
| PMC10804481 | 38 / 0 | 0 | 50,944 / 2,569 | 0.255156 |

- **Totals:** 100 of 100 items verified, 3 calls, 0.586796 USD (0.545720 EUR), no retries.
- **Generated report:** the records are in `docs/evaluation/extraction-dev-sample.md`.
- **Was the check working?** Yes. With every item's page shifted by one, 2 of 100 quotes still matched; both occur on two neighbouring pages.
- **Why the quotes matched:** the model copied quotes with the PDF's line breaks, line-end hyphens and special hyphens (U+2011) exactly, so the ligature and hyphen false negatives expected above did not occur on these papers.
- **Token estimate:** the input was about 2.1 characters per token, against the 4 assumed in the estimate.
- **Thinking:** none was reported (thinking tokens 0) at effort medium.

Seen while reading the records. These are notes for the labelling guide (2.5), not measurements:
- **Verified ≠ supported:** some quotes are on the right page but support only part of the value. For example, a "Hi-C scaffolding (3D-DNA, Juicebox)" item quotes only the 3D-DNA sentence, and a key finding about BUSCO quotes the LAI sentence.
- **Year is ambiguous:** PMC9833042 was given 2023 (the issue line). The manifest says 2022 (from the PMC listing), and online and issue years differ.
- **Accession ranges** were kept as one item ("SRR14643399-SRR14643404"). Reference accessions the paper reused were included (GenBank chloroplast genome, the TAIR10 chromosome).
- **Organisms:** a comparison species (*Antirrhinum majus*, used for synteny) was listed as studied.

## Consequences

- Every stored value carries a page and a quote that code has checked, so a reader can open the page and look.
- A 100 % verified rate says the quotes are real, not that the record is right. The 2.7 numbers come from human labels.
- The v1 rule will mark some correct quotes unverified once a paper's text has ligatures the model "fixes". `loose_match` will show how often; there were none on these three papers.
- The schema has no confidence score, by design: the model does not grade itself.
- Re-running with the same prompt, model and text costs nothing (cache hit) and adds no duplicate record.

## Alternatives considered

- **Native PDF input with citations:** citations cannot be combined with structured outputs, and PDF pages cost image tokens.
- **Nullable values for unknown:** `null` would be a union in the schema and easy to confuse with "forgot". An explicit status is unambiguous.
- **Empty list means unknown:** it could not tell "none stated" from "omitted"; with an explicit status, an empty `found` is an error.
- **Normalising NFKC and hyphens in the verdict:** it would raise the verified rate by changing what "verbatim" means. It is kept as a diagnostic instead.
- **Correcting the page when the quote is found elsewhere:** that would silently fill in what the model got wrong. The page is kept and `found_on_pages` is recorded instead.
- **Asking the model for a confidence or a self-check:** that is self-grading (plan 6.4).

## Sources

- ADR 0014 (LLMClient; structured-output limits; the citations restriction as given in `prompts/phase-2.md` task 2.4).
- ADR 0015 (page numbers are PDF positions; text stored verbatim).
- First-run figures: `llm_calls` and `paper_records` in the worktree database `lifesciences_extract`, 2026-12-16.
