# Phase 2: document intelligence, Track B (plan weeks 5-8)

Reference: PROJECT_PLAN.md section 12.4, section 6, section 5.4 (LLM usage rules), section 9 Month 2, section 13.
Phase gate: measured field-level precision, recall and F1 on 30 hand-labelled papers; LLM vs scispaCy entity comparison; 50 hand-judged Q&A pairs with citation correctness; mentor review 1 notes in `docs/evidence/`; evidence package 2; tag `v0.2`.
Expanded by the planning session of 2026-12-04 (Opus 5.5). Paste one task block per session, after `prompts/session-start.md`. Tasks run in the order of the table below, not in id order.

## Phase prompt from the plan (section 12.4)

```text
Implement Track B in PROJECT_PLAN.md incrementally.

1. Download script for the CC-BY corpus with checksums; PyMuPDF extraction with page-level provenance.
2. Pydantic schema for a scientific paper with unknown values and source page per field.
3. LLMClient over the official anthropic SDK: structured outputs via messages.parse(), response cache keyed by content hash + model + prompt version, per-call cost log, LLM_MONTHLY_BUDGET_EUR cap, prompt files under version control. Default model from config (claude-opus-5-5), with claude-haiku-5-5 as the comparison arm.
4. Evaluation script for field-level precision, recall and F1 against evaluation/papers/labels.jsonl.
5. Entity extraction with a scispaCy baseline and the same evaluation.
6. PostgreSQL full-text search, then question answering with document and page citations. Evaluate native PDF citations against chunk retrieval on the 50 Q&A pairs.
7. Streamlit pages: upload, record with page references, search, ask, inspect evidence, export.

Do not build a generic chatbot. Never invent references. State the cost and privacy implications of every external call before adding it. Report measured numbers only.
```

## Order, dependencies and Szonja's time

| Order | Id | Task | Model | Depends on | Waits on Szonja |
|---|---|---|---|---|---|
| - | 2.1 | Paper corpus | Sonnet | Done on `task/2.1-corpus` (760c3b6), merge pending | Merge; skim corpus titles before labelling |
| 1 | 2.3 | LLMClient (continue uncommitted work), ADR 0014, migration 0002 | Opus | 2.3 branch brought up to date with `main` | Before the live call: key, console spend limit, key in `.env` only |
| 2 | 2.2 | PDF ingestion, `documents` and `document_pages`, ADR 0015 | Sonnet | 2.1 and 2.3 merged | |
| 3 | 2.4 | Paper record schema and single-paper extraction, ADR 0016 | Opus | 2.2 merged | |
| 4 | 2.5 | Dev/test split, labelling guide, label tooling | Sonnet | 2.4 merged | Labelling, about 8 hours plus 2 for entity spans, weeks 6-7 |
| 5 | 2.6 | Message Batches and bulk extraction, Opus and Haiku arms | Sonnet | 2.4 merged | |
| 6 | 2.9 | PostgreSQL full-text search | Sonnet | 2.2 merged | Write the 50 questions after this task, before 2.10 |
| 7 | 2.7 | Field-level evaluation, Opus vs Haiku | Sonnet | 2.6 merged, field labels finished | Field labels |
| 8 | 2.8 | Entity extraction: scispaCy baseline vs LLM spans | Sonnet | 2.2 merged, entity labels finished | Entity labels |
| 9 | 2.10 | Grounded Q&A, chunk retrieval vs native PDF citations, ADR 0018 | Opus | 2.9 merged, 50 questions committed | Judging 100 answers (50 questions x 2 arms), about 3-4 hours |
| 10 | 2.11 | Streamlit pages | Sonnet | 2.4, 2.9, 2.10 merged | |
| 11 | 2.12 | Q&A results report, mentor review 1 notes | Sonnet | Judging finished, mentor review held | Mentor review 1 (book it now) |
| 12 | 2.13 | Evidence package 2, tag `v0.2` | Sonnet | All above | |

2.7 and 2.8 can swap places, and 2.9 can move earlier, depending on when labels are ready. One task per session, sequentially.

## Rules for the whole phase

**Migrations.** `main` is at 0001. A task that needs a migration takes the next number after `main`'s head when it starts, and starts from a `main` that already holds every earlier Phase 2 migration. Expected: 0002 `llm_calls`/`llm_cache` (2.3), 0003 documents (2.2), 0004 paper records (2.4), then 2.6, 2.8, 2.9 and 2.10 in the order they run, if they need one. 2.2 adds a test that fails when Alembic has more than one head. Each worktree uses its own database name in its `.env` (for example `lifesciences_llm` for 2.3); the shared `lifesciences` database is only upgraded from `main`.

**ADR numbers.** 0001-0008 are on `main`; 0009-0013 are on branches (3.1, 3.2, 2.1, 5.1). Phase 2 reserves 0014 LLMClient (2.3), 0015 document ingestion (2.2), 0016 paper schema and evidence check (2.4), 0017 entity baseline (2.8, only if it is an architectural choice), 0018 Q&A retrieval and citations (2.10). Message Batches (2.6) updates ADR 0014. Any other session starts at 0019.

**API spend.** The phase stays under 30 EUR. Estimates below are in USD from the pricing page checked on 2026-12-04 (Opus 5.5: 4 / 20 USD per million input / output tokens, cache reads 0.20; Haiku 5.5: 0.10 / 0.50 up to 100K prompt tokens; Batch API 50 % off). Each API task has a ceiling: when the cost log for the task passes it, stop and report before spending more. Every task report states the task's logged spend and the phase total from `llm_calls`. Estimates assume about 16 pages and 32K text tokens per paper (rough page count of 36 of the 45 PDFs) and are replaced by measured numbers as soon as they exist.

**Privacy.** Only the public CC BY corpus, synthetic test text and questions Szonja writes go to the API. Labels, judgements and anything uploaded through Streamlit are never sent automatically. Logs carry ids, statuses, token counts and costs, never prompt or document text. What leaves the machine is held by Anthropic under its API data retention terms (ADR 0014 links the page, checked in 2.3).

**Provisional until the mentor conversation.** `docs/evidence/mentor-notes.md` does not exist. Corpus topic (plant genomics, photosynthesis), document language (English) and the absence of sample documents are provisional. No task assumes a mentor outcome.

---

## Task 2.1 Paper corpus (done, merge pending)

Model: Sonnet.

State: done on branch `task/2.1-corpus`, commit 760c3b6, ADR 0012, CI not yet run on a pull request. Not planned again.

Merge: open a pull request so CI runs, merge with a merge commit (keeps 760c3b6), then paste the lines from `docs/handoff/2.1.md` into PROGRESS.md, CHANGELOG.md and docs/interview-notes.md and delete the handoff file. Szonja merges.

---

## Task 2.3 LLMClient (continue the uncommitted work)

Model: Opus (every later API call goes through this interface; the budget and cache logic must be right).

Goal: finish, test, document and commit the LLMClient that already exists uncommitted in `../lsp-task-2.3` on branch `task/2.3-llmclient`, and make one real call that shows up in the cost log.

Reads: PROJECT_PLAN.md section 5.4; in the worktree: `git status`, the diff, `src/lifesciences_platform/common/llm/`, `migrations/versions/0002_create_llm_calls_and_llm_cache.py`, the six `tests/**/test_llm_*.py` files, `.env.example`, `common/config.py`. Do not open `.env`.

What exists (inspected read-only on 2026-12-04, not run): client with one `parse` method, cache store, cost log with a reserve-then-finish budget check, EUR cap that refuses live calls when `LLM_MONTHLY_BUDGET_EUR` or `LLM_EUR_PER_USD` is unset, USD price table matching the pricing page, transport using `messages.create()` with the schema `messages.parse()` would send, fake API for tests, one prompt `smoke_test/v1.md`, migration 0002 applied to the separate database `lifesciences_llm` (no rows in `llm_calls`). Missing: ADR file, handoff note, commit. Tests have not been run by the planning session.

Produces:
- First, bring the branch up to date with `main` (848a6d9 or later). Propose the method (commit then rebase is safe: the branch was never pushed) and wait for approval. Expect a conflict in `.gitattributes`: keep every line.
- Review the existing code against plan 5.4 and report gaps before changing anything. Check at least: every `stop_reason` (including `refusal` with `stop_details`, `max_tokens`, context too long) handled and logged; cache key covers content hash, model, prompt version and output schema; nothing but `transport.py` imports `anthropic`; no prompt or document text in logs.
- Fix the SDK pin in `pyproject.toml` to the installed major version, with the reason in the comment.
- `docs/decisions/0014-llm-client.md`: interface, cache key, cost log, fail-closed budget in EUR with an explicit exchange rate, why `messages.create()` plus the SDK schema transform instead of `messages.parse()`, stop_reason handling, no server-side fallback (and why), data retention link checked on the day, what Batch support (2.6) will add.
- `docs/handoff/2.3.md` only if the task cannot finish in one session.
- One live smoke call with the synthetic smoke prompt on `claude-haiku-5-5`, after Szonja confirms the three actions below. Show the `llm_calls` row (status, tokens, cost) and a second identical call returning a cache hit at zero cost.

Szonja's actions before the live call: API key created; spend limit set in the Anthropic console; key only in the worktree's `.env` (never in code, shell history or chat), plus `LLM_MONTHLY_BUDGET_EUR` (suggested 20, because the phase spans two months) and `LLM_EUR_PER_USD` from a source she chooses.

API spend: under 0.10 USD; ceiling 1 USD. Privacy: only the synthetic smoke prompt is sent.

Acceptance: `make check` green in the worktree with the database tests running (not skipped); the live call and cache hit pasted; ADR 0014 written; commit hash recorded. After merge, `alembic upgrade head` on `main` moves the shared database to 0002.

Do not: add batch support, PDF or citation input, or any extraction prompt; call any model other than for the smoke test; read or print `.env`; push or merge.

---

## Task 2.2 PDF ingestion with page provenance

Model: Sonnet.

Goal: every corpus PDF stored as a document with one row of text per page, so every later answer can point to a page.

Depends on: 2.1 and 2.3 merged into `main` (migration 0002 present).

Reads: PROJECT_PLAN.md sections 6.2, 6.3 (items 1-2); `data/README.md`; `data/corpus/manifest.json`; `src/lifesciences_platform/documents/corpus/`; `common/db.py`; `migrations/`; ADR 0004 and 0012.

Produces:
- Dependency `pymupdf` (say why and the licence: PyMuPDF is AGPL; record that this is acceptable for a public portfolio repository, or stop and ask).
- Migration 0003: `documents` (id, source such as `corpus` or `upload`, pmcid where known, SHA-256 unique, file size, page count, status, ingestion error, created_at) and `document_pages` (document id, page number 1-indexed, text, character count, unique on document and page).
- `src/lifesciences_platform/documents/ingest.py`: open a PDF, store text per page, refuse encrypted or unreadable files with a stored reason, flag pages with almost no text as `needs_ocr` and the document as unsupported when most pages are like that (documented limitation, plan 6.3).
- A command to ingest the downloaded corpus from `data/raw/corpus/` (verified by the manifest SHA-256 first). Re-running it changes nothing.
- Test that Alembic has exactly one head.
- Tests on small synthetic PDFs generated in the test (text PDF, empty page, encrypted, not a PDF); no corpus PDF in tests.
- ADR 0015: per-page storage, page numbering, what counts as scanned.
- `docs/evaluation/ingestion.md`: measured page counts, characters per page and `needs_ocr` pages for the 45 papers.

Acceptance: all 45 corpus papers ingested locally with page counts reported; `make check` green.

Do not: call the API; add OCR; add search; store PDFs in the database or the repository.

---

## Task 2.4 Paper record schema and single-paper extraction

Model: Opus (the schema fixes the label format, the evaluation and the tables for the rest of the phase).

Goal: a validated record for one paper in which every field has a value or `unknown`, a source page, and a short evidence quote that code has checked against that page.

Depends on: 2.2 merged.

Reads: PROJECT_PLAN.md sections 6.3 and 6.4; ADR 0014 and 0015; `common/llm/`; `documents/`.

Produces:
- `src/lifesciences_platform/documents/schema.py`: Pydantic `PaperRecord` with title, authors, year, organisms, techniques, data accessions, key findings. Each value carries `source_page` and `evidence` (a short verbatim quote). `unknown` is explicit, never an empty string or a guess.
- Prompt `common/llm/prompts/paper_record/v1.md`. The document goes in as page-tagged text from `document_pages` (cheaper than native PDF), not as a PDF.
- Evidence check in code: a quote that is not found on its stated page (after whitespace normalisation) marks the field `unverified`; the record stores both. Citations cannot be combined with structured outputs (API returns 400), so this check replaces them here.
- Migration 0004: `paper_records` (document id, model, prompt version, LLM call id, record JSON, verification summary, created_at).
- Run on 3 papers from the 15-paper development set only (the split is fixed in 2.5; until then pick 3 and record which). No test-set paper is used for prompt work.
- ADR 0016: schema, `unknown`, evidence check, why page-tagged text and not native PDF for extraction.

API spend: about 3 USD (Opus, up to 9 calls); ceiling 5 USD. Privacy: public CC BY text only.

Acceptance: 3 records with page and evidence per field shown; count of verified and unverified fields reported; tests with the fake API for every stop_reason path and for a quote on the wrong page; `make check` green.

Do not: run the whole corpus; use the test papers; add batch support; let the model grade itself.

---

## Task 2.5 Dev/test split, labelling guide and label tooling

Model: Sonnet.

Goal: Szonja can label 30 test papers in about 8 hours, plus about 2 hours of entity spans, without seeing model output.

Depends on: 2.4 merged (schema).

Reads: PROJECT_PLAN.md section 6.4; `documents/schema.py`; `evaluation/README.md`; `data/corpus/selection.csv`.

Produces:
- `evaluation/papers/split.csv`: 30 test and 15 development papers, stratified by topic, chosen by a seeded script before any bulk extraction, committed with the seed.
- `evaluation/papers/GUIDE.md`: how to label each field, when to write `unknown`, how to record the page, how to normalise organism names and accessions; entity spans (genes, organisms, techniques) on the abstract page of each test paper only, with start and end character offsets in the stored page text.
- A label workflow: a generated CSV template per paper (fields, plus the abstract page text for spans) and a script that validates filled CSVs and writes `evaluation/papers/labels.jsonl` and `evaluation/papers/entity_labels.jsonl`. Labels are never pre-filled from model output.
- Tests for the validator (missing field, page out of range, span offsets outside the page, offsets that do not match the quoted text).

Szonja's time after this task: about 10 hours across weeks 6-7. 2.7 and 2.8 wait for it.

Acceptance: one paper labelled end to end as a dry run (by Szonja, or a synthetic example clearly marked) and converted; `make check` green.

Do not: call the API; show model records in the label templates; label on Szonja's behalf.

---

## Task 2.6 Message Batches and bulk extraction

Model: Sonnet.

Goal: records for all 45 papers from both models, at batch prices, through the same cache and cost log.

Depends on: 2.4 merged. Not on labels.

Reads: ADR 0014 and 0016; `common/llm/`; `documents/extraction` code from 2.4.

Produces:
- Batch support in the LLMClient: submit, poll, collect by `custom_id`, cost at batch prices, budget reserved for the whole batch before submitting, cache hits skipped, each result logged as one `llm_calls` row. Migration only if the cost log needs new columns. ADR 0014 updated.
- Bulk run: `claude-opus-5-5` and `claude-haiku-5-5` over all 45 papers with prompt v1 (or the version 2.4 ended with), records stored.
- Measured cost and time per document per model.

API spend: about 6.5 USD Opus plus 0.2 USD Haiku; ceiling 10 USD. Privacy: public CC BY text only.

Acceptance: 90 records (or failures with stop_reason listed); measured cost table; tests with a fake batch API (partial failure, expired request, results out of order); `make check` green.

Do not: change the prompt after looking at test-set output; compute accuracy (that is 2.7).

---

## Task 2.9 PostgreSQL full-text search

Model: Sonnet.

Goal: keyword search over the page text that returns document, page and a snippet.

Depends on: 2.2 merged.

Reads: PROJECT_PLAN.md section 6.3 item 5; ADR 0015; `documents/`; `api/`.

Produces:
- Migration: generated `tsvector` on `document_pages` with a GIN index (English configuration; say why).
- `documents/search.py` and `GET /search?q=` returning document, page number, rank and a highlighted snippet, paginated, with input limits.
- Tests on synthetic pages (ranking, no match, empty or overlong query, special characters).
- Short note in `docs/evaluation/` with measured query time on the 45 papers.

After this task: Szonja writes the 50 questions in `evaluation/qa/questions.jsonl` (question, expected answer, supporting document and page), before 2.10 runs.

Acceptance: example queries pasted; `make check` green.

Do not: add pgvector or embeddings; call the API.

---

## Task 2.7 Field-level evaluation, Opus vs Haiku

Model: Sonnet.

Goal: measured precision, recall and F1 per field for both models on the 30 test papers, with cost.

Depends on: 2.6 merged; `labels.jsonl` complete.

Reads: PROJECT_PLAN.md sections 6.4 and 13; `evaluation/papers/GUIDE.md`; ADR 0016.

Produces:
- `src/lifesciences_platform/documents/evaluation.py` and a command: per field precision, recall, F1; exact match where meaningful; list fields compared as sets after the guide's normalisation; `unknown` handled as the guide says; page correctness reported separately from value correctness.
- `docs/evaluation/extraction.md`: test-set size, method, per-field table for both models, cost and time per document, failure rate, share of records needing manual correction, unverified-evidence rate, limitations. Development papers are excluded from the numbers.
- Tests on hand-made label/record pairs with known scores.

Acceptance: numbers come from the script run pasted in the report; recommendation for the bulk model based on them; `make check` green.

Do not: use an LLM to grade; tune the prompt on test papers; round numbers into claims the table does not show.

---

## Task 2.8 Entity extraction: scispaCy baseline vs LLM spans

Model: Sonnet.

Goal: genes, organisms and techniques on the 30 labelled abstract pages, extracted by scispaCy and by the LLM, compared on the same spans.

Depends on: 2.2 merged; `entity_labels.jsonl` complete.

Reads: PROJECT_PLAN.md sections 6.3 item 4 and 6.4; `evaluation/papers/GUIDE.md`.

Produces:
- First, check that scispaCy and a model fit Python 3.12 and the current spaCy version; report what installs and its size before adding anything. If it does not install, stop and propose an alternative baseline.
- Entity spans stored with document, page and character offsets (migration if a table is needed).
- LLM span extraction through the LLMClient (prompt `entities/v1.md`), with offsets checked against the page text in code.
- Evaluation: exact and overlap precision and recall per entity type for both, in `docs/evaluation/entities.md`, with cost.
- ADR 0017 only if the baseline choice is architectural.

API spend: about 1-2 USD (the model chosen in 2.7, abstract pages only); ceiling 4 USD. Privacy: public CC BY text only.

Acceptance: comparison table from a pasted run; `make check` green.

Do not: label spans for Szonja; extend beyond abstract pages.

---

## Task 2.10 Grounded Q&A: chunk retrieval vs native PDF citations

Model: Opus (answer grounding and the comparison design decide what the evaluation can claim).

Goal: answers to the 50 questions with document and page citations, from two methods, ready for Szonja to judge.

Depends on: 2.9 merged; `evaluation/qa/questions.jsonl` committed by Szonja.

Reads: PROJECT_PLAN.md sections 5.4, 6.3 item 6 and 6.4; ADR 0014 and 0015; `documents/search.py`.

Produces:
- A citations call in the LLMClient (no structured output: the two cannot be combined), logged and cached like the rest.
- Arm A, chunk retrieval: full-text search picks pages, sent as content blocks with citations enabled; citations map back to document and page.
- Arm B, native PDF: the paper sent as a PDF document with citations enabled, prompt caching so several questions on one paper reuse the cached document; `page_location` stored.
- An answer may say the sources do not answer the question; that is stored as such.
- Answers, citations and cited text stored (migration), plus a judging sheet `evaluation/qa/judging.csv` with the two arms in random order and the arm hidden.
- ADR 0018: the two methods, what is compared, why the arm is hidden.

API spend: about 10 USD (Opus, both arms, about 57K tokens per paper for the native arm); ceiling 14 USD. Privacy: public CC BY papers and Szonja's questions.

Acceptance: 100 answers stored; judging sheet generated; cost per arm reported; tests with a fake API including a refusal, no citations returned, and a citation to a page outside the document; `make check` green.

Do not: judge the answers or use an LLM to judge; build a chat interface.

---

## Task 2.11 Streamlit pages

Model: Sonnet.

Goal: a reviewer can upload a paper, see its record with page references, search, ask a question and inspect the cited passage, and export.

Depends on: 2.4, 2.9 and 2.10 merged.

Reads: PROJECT_PLAN.md sections 6.3 and 6.5; `apps/streamlit_app/`; ADR 0008.

Produces:
- Pages: upload (type and size checks, stored and ingested); record view with page and evidence per field and the verification flag; search; ask, showing each citation with its page text; processing history with model, prompt version and cost; export of records as JSON and CSV.
- Uploaded documents are never sent to the API automatically: an explicit button shows the estimated cost and a "public documents only" notice first. Corpus records come from the cache.
- Tests for the API endpoints the pages use; the existing Streamlit test approach for the rest.

Acceptance: a click-through by Szonja (screenshots go to evidence 2); `make check` green.

Do not: add authentication, a chat history or new extraction logic.

---

## Task 2.12 Q&A results and mentor review 1

Model: Sonnet.

Goal: measured citation correctness for both arms and the mentor review written up.

Depends on: Szonja's judging of `evaluation/qa/judging.csv` finished; mentor review 1 held.

Reads: ADR 0018; `evaluation/qa/`; PROJECT_PLAN.md section 3.

Produces:
- Script that unblinds the judging sheet and computes per arm: share of answers fully supported by their citations, partially supported, unsupported, correct "not answerable"; cost per answer.
- `docs/evaluation/qa.md` with method, sizes, results and limitations.
- `docs/evidence/mentor-notes.md` (review 1 section) from Szonja's notes: only what was said, nothing confidential.

Acceptance: numbers from a pasted run; `make check` green.

Do not: re-run the API; change judgements; write the mentor notes from memory or invent them.

---

## Task 2.13 Evidence package 2

Model: Sonnet.

Goal: `prompts/evidence-package.md` with N = 2, version 0.2.0, tag `v0.2`.

Depends on: all tasks above; CI green.

Reads: `prompts/evidence-package.md`; `docs/evaluation/`; `docs/evidence/month-1.md` as the format example.

Produces: what `prompts/evidence-package.md` lists, including the phase's total API spend from `llm_calls`.

Acceptance: CI green on the commit, then Szonja tags `v0.2`.

Do not: quote a number that is not in `docs/evaluation/` with its source.

---

## Changes from the plan

- LLMClient decision record is ADR 0014, not "ADR 0004": 0004 is the database ADR, and 0009-0013 are used on branches.
- 2.3 runs before 2.2: its uncommitted migration 0002 is already applied in its own database; running 2.2 first would mean renumbering it.
- Plan 5.4 estimates about 15K tokens per paper; a rough page count gives about 16 pages and 32K text tokens per paper, about 57K as native PDF (pricing page: 1,500-3,000 text tokens plus up to 1,568 image tokens per page). Cost estimates use the higher figures.
- Plan 5.4 asks for `messages.parse()`; the 2.3 code uses `messages.create()` with the same schema so refusals and truncations keep their token usage and can be costed. Recorded in ADR 0014.
- Citations and structured outputs cannot be combined (API returns 400), so extraction gets page and evidence from the schema plus a code check, and native citations are used only for Q&A.
- The plan names no development set. The 45 papers are split into 15 development and 30 test, so prompts are never tuned on the papers that measure them.
- Entity spans are labelled on the abstract page of each test paper only (Szonja, 2026-12-04): labelling every span in 30 full papers does not fit the time budget. About 2 extra hours.
- Comparing two Q&A methods doubles the judging to 100 answers.
- The schema task runs on Opus, not Sonnet. Old 2.4 is split into 2.4 and 2.6; old 2.8 into 2.9 and 2.10; mentor review moves into 2.12. Tasks are renumbered 2.4-2.13.
- `LLM_MONTHLY_BUDGET_EUR` caps a month, not the phase; the phase total is tracked from `llm_calls` in every task report.
- The mentor conversation has not happened: topic, language and sample documents are provisional, and no second corpus is planned.
- PyMuPDF is AGPL-licensed; plan 5.2 does not mention it. 2.2 records the licence decision.
