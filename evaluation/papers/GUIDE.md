# Labelling guide

Guide version: 1

This is how to label the 30 test papers in [`split.csv`](split.csv). The labels are the answer key for tasks 2.7 (field-level evaluation) and 2.8 (entity extraction), so every rule here exists to make two readers write the same label. Decisions are recorded in [ADR 0028](../../docs/decisions/0028-evaluation-labels-split-and-guide.md).

Read it once before the first paper, then use sections 3 to 5 as a reference.

## 1. Ground rules

1. **Label from the paper only.** Use what the PDF says. Never fill a field from your own knowledge, from the journal's website or from a database. One exception (ADR 0028, amendment 1): `suggest-authors` writes the corpus manifest's author names to a separate file `authors_from_manifest_UNVERIFIED.csv`, which you may paste into `fields.csv` only after checking each name against the PDF as printed.
2. **Do not look at model output** for any test paper: not `paper_records`, not `docs/evaluation/extraction-*.md`, not a Streamlit record view. The bulk run (task 2.6) will extract all 45 papers; do not open its results until your labels are built. A label that has seen the model's answer is not an independent answer key.
3. **Only the 30 test papers are labelled.** The 15 development papers were used for prompt work and are never scored.
4. **`unknown` is a real answer.** Write it when the paper does not state the value. Never leave a field out, and never write `n/a`, `none`, `-` or a guess; the validator refuses them.
5. **Page numbers are PDF positions**, counted from 1 on the first page of the file. They are not the page numbers printed by the journal. Your PDF viewer's page counter is the reference (the same numbers as `document_pages.page_number`).
6. **One thing per item.** An item is one title, one author, one organism, one technique, one accession (or range), one finding.
7. **Every item has a quote** (a short passage copied from its page, at most 300 characters). Exception: `authors` items may have an empty quote. The quote proves that your page number is right, so copy it from the page you name. A quote copied from a PDF viewer is fine even if ligatures (fi, fl) or line-end hyphens differ from the stored text.
8. **The quote must contain the whole value** (decision 5 below), for `year`, `techniques`, `data_accessions` and `key_findings`; the validator checks it. For `title`, `authors` and `organisms` it is a guide rule only, because those values are normalised.

## 2. Workflow

You need the database running with the corpus ingested (`python scripts/ingest_corpus.py`) and the PDFs downloaded (`python scripts/download_corpus.py`; they are in `data/raw/corpus/<PMCID>.1.pdf`).

```
python -m lifesciences_platform.documents.labelling template --all
```

This writes `evaluation/papers/labelling/<PMCID>/` for each test paper:

| File | What it is |
|---|---|
| `fields.csv` | Seven rows, one per field, with only the field name filled in. You fill it. |
| `entities.csv` | Header only. You add one row per entity (section 5). |
| `abstract_page.txt` | The stored text of page 1, exactly as the tool will check it. Read-only: do not edit or re-save it. Not committed. |

The template never overwrites a file that exists, so your work is safe if you run it again.

Fill in `fields.csv` and `entities.csv` in any editor or spreadsheet. Save as **CSV UTF-8**; comma, semicolon and tab separators are all read (Excel in some locales saves semicolons), and a byte order mark is fine. Then check as you go:

```
python -m lifesciences_platform.documents.labelling validate
```

It lists every problem as a row number and a code (section 6), never repeating what you typed. When a paper says `ok`, it is done. At the end:

```
python -m lifesciences_platform.documents.labelling build --require-all
```

writes `evaluation/papers/labels.jsonl` and `evaluation/papers/entity_labels.jsonl` and fails unless all 30 papers are valid. Commit the filled CSVs together with the two JSONL files.

**Fields first, entities later (ADR 0028, amendment 1).** Task 2.7 reads only `labels.jsonl`; only task 2.8 reads the entity spans. You can label all 30 `fields.csv` files first and leave `entities.csv` for later:

```
python -m lifesciences_platform.documents.labelling validate --fields-only
python -m lifesciences_platform.documents.labelling build --fields-only --require-all
```

`--fields-only` ignores `entities.csv` completely and writes `labels.jsonl` alone. When the entities are labelled, run the full `build --require-all` once: it writes `entity_labels.jsonl` and leaves `labels.jsonl` unchanged. A fields-only build refuses to run while `entity_labels.jsonl` exists.

**Author names.** The 30 test papers have 256 authors, one row each. To save typing:

```
python -m lifesciences_platform.documents.labelling suggest-authors --all
```

writes `authors_from_manifest_UNVERIFIED.csv` into each paper's folder (it reads only `data/corpus/manifest.json`, no database). The rows are in `fields.csv` layout without a header, with page 1. Paste them into `fields.csv`, then check every name against the PDF: the manifest may use other initials, drop diacritics or order the names differently, and the validator does not check the page of an author row. The file is never read by `validate` or `build`, and it is not committed.

A worked example (one invented paper, marked SYNTHETIC) is in [`example/`](example/): the pages, the filled CSVs and the JSONL the tool wrote from them.

## 3. `fields.csv`

Columns: `field,status,value,page,quote`.

- Each field needs at least one row. For a field with several items, add rows and repeat the field name and `status` (`found`).
- `status` is `found` or `unknown`. An `unknown` field is one row with `value`, `page` and `quote` empty.
- Never mix `found` and `unknown` rows in one field.
- `title` and `year` take one item; `key_findings` at most five.
- A value that is repeated in a field is an error.

```
field,status,value,page,quote
title,found,Genome assembly of ...,1,Genome assembly of ...
authors,found,Ada Example,1,
year,found,2022,1,Published: 12 March 2022
data_accessions,unknown,,,
```

### The five decisions

These were left open by task 2.4 (ADR 0016, "seen while reading"). Claude proposed each answer and Szonja approved them on 2026-12-17.

| # | Question | Decision | Why |
|---|---|---|---|
| 1 | Year: issue year or online year? | **The year of first online publication**: the year of the earliest "Published" / "Published online" / "First published" date on the paper. Not the received or accepted date. If the paper gives no such date, use the year in the journal citation line; if there is no year at all, `unknown`. | It is a dated statement on the page and does not depend on which issue the paper was assigned to. The 2.4 model chose the issue year for one paper (2023) where the corpus listing says 2022. |
| 2 | Accession ranges: expanded or one item? | **One item, exactly as written**, for example `SRR14643399-SRR14643404`. Only the dash character is normalised to `-`. A range written with words ("SRR1 to SRR4") is kept in the paper's words. | Expanding writes accession numbers the paper never prints, which breaks provenance, and a range can run to hundreds of numbers. |
| 3 | Do reused reference accessions count? | **No.** An accession counts only if it identifies data the authors of this paper generated and deposited. Reference genomes, public datasets the paper only analyses or maps to, and accessions cited only as sources do not count. | The question the field answers is "where is this paper's data". Note: ADR 0016's field description says "deposited or reused", so the v1 prompt will list some reused accessions; 2.7 will count those as false positives until the prompt is changed in a later version. |
| 4 | Are comparison species organisms of the paper? | **No.** An organism of the paper is one the study generated or newly measured data on (sequenced, assembled, grown, assayed), or one the title or abstract names as the subject. Species that appear only for comparison (synteny, phylogeny, outgroups, the source of a cloned gene, a reference database) do not count. | A synteny partner is background, not what the paper studied. This applies to the `organisms` field only: entity spans (section 5) mark every mention. |
| 5 | Must a quote support the whole value? | **Yes.** The quote must contain every part of the value. If the support is in two places, make two items or pick the value the single quote can carry. A value such as "Hi-C scaffolding (3D-DNA, Juicebox)" whose quote shows only 3D-DNA is wrong; write `Hi-C scaffolding` with a quote that names it. | 2.4 found that "verified" only means the quote is on the page, not that it supports the value. |

### Field by field

**title.** As printed on the first page, including any subtitle. Line breaks become spaces. Keep the capitalisation as printed. Page: where the title is (normally 1).

**authors.** Every author, in the order printed, one item each. Write the name as printed ("Ada Example", "A. Example" stays "A. Example"; do not expand initials or reorder). Remove affiliation numbers, asterisks, daggers and ORCID marks. Keep diacritics. The quote may be empty. Page: where the author list is (normally 1).

**year.** Four digits (1900 to 2100), by decision 1. The quote must contain the year, for example the "Published:" line.

**organisms.** One item per organism of the paper (decision 4).
- Write the binomial: genus and species, no cultivar, strain or subspecies (`Oryza sativa`, not `Oryza sativa subsp. japonica cv. Nipponbare`). Exception: a designation with no species name is kept as written (`Synechocystis sp. PCC 6803`).
- Expand an abbreviated genus ("A. thaliana") only when the full name appears somewhere in the paper.
- If the paper says only a common name ("rice") and never gives the binomial, write the common name. Do not supply the binomial from your own knowledge.
- Quote: the passage where the organism is first stated as the subject.

**techniques.** One item per named method the paper itself carries out, taken from the abstract, the Methods headings or a Results heading. Usually 3 to 8 items.
- Name the method, not the version or the settings (`Hi-C scaffolding`, not `Hi-C scaffolding with 3D-DNA v180922`).
- A software tool is listed only if the paper names no method for that step. If it says "Hi-C scaffolding was done with 3D-DNA", the technique is `Hi-C scaffolding`.
- Methods only mentioned in the Introduction or Discussion, or carried out in a cited earlier study, are not the paper's techniques.
- The quote must contain the whole value (decision 5).

**data_accessions.** One item per accession or range (decisions 2 and 3). Look in the Data availability statement and in Methods.
- Value: the identifier only, without the database name (`PRJNA000000`, not `BioProject PRJNA000000`). Remove spaces inside the identifier; keep the capitalisation the database uses.
- The DOI of the authors' own deposit in Zenodo, Figshare or Dryad counts, written as the DOI without `https://doi.org/` (`10.5281/zenodo.1234567`).
- `unknown` when the paper gives no accession for its own data: "available on request", "in the supplementary files" and "available from the authors" are all `unknown`.
- Page: the page of the quote, which is often not page 1.

**key_findings.** Up to five sentences that state the paper's main results.
- Value and quote are the same passage, copied from the paper without changes (whitespace aside). Do not paraphrase.
- Prefer sentences from the abstract. If the abstract has none that state a result, use the conclusion.
- A result, not a method or background. If a sentence is longer than 300 characters, copy the complete clause that states the result.
- How task 2.7 scores this field is decided there, not here; labelling it this way keeps both a text match and a by-hand judgement possible.

## 4. When to write `unknown`

Write `unknown` when you looked in the places named above and the paper does not state the value. Do not write it for a value that is stated but unclear: in that case write what the paper says and keep the quote. If you can find the value only by looking outside the paper, it is `unknown`.

## 5. Entity spans (`entities.csv`)

Only the abstract page of each test paper is labelled, and the abstract page is **always PDF page 1** (the word "abstract" is missing from the first four pages of 17 of the 45 papers, so it cannot be searched for). The span is a position in the stored text of page 1, which is what `abstract_page.txt` shows.

**What to mark.** Every mention of a gene, an organism or a technique on page 1: title, abstract, keywords and any body text that starts on the page. Skip the running header and footer, author names and affiliations, the citation, DOI, copyright and licence lines, and reference markers. Mark a mention whatever its role: a comparison species is still an organism span (decision 4 is about the `organisms` field only).

| `entity_type` | Mark | Do not mark |
|---|---|---|
| `gene` | A gene symbol or name, and the protein it encodes, as written (`SYN1`, `OsGLK1`, `PsbS`) | Complexes, families, pathways and generic enzyme names (`photosystem II`, `Rubisco`, `kinase`) |
| `organism` | A species, genus, strain or common name (`Fictus exemplaris`, `A. thaliana`, `rice`) | Adjective forms (`Arabidopsis-based`), kingdoms and generic words (`plants`, `bacteria`) |
| `technique` | A named method (`PacBio HiFi sequencing`, `Hi-C scaffolding`, `RNA-seq`) | General words (`analysis`, `measurements`) |

Unsure whether something counts? Leave it out. A missing span is cheaper than a wrong one.

**Span boundaries.** The shortest complete name: no leading "the", no trailing punctuation. `Arabidopsis thaliana` is one span. Spans must not overlap: if two types overlap, keep the longer, more specific one.

**Columns.** `entity_type,text,which,start,end`.
- `text`: copy the span from `abstract_page.txt`. A line break inside it becomes a space; write the hyphen if the text has one.
- `which`: leave empty if the text occurs once; `all` to mark every occurrence; a number n for only the n-th (counted from 1, from the top of the page). Matches are whole tokens and case matters, so `SYN1` does not match inside `SYN10`.
- `start`, `end`: normally empty; the tool finds them. Give both only when you need a mention the tool cannot find. They count characters from 0, `end` is exclusive, over the stored text exactly as in `abstract_page.txt`, and the slice must equal `text`.
- A page with no entity at all: one row with `entity_type` `none` and nothing else. An empty file is refused, so "forgot" and "none" never look the same.

Offsets count characters (Unicode code points), as Python and PostgreSQL do. Do not edit `abstract_page.txt`: the check runs against the database, not against that file.

## 6. What the validator says

| Code | Meaning |
|---|---|
| `missing_field` | A field has no row. Write one with `unknown` if the paper does not say. |
| `bad_status` | `status` is empty or not `found` / `unknown`. A freshly generated template says this until it is filled. |
| `page_out_of_range` / `bad_page` | `page` is not a whole number from 1 to the number of pages. |
| `quote_not_found` / `quote_not_on_stated_page` | The quote is not on that page (the message names the pages where it is). |
| `missing_quote` / `quote_too_long` | A quote is needed (except for authors) and must be at most 300 characters. |
| `value_not_in_quote` | The quote does not contain the whole value (decision 5). |
| `unknown_with_content` / `mixed_status` | An `unknown` row has a value, or a field has both statuses. |
| `bad_year` / `too_many_items` / `duplicate_item` | Year not four digits; too many items for the field; a repeated value. |
| `placeholder_value` | A value such as `n/a` or `none`; use `unknown`. |
| `model_shaped_column` | The file has a column that looks like model output (for example `verification`). Labels never carry any: start again from a generated template. |
| `text_not_on_page` / `ambiguous_text` / `bad_which` | The entity text is not on page 1; it occurs more than once and needs `which`; `which` is not `all` or a valid number. |
| `offsets_outside_page` / `offsets_do_not_match_text` | `start`/`end` are not inside the page text, or the page text there is not your `text`. |
| `overlapping_spans` / `duplicate_span` | Two spans share characters. |
| `no_rows` | A file with a header and no rows. |

Messages carry row numbers and codes only, so nothing you typed ends up in a terminal log.

## 7. Time

The block budgets about 8 hours for fields and 2 for entity spans. This guide asks for more per paper than the block assumed, because every item needs a quote and you must check Methods and the Data availability statement:

| Part | Per paper | 30 papers |
|---|---|---|
| Fields (about 25 rows: 8 authors, 2 organisms, 6 techniques, 3 accessions, 4 findings, title, year) | about 20 min | about 10 h |
| Entity spans (about 15 rows) | about 4 min | about 2 h |
| Total | about 24 min | **about 12 h** |

These are estimates from counting rows in the synthetic example, not measurements. Time your first two papers; if they take more than 30 minutes each, tell Claude before continuing, because a rule can be relaxed (for example, no quote for `techniques`) before 30 papers are labelled, not after.

## 8. Known limits

- One labeller, no second reader: there is no agreement figure for these labels.
- `techniques` and `key_findings` are judgement calls; exact match will underestimate a correct model on them.
- Organism names drop subspecies and cultivar (a trade-off for exact matching).
- The rules were written from the three development papers and the 2.4 notes, before the test papers were read.
- If a rule changes after labelling started, change `GUIDE_VERSION` in `labelling/columns.py` and this page together; each label line records the version it was made under.
