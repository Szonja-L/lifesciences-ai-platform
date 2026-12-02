# Intake MVP: evaluation (Phase 1)

Date: 2026-12-03. Task 1.6. All data is synthetic. The service checks files and metadata against a rule set; it is not clinical decision support.

## What was run

`make check` on Windows 11, Python 3.12.10, PostgreSQL 16 (Docker Compose), with `REQUIRE_DB=1` so database tests cannot be skipped: ruff and mypy clean, **213 tests passed, none skipped**, with one deprecation warning from the FastAPI test client.

To reproduce, start the database (README, "Database"), set `REQUIRE_DB=1`, then:

```
make check
python -m pytest tests/workflow -v
```

## Fixture outcomes

[`tests/workflow/test_intake_end_to_end.py`](../../tests/workflow/test_intake_end_to_end.py) uploads each fixture through the API with the default limits (5 MB, 1,000 rows), reads the submission back and builds both reports from that response. It asserts severity, code, line number and column of every issue. The planted errors are listed row by row in the [fixtures README](../../tests/fixtures/manifests/README.md).

| Fixture | Data rows | Upload response | Issues | Report (CSV and HTML) | Result |
|---|---|---|---|---|---|
| `valid.csv` | 5 | 201 `VALIDATED` | none | CSV header line only; HTML says passed | as expected |
| `missing_columns.csv` | 3 | 201 `VALIDATION_FAILED` | 2 errors: `MISSING_COLUMN` for `assay` and `collection_date` | 2 lines | as expected |
| `invalid_values.csv` | 12 | 201 `VALIDATION_FAILED` | 12 errors (5 `INVALID_VALUE`, 2 `INVALID_TYPE`, 2 `OUT_OF_RANGE`, 1 each of `MISSING_VALUE`, `INCONSISTENT_REFERENCE`, `DUPLICATE_SAMPLE_ID`) and 1 warning (`UNKNOWN_COLUMN`) | 13 lines | as expected |
| `empty.csv` | 0 bytes | 201 `VALIDATION_FAILED` | 1 error: `EMPTY_FILE` | 1 line | as expected |
| `unsupported_type.txt` | not read | 415 `UNSUPPORTED_FILE_TYPE` | none stored | none: no submission and no stored file | as expected |

There is no report endpoint: the report is built from `GET /submissions/{id}` by `reporting/validation_report.py`, as the Streamlit screen does ([ADR 0008](../decisions/0008-streamlit-screen-and-reports.md)).

These tests found no defect in the application. They show that the rules behave as written on files made to exercise them. They do not measure how many errors would be caught in realistic data; that evaluation is planned for Month 5 (Track A spec, section 11).

## Failure catalogue

| What goes wrong | What the client gets | Automated test |
|---|---|---|
| Not a `.csv`, or a wrong content type | 415, nothing created | `test_wrong_type_is_415` |
| File over the size limit | 413 `FILE_TOO_LARGE`, nothing created | `test_oversize_file_is_413` (with a 1 KiB limit) |
| Same bytes uploaded again, one after the other | 409 `DUPLICATE_FILE` with the first submission's id | `test_duplicate_file_is_409_and_points_to_the_first` |
| Unusable file name | `INVALID_FILENAME` (422) | intake rule only: `test_unusable_filenames_are_rejected`; the HTTP response is not tested |
| Missing or invalid form field | 422 naming the field, nothing created | `test_invalid_metadata_is_422_and_names_the_field` |
| Upload folder cannot be written | 503 `STORAGE_UNAVAILABLE`, no row | `test_storage_failure_is_503_and_leaves_no_row` |
| Database unreachable | 503 `DATABASE_UNAVAILABLE`, no connection details | `test_unreachable_database_is_503_without_connection_details` |
| File cannot be read as a manifest (empty, broken CSV, not UTF-8, no rows, too many rows or columns) | `VALIDATION_FAILED` with one file-level issue | `test_validation_engine.py`; `EMPTY_FILE` and the row limit also through the API |
| Validation engine crashes | 201, stays `SUBMITTED`, no issues, no report | `test_engine_crash_leaves_the_submission_submitted`, `test_unfinished_validation_gives_no_report` |
| Saving the results fails | stays `SUBMITTED`, no partial results | `test_failure_while_saving_results_stores_none_of_them` |

## Known limitations

None of these is fixed in Phase 1. "Untested" means the behaviour has not been observed; what is said about it comes from the design.

### Encoding and file format

Only comma-separated UTF-8 is supported, with or without a byte-order mark.

| Input | Outcome | Evidence |
|---|---|---|
| UTF-8 with byte-order mark and CRLF line ends | accepted | automated test |
| UTF-16 | `MALFORMED_CSV`: not valid UTF-8 text | automated test |
| Latin-1 or Windows-1252 with a non-ASCII character | `MALFORMED_CSV`: not valid UTF-8 text | automated test |
| Windows-1252 containing ASCII only | accepted (the bytes are also valid UTF-8) | checked once by script, 2026-12-03 |
| Semicolon or tab as the separator throughout | `VALIDATION_FAILED` with 8 `MISSING_COLUMN` errors and 1 `UNKNOWN_COLUMN` warning; **no message says the separator is wrong** | checked once by script, 2026-12-03 |
| Semicolon separator with decimal commas | `MALFORMED_CSV`: field count differs from the header | checked once by script, 2026-12-03 |

Spreadsheet programs set to a European locale often save with semicolons, so the fifth row is likely to confuse a real client. The content type is only what the client declares ([ADR 0005](../decisions/0005-upload-storage.md)), and the screen always sends `text/csv` ([ADR 0008](../decisions/0008-streamlit-screen-and-reports.md)). Excel files (`.xlsx`) are not accepted.

### Very large files: untested

The limits are 5 MB, 1,000 data rows and 50 columns. Tests show that the limits are enforced, but **nothing has measured time or memory for a file near them**, and no test sends a file of several megabytes through the API.

- The whole file is read into memory ([ADR 0006](../decisions/0006-validation-engine.md)).
- Validation runs inside the upload request ([ADR 0007](../decisions/0007-validation-on-upload-and-read-api.md)).
- Issues are bounded at roughly 10,000 by estimate. Storing, returning, reporting and displaying that many is untested, and the detail response is not paginated.
- The web framework receives and spools the whole request before the size check runs, so the limit does not bound what a client can send. A deployment needs a body-size limit in front of the app (ADR 0005).

### Concurrent uploads: untested

**No test sends two requests at the same time.** The database tests share one connection that is rolled back, so they cannot show this.

- The unique constraint on the content hash is expected to refuse the second of two simultaneous identical uploads (ADR 0005). Only the sequential case is tested.
- Throughput, database connection limits and many different files at once have not been looked at.
- The list uses offset pagination, so it can repeat or skip an item when uploads arrive between two page requests (ADR 0007).

### No authentication

- Anyone who can reach the API can read every submission, including contact emails (ADR 0007).
- The content hash is unique across all clients: a second client with identical bytes gets 409 and learns the other submission's id (ADR 0005).
- The screen has no authentication either; it listens on `127.0.0.1` only (ADR 0008).

This is acceptable only for local use with synthetic data.

### Recovery and records

- A submission left at `SUBMITTED` cannot be validated again, and uploading the same bytes gives 409 (ADR 0007).
- If the process dies between storing the file and storing the results, the submission stays `SUBMITTED` and nothing is logged (ADR 0007, untested).
- If the database commit fails after the file is written, a file without a row remains (ADR 0005, untested).
- The same file cannot be submitted again to correct a form field, and only one zero-byte file can ever be submitted (ADR 0005).
- The validation date is not stored. It is today in UTC, so a client ahead of UTC can have a same-day `collection_date` rejected as being in the future (ADR 0007).
- Files are kept on local disk, with no replication, retention rule, deletion or virus scanning (ADR 0005).
- Changing a rule means changing code, and a new kind of rule needs engine code (ADR 0006).

### Screen and reports (ADR 0008)

- There is no report endpoint, and no report while a submission is `SUBMITTED`.
- The CSV report of a clean file is a header line only; the HTML report records the result.
- CSV cells that a spreadsheet could run as a formula get a visible leading `'`. Excel set to a European locale may need "import from CSV" to split the columns.
- The screen lists the newest 20 submissions without paging or filtering, and cuts off long messages in its table.
- A missing form field and a badly formed one can be reported in two rounds.
- No automated test drives the file uploader or a real browser.

## What Phase 4 will add

Planned in [`prompts/phase-4.md`](../../prompts/phase-4.md), not built. The task list there is provisional.

| Addition | Limitation it addresses |
|---|---|
| Submission state machine and audit-trail table | Phase 1 keeps only the current status and timestamps |
| Exception queue | Submissions stuck at `SUBMITTED` get a staff action (spec section 10) |
| Versioned metadata schema | Metadata is stored without a schema version |
| QC step and background worker running the Snakemake pipeline, with logs and retry | Intake ends at validation; nothing is analysed |
| Draft report, reviewer approval or rejection, final package with provenance | No human approval point after validation |
| Dashboard and app Docker image | One screen only; the app is run by hand |

The Phase 4 task list does **not** include authentication, other encodings or separators, large-file measurements or concurrency tests. Those limitations remain until a task is added for them.
