# ADR 0028: Evaluation labels: dev/test split, label formats and guide decisions

- Status: accepted (Szonja approved the design and the five guide decisions on 2026-12-17)
- Date: 2026-12-17
- Task: 2.5

## Context

Task 2.7 scores model records against hand labels (plan 6.4) and task 2.8 compares entity extraction against hand spans. Both numbers are only worth reporting if the answer key is independent of the models, is the same shape as what it is compared with, and was made under written rules. Task 2.4 (ADR 0016) fixed the record format and listed five questions its first run raised; they had to be settled before anyone labelled.

Constraints: public CC BY corpus text only; labels are never produced or pre-filled by a model; no document text or labels in logs; one labeller (Szonja), about 12 hours of work.

## Decision

### Split

- 30 test and 15 development papers, in proportion to the two topics: test 15 photosynthesis and 15 plant-genomics, development 8 and 7 (largest remainder).
- Seed `20261216`, fixed before the split was looked at. Within a topic papers are ordered by `sha256("<seed>:<pmcid>")` and the first ones fill the development quota. A hash, not Python's `random`, so the result cannot change with a Python version.
- PMC9833042, PMC9883528 and PMC10804481 are forced into development (they were used for the 2.4 prompt work). They count against their topic's quota, so the topic counts do not move. Cost of forcing: the random draw for development is 12 papers instead of 15, and three hand-picked papers (one the longest, 31 pages) are out of the test set.
- `evaluation/papers/split.csv` records `set` and `forced` per paper. A test rebuilds it from `selection.csv` and the seed, byte for byte.
- Development papers are never labelled and are excluded from every evaluation number.

### Label formats

Reuse `PaperRecord` (ADR 0016) for field labels, so 2.7 compares a label and a record field by field with no translation. `labels.jsonl`, one line per test paper:

```
{"label_format": "paper-labels-v1", "pmcid", "page_count", "guide_version",
 "source_sha256", "labels": <PaperRecord>}
```

The CSV column `quote` becomes the item's `evidence`. Entity spans, `entity_labels.jsonl`:

```
{"label_format": "entity-labels-v1", "pmcid", "page": 1, "page_char_count", "page_sha256",
 "guide_version", "source_sha256",
 "entities": [{"entity_type", "start", "end", "text"}, ...]}
```

- Pages are 1-based PDF positions, the same as `document_pages.page_number`.
- Offsets are 0-based, `end` exclusive, in Python characters (Unicode code points), the same as PostgreSQL's `char_length`, over the page text exactly as stored.
- Spans cover PDF page 1 of each test paper, which is the abstract page by rule: "abstract" is missing from the first four pages of 17 of the 45 papers, so it cannot be searched for.
- `source_sha256` is the hash of the filled CSV with CRLF read as LF; `page_sha256` is the hash of the stored page text, so a later task can tell if the text under the offsets changed.
- No timestamps: the same labels give the same bytes.

### Workflow

A person fills `fields.csv` and `entities.csv`, generated per paper. The template holds the column names, the seven field names and the stored text of page 1, and nothing else. The template module imports only constants; a test checks that no label module imports the LLM client, the cost log or the stored-record models. The only `extraction` module used is `evidence.py`, the pure quote rule.

For spans, a person gives the text and the tool finds the offsets (`which` = empty, `all` or the n-th), because nobody counts characters by hand. Explicit `start` and `end` are accepted and must match the text.

### Validator

- Header must be exactly the layout (comma, semicolon or tab; BOM tolerated). A header with a model-shaped column (`verification`, `reason`, `found_on_pages`, `loose_match`, `evidence_check_version`, `evidence`, `confidence`, `prompt_*`, `llm_*`, ...) is refused with its own code.
- Fields: all seven present; `found` or `unknown`; `unknown` is one empty row; values not blank or placeholder; page in 1..page_count; quote required except for authors; at most one title and one year; at most five key findings; no repeated value.
- Quote check: the v1 whitespace rule of ADR 0016, and also accepted when the loose match (NFKC, joined line-end hyphens) holds, because a quote copied from a PDF viewer differs from the stored text in ligatures (24 of the 45 papers have them). This is a typo guard for a human, not an integrity check on a model.
- For `year`, `techniques`, `data_accessions` and `key_findings` the quote must contain the whole value.
- Entities: offsets inside the page; slice equals the text under the whitespace rule; text found as a whole token; ambiguous text needs `which`; spans must not overlap; one `none` row for an empty page; an empty file is refused.
- Messages carry row numbers and codes, never a typed value or page text.

### Guide decisions (the five questions from ADR 0016)

| Question | Decision |
|---|---|
| Year | The year of first online publication, not the issue year |
| Accession ranges | One item, as written (dash normalised) |
| Reused reference accessions | Not counted: only data the authors generated and deposited |
| Comparison species | Not organisms of the paper; the `organisms` field only. Entity spans mark every mention |
| Quote support | The quote must contain the whole value |

Two of these do not agree with the extraction prompt `paper_record/v1`: its field description says accessions "deposited or reused", and it asks for "year of publication" without saying which. Until a new prompt version aligns them, 2.7 will count a model's reused accessions as false positives and may count an issue year as a wrong year. That is a measured cost of a wording gap, to be reported as such, not a reason to bend the labels; changing the prompt is a decision for 2.6 or 2.7 (dev papers only).

## Consequences

- The answer key has a version (`guide_version`), the file it came from (`source_sha256`) and the page text it refers to (`page_sha256`).
- The validator catches typos and offsets that no longer fit; it cannot catch a wrong but well-formed label. One labeller means no agreement figure.
- Evaluation of `techniques` and `key_findings` by exact match will understate a correct model; 2.7 decides how to score them.
- Validation needs the corpus ingested in the database (or a pages JSON). CI cannot validate real labels, because it has no ingested papers; it runs the validator on the synthetic example.
- If the test split must change (a paper in `selection.csv` is swapped), the split is regenerated and labels of a paper that moves to development stop being used.
- Spans for scispaCy comparison: scispaCy's biomedical models may have no technique class; 2.8 reports techniques separately if so.

## Alternatives considered

- **A new label format with its own schema.** Rejected: a second shape means a translation step in 2.7 where mistakes hide.
- **Hand-typed character offsets.** Rejected: unworkable and error-prone. The tool finds them from the text; typed offsets are only checked.
- **Strict quote matching for labels** (the model's rule). Rejected for humans: copying from a PDF viewer changes ligatures and hyphens, so a correct label would be refused.
- **Python `random.Random(seed)` for the split.** Rejected: the stream is not guaranteed across Python versions; a hash order can be redone by hand.
- **Detecting the abstract page by keyword.** Rejected: 17 of 45 papers never print the word in the first four pages. Page 1 by rule.
- **Labelling the development papers too.** Rejected: they are not scored, and 15 more papers is about 6 hours of work for no reported number.

## Sources

- ADR 0016 (record format, the five questions, forced development papers), ADR 0015 (page numbers and stored text).
- `PROJECT_PLAN.md` section 6.4.
- Page 1 character counts and the "abstract" check: a one-off look at the 45 PDFs on 2026-12-16 (numbers only, nothing committed).

## Amendment 1 (2026-12-18, before any real paper was labelled)

Task 2.7 needs `labels.jsonl` and nothing from the entity labels, which only task 2.8 reads, and labelling the seven fields is the larger share of the work. The build as designed wrote a paper to both files or to neither, so 2.7 could not start until every entity span was labelled too. Two changes, both made before any real label existed and not in response to any result:

1. **`--fields-only` on `validate` and `build`.** It checks `fields.csv` alone and `build` writes `labels.jsonl` alone. `entities.csv` is neither required nor read. The line written for a paper is byte for byte the line a full build writes (a test compares them), so the later full build rewrites `labels.jsonl` unchanged and adds `entity_labels.jsonl`. The rule "a paper is written to both files or to neither" holds for a full build; a fields-only build is the one stated exception. To keep the two files from drifting apart, a fields-only `build` refuses to run (exit code 2) while an `entity_labels.jsonl` exists in the output directory.
2. **`suggest-authors`.** The 30 test papers have 256 authors in the corpus manifest (public bibliographic listing data written by task 2.1, not model output), and each needs a row. The command writes `authors_from_manifest_UNVERIFIED.csv` into each paper's labelling folder, in `fields.csv` layout without a header (`authors,found,<name>,1,`), so the rows paste straight in. It is a typing aid, not a label: no validator or build reads that file, the names only become labels when Szonja pastes them into `fields.csv`, and every name must be checked against the PDF as printed (the manifest may differ in initials, diacritics and order, and the validator does not check the page of an author row because its quote may be empty). Nothing else is suggested: the title is one row copied from the PDF, the year follows guide decision 1 and the manifest year does not (2.4 saw the two disagree), and the other fields need reading.

GUIDE rule 1 ("never fill a field from a database") gets one exception for the second change, worded in the guide. Independence from the models is unchanged: the labelling package still imports no model, client, cost-log or stored-record module (a test covers `suggest.py` as well), and the template still holds no data of its own.

Consequence: `labels.jsonl` can exist while `entity_labels.jsonl` does not. Task 2.8 must check that `entity_labels.jsonl` covers all 30 papers before it uses it.
