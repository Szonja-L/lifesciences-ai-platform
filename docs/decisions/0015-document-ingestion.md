# ADR 0015: PDF ingestion, per-page storage and the PyMuPDF licence

- Status: accepted (Szonja approved the design on 2026-12-15, including the PyMuPDF licence; two refusal rules were added during the build, see "Refusals")
- Date: 2026-12-15
- Task: 2.2

## Context

Every later Track B task points at a page: extracted fields carry a source page (2.4), search results show a page (2.9) and answers cite a document and a page (2.10). So the text must be stored per page, with the page number kept exactly as the reader sees it in a PDF viewer. The corpus is 45 CC BY papers (ADR 0012); uploads come in task 2.11, so the ingest code must already treat a PDF as untrusted input.

## Decision

### Two tables (migration 0003)

`documents`: one row per PDF, identified by the SHA-256 of its bytes (unique).

| Column | Meaning |
|---|---|
| `id` | UUID, like `submissions` |
| `source` | `corpus` or `upload` |
| `pmcid` | PMC id where known, else null |
| `filename` | how a later task finds the PDF again (not a path) |
| `sha256`, `size_bytes` | identity of the bytes |
| `page_count` | null when the file could not be read far enough to count pages |
| `status` | `ingested`, `unsupported` or `failed` |
| `ingestion_error` | the reason; set exactly when `status` is not `ingested` (check constraint) |
| `extractor` | parser and version, for example `pymupdf 2.2` |
| `created_at` | UTC |

`document_pages`: one row per page: `page_number` (from 1, unique per document), `text`, `char_count` and `needs_ocr`. A check constraint makes the database refuse a `char_count` that differs from `char_length(text)`. Deleting a document deletes its pages.

The PDFs are not stored in the database or the repository. `filename` and the folder convention (`data/raw/corpus/`) locate the file. Task 2.10's native PDF citations need the bytes, and will read them from there.

### Page numbers

`page_number` is the 1-indexed position of the page in the file, which is what a PDF viewer shows. It is not the page label printed by the journal (for example "e1234" or "6112"). Labels are not stored; a citation says "PDF page n".

### What is stored

Text is stored as the extractor returned it (`page.get_text("text")`):

- No re-ordering. `sort=True` would sort by position and scramble two-column layouts.
- No Unicode normalisation. NFKC would turn "CO₂" into "CO2" and "m²" into "m2", which changes the science. Search (2.9) must normalise at query time instead. The corpus has 3,080 ligature code points (ff, fi, fl, ffi, ffl) in 24 of the 45 papers, so this will matter.
- Only characters PostgreSQL cannot store are touched: NUL characters are removed and lone surrogates replaced. Neither occurs in the corpus; the code is tested on synthetic input.

An empty page is stored as an empty string, never null, and is flagged. An error while reading a page is never turned into an empty page.

### Refusals (status `failed`, row kept, no pages)

The row is kept so the same bytes are not tried again and the reason can be shown. Reasons never quote the document.

- empty file, larger than 20 MiB (the manifest's per-file limit), or no `%PDF-` header in the first 1,024 bytes;
- the parser cannot open it. The PDF type is forced, so MuPDF does not guess EPUB, XPS or image formats from the content;
- encrypted, including a file with only an owner password. Such a file opens without a password and `is_encrypted` is then False, so the encryption entry in the metadata is checked as well (found while testing: not part of the approved design, which only said "encrypted");
- damaged: MuPDF had to repair the structure (`is_repaired`). Found while testing: a truncated download is repaired into pages with no text, which would look like a scanned document. None of the 45 corpus files is repaired;
- no pages, or any single page that raises an error.

### Scanned pages

A page with fewer than 50 non-whitespace characters is flagged `needs_ocr`. A document is `unsupported` when more than half of its pages are flagged; its pages are kept. OCR is not supported (plan 6.3).

The threshold is a judgement, not a measurement: the thinnest page of the 45 papers has 132 non-whitespace characters (153 with whitespace; a figure page), so no real scanned page has tested it. It is tested on synthetic pages at 49 and 50 characters. Change it with evidence from a scanned sample.

### Idempotence and transactions

The SHA-256 identifies a document, so ingesting the same bytes again, under any name or source, returns the stored result and writes nothing. A document and its pages are written in one transaction. If two processes ingest the same bytes at once, the unique constraint refuses the second insert and the second caller gets the stored document.

### Corpus command

`python scripts/ingest_corpus.py` reads `data/corpus/manifest.json`, checks each file in `data/raw/corpus/` against the manifest's SHA-256 and ingests only exact matches. A missing or mismatched file is reported as `not verified` and not ingested. The exit code is 1 if any paper is not verified, failed or unsupported, and 2 if the manifest or database cannot be used. `docs/evaluation/ingestion.md` is generated from the database by `python -m lifesciences_platform.documents.corpus.ingestion_report`.

### Licence: PyMuPDF is AGPL-3.0

PyMuPDF is offered under AGPL-3.0 or a paid Artifex commercial licence (PyPI metadata checked on 2026-12-15, version 2.2). AGPL requires that users of a network service built on it can get the source of that service. This repository is a public portfolio project, so its source is open. Szonja accepted the AGPL for that use on 2026-12-15. The repository has no LICENSE file; adding one is a separate decision, and the AGPL dependency should be part of it. If the project is ever run as a closed service, replace PyMuPDF (for example with pypdf, BSD) or buy the commercial licence.

## Consequences

- Page-level evidence exists for every ingested paper, with the extractor version recorded.
- Reading order of two-column pages is whatever MuPDF returns. It was not checked page by page.
- An upload goes straight to MuPDF, a C library parsing untrusted bytes. The 20 MiB limit bounds memory, but not a hostile file's parse time or a parser bug. Running extraction in a separate process belongs to the upload task (2.11). There is no page-count cap yet.
- A file refused as damaged would also refuse some old but readable PDFs that MuPDF repairs silently. Accepted: a refusal with a reason is safer than text that may be incomplete.
- Moving to another parser means re-ingesting; `extractor` shows which rows to redo.

## Alternatives considered

- **pypdf or pdfminer.six (permissive licences).** Slower and weaker on layout; not measured here. They are the fallback if the AGPL becomes a problem.
- **One text blob per document with page markers.** Cheaper, but every page lookup would parse the blob, and the database could not enforce page uniqueness or numbering.
- **Storing the PDFs in PostgreSQL.** About 168 MiB for the corpus, no query needs it, and the files are already checksummed on disk.
- **OCR for scanned pages.** Out of scope for this task and for the corpus, which has none.

## Sources

- PyMuPDF on PyPI (licence and wheel list), checked 2026-12-15: <https://pypi.org/project/PyMuPDF/>
- Corpus statistics: `docs/evaluation/ingestion.md`, generated from the stored pages.
