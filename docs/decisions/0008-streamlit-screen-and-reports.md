# ADR 0008: Streamlit screen and validation reports

- Status: accepted
- Date: 2026-11-27
- Task: 1.5

## Context

A lab manager has to upload a manifest, read the result and give the client a report without using curl. Reports and screen both show text that came from the client (file name, project name, column names, values quoted in messages), which ADR 0006 marked as untrusted. There is no authentication yet.

## Decisions

**The screen talks to the API over HTTP only.** `apps/streamlit_app/` never touches the database or the upload folder, so there is one way in with one set of rules. It finds the API through `API_BASE_URL` (default `http://127.0.0.1:8000`). `api_client.py` does the calls and turns every failure into one `ApiError`; `Home.py` only draws.

**One definition of the contract.** The response models, `SubmissionStatus` and `RequestedAnalysis` moved to `common/schemas.py`, which has no FastAPI or database code. The API, the reports and the screen import it. The old modules re-export the two enums.

**Reports are built from the API's detail response, in the screen's process.** `reporting/validation_report.py` is pure, so a report endpoint can use it later without change. No endpoint is added now.

**CSV is one table; HTML is the full report.** The CSV has one line per issue, each with submission id, file name, hash and rule set version, so it stays traceable when lines are copied. Summary counts are only in the HTML, because a second table in one CSV breaks filtering and import.

**No report for `SUBMITTED`.** A report without issues would look like a clean file. The builder raises, and the screen says the file has not been checked and offers no download.

**`GET /submissions` now returns `project_name`** (amends ADR 0007). People recognise projects, not hashes. The rest of the metadata, including the contact email, stays out of the list. Neither the screen nor the reports show the contact email, since a duplicate upload can open a record someone else sent.

## Handling untrusted text

| Where | Measure |
|---|---|
| HTML report | Jinja autoescape; the template is a file, not strings in code |
| CSV report | Cells starting with `=`, `+`, `-`, `@`, tab, line break or their full-width forms get a leading `'`; all fields quoted |
| Screen tables | The same guard, because Streamlit's table has its own CSV download |
| Screen messages | `st.error`, `st.success` and `st.warning` render Markdown, so they get only fixed text and counts; other text goes through `st.text` |

The server listens on `127.0.0.1` only (Streamlit's default is every interface), usage statistics are off, and the client ignores system proxy settings (`.streamlit/config.toml`, `api_client.py`).

## Trade-offs and known limitations

- Streamlit needs little code but gives little control over layout, and reruns the script on every click. A real client portal would need a web front end.
- Long messages are cut off in the screen's table until hovered or widened; the reports have them in full.
- A guarded CSV value shows the extra `'`.
- Excel set to a European locale may need "import from CSV" to split comma-separated columns.
- The CSV of a validated file with no issues is a header line only; the HTML report records the result.
- The recent list shows the newest 20, with no paging or filtering. Older submissions can only be opened through the API.
- The screen always sends the file as `text/csv`, so the API's content-type check adds nothing for screen uploads. Its extension and content checks still apply.
- A missing form field and a badly formed one can be reported in two rounds, because FastAPI checks presence first.
- The screen has no authentication, like the API. Local use with synthetic data only.
- `AppTest` cannot drive a file uploader, so tests substitute it. A real click-through in a browser is manual.

## Dependencies added

- `jinja2` (runtime): the HTML report, with autoescaping.
- `streamlit` (extra `app`): the screen. It brings pandas and pyarrow, which makes installs slower.
- `httpx` (extra `app`, already a dev dependency): the screen's HTTP client.

## Not decided here

Authentication, more pages, a report endpoint, deployment of the screen.
