# Month 1 evidence: submission-intake MVP (v0.1)

Written 2026-12-04. Covers Phase 0 (setup) and Phase 1 (the first slice of Track A). All data is synthetic. The service checks files and metadata; it is not clinical decision support.

Demo, 60 seconds: [month-1.gif](month-1.gif). Screenshot of a failed submission: [month-1-screen.png](month-1-screen.png). Both were captured on 2026-12-05, after the `v0.1` tag and with unchanged application code, by a script driving the running screen in headless Microsoft Edge. The GIF is assembled from still frames, so it shows no cursor, typing or waiting time. Steps and check results: [month-1-demo.md](month-1-demo.md).

## What was built

- An illustrative Track A discovery spec with persona, process, manifest schema, issue codes and KPIs: [track-a-spec.md](../architecture/track-a-spec.md).
- Five synthetic manifest fixtures with their expected issues written down: [fixtures README](../../tests/fixtures/manifests/README.md).
- An HTTP API with a health check, upload, list and detail endpoints: [api/](../../src/lifesciences_platform/api/).
- Upload rules (file type, size, SHA-256 hash, duplicate refusal) and storage outside the repository: [intake.py](../../src/lifesciences_platform/workflows/intake.py).
- A validation engine with the rule set held as versioned data: [validation/](../../src/lifesciences_platform/common/validation/).
- Validation on upload with stored results: [validate_submission.py](../../src/lifesciences_platform/workflows/validate_submission.py).
- A PostgreSQL data model with constraints and a first migration: [models.py](../../src/lifesciences_platform/workflows/models.py), [migration 0001](../../migrations/versions/0001_create_submissions_and_validation_results.py).
- CSV and HTML validation reports: [validation_report.py](../../src/lifesciences_platform/reporting/validation_report.py).
- A one-page Streamlit screen that uses the API: [Home.py](../../apps/streamlit_app/Home.py).
- Continuous integration with a PostgreSQL service container: [ci.yml](../../.github/workflows/ci.yml).
- Eight decision records: [docs/decisions/](../decisions/).

## What was measured

Local runs were on Windows 11 with Python 3.12.10 and PostgreSQL 16 in Docker. "Full run" means `pytest` with `REQUIRE_DB=1`, so database tests cannot be skipped, run on 2026-12-04 on version 0.1.0, the code committed with this page.

| Measure | Result | Produced by |
|---|---|---|
| Full run | 213 passed, 0 failed, 0 skipped, 1 deprecation warning, 53 s | [tests/](../../tests/), through [Makefile](../../Makefile) |
| Full run by layer | 157 unit, 49 integration, 7 workflow | [tests/](../../tests/) |
| `invalid_values.csv` (12 data rows), upload to report | 13 of 13 expected issues (12 errors, 1 warning) with the expected severity, code, line and column; the unknown-column warning has no line | [test_intake_end_to_end.py](../../tests/workflow/test_intake_end_to_end.py) |
| `valid.csv` | `VALIDATED`, no issues | same test file |
| `missing_columns.csv` | `VALIDATION_FAILED`, 2 of 2 `MISSING_COLUMN` errors | same test file |
| `empty.csv` | `VALIDATION_FAILED`, 1 `EMPTY_FILE` error | same test file |
| `unsupported_type.txt` | refused with 415, no submission and no stored file | same test file |
| Lint and format (2026-12-04, v0.1.0) | ruff: all checks passed, 38 files formatted | [pyproject.toml](../../pyproject.toml), through [Makefile](../../Makefile) |
| Type check (2026-12-04, v0.1.0) | mypy strict: no issues in 38 source files | same |
| CI on commit `9cebbaa` | success | [ci.yml](../../.github/workflows/ci.yml) |
| Semicolon or tab separated copy of `valid.csv` | 8 `MISSING_COLUMN` errors and 1 `UNKNOWN_COLUMN` warning; no message names the separator | re-run on 2026-12-04 with a throwaway script, not committed; first recorded in [intake-mvp.md](../evaluation/intake-mvp.md) |
| Semicolon separated with decimal commas | 1 `MALFORMED_CSV` error | same |
| ASCII-only file saved as Windows-1252 | accepted, no issues | same |
| Browser check of the screen (2026-12-05) | 10 of 10 checklist lines passed | script in headless Microsoft Edge 158, not committed; lines in [month-1-demo.md](month-1-demo.md) |

The fixture results show that the rules behave as written on files made to exercise them. They are not a detection rate on realistic submissions.

Not measured: speed or memory near the size limits, concurrent uploads, test coverage, time saved, and error detection on realistic data.

## What was learned

- Writing the schema, issue codes and expected fixture results before the code gave the engine, the API and the tests one contract.
- Rules that must never break belong in the database: a unique constraint on the file hash cannot be raced the way a check-then-insert can.
- Saving the upload first and the validation results in a second transaction leaves an honest "submitted" state after a crash, never a false "valid".
- Format must be checked before conversion, because Python's number parser accepts `nan` and `1e2`.
- Untrusted input matters on the way out too: client text can become a spreadsheet formula in a CSV or a link in a Markdown message box.
- Tests per layer were not enough to show that a problem keeps its code, line and column from the file to the report; that needed end-to-end tests.
- File bytes are part of the contract: line endings change a hash, so the fixtures are pinned in `.gitattributes`.

## Known limitations

The full list, with how each is known, is in [intake-mvp.md](../evaluation/intake-mvp.md).

- No authentication. Local use with synthetic or public data only.
- Only comma-separated UTF-8 CSV. A semicolon-separated export fails without saying why.
- Files near the limits (5 MB, 1,000 rows, 50 columns) and concurrent uploads are untested.
- A submission whose validation did not complete cannot be validated again.
- Files are stored on local disk, with no retention rule, deletion or virus scanning.
- No report endpoint: reports are built by the screen from the API response.
- The track A process, persona and baseline are illustrative and have not been checked with a real service provider.
- The first upload after starting the API is not reliable on the development machine. Of three observed on 2026-12-05, one succeeded, one showed "The request did not succeed" on the screen with no completed request in the API log, and one returned 503 (database `OperationalError`) after 99 s. The uploads that followed the 503 succeeded. The machine was very slow at the time and the cause is not established.
- The HTML report says "1 warnings".

Not done in month 1:

- No task from the Phase 1 list was cut.
- Nobody has clicked through the screen by hand. The browser check was scripted: it set the file on the uploader directly, so drag and drop and the file dialog were not exercised, and the CSV report was not opened in Excel.
- The mentor conversation (plan section 3) is not yet booked.
- Nothing is deployed.

## Next month

Track B, document intelligence (plan month 2):

- Plan Phase 2 in detail before building.
- Open-access paper corpus with checked licences and a download script.
- Page-level text extraction, then typed extraction with a source page for every field.
- One client for all language-model calls, with response caching, cost logging and a monthly budget cap.
- Hand labels, and field-level precision and recall measured against them.
- Entity extraction compared with a baseline.
- Search and answers with document and page citations.
- Mentor review, evidence package 2 and tag `v0.2`.
