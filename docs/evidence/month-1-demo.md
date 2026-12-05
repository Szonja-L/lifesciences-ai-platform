# Month 1 demo: 60-second GIF and browser check

One walkthrough covers both: the GIF for evidence package 1 and the browser click-through left open from task 1.5. Do the check first, then reset the data and record.

All commands are PowerShell, run from the repository root. Docker Desktop must be running.

**Done on 2026-12-05 by script**, in headless Microsoft Edge 158 against a temporary database and upload folder, so no local submissions were deleted. The script is not committed. The ticks below are its results. It set the file on the uploader directly (no drag and drop or file dialog) and did not open the CSV in Excel. [month-1.gif](month-1.gif) is assembled from still frames that follow the shot list. The steps stay here for repeating or re-recording by hand.

## Start the three parts

Terminal 1, database:

```powershell
docker compose up -d
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current     # expect: 0001 (head)
```

Terminal 2, API:

```powershell
.\.venv\Scripts\python.exe -m uvicorn lifesciences_platform.api.main:app --port 8011
```

Terminal 3, screen:

```powershell
$env:API_BASE_URL = "http://127.0.0.1:8011"
.\.venv\Scripts\python.exe -m streamlit run apps/streamlit_app/Home.py
```

Check <http://127.0.0.1:8011/health> (expect the version in `pyproject.toml`: `0.1.0` at tag `v0.1`, `0.1.1` at `v0.1.1`), then open <http://127.0.0.1:8501>. Starting is slow on this machine, so have the page fully loaded before recording.

Form values used throughout:

| Field | Value |
|---|---|
| Client id | `C-001` |
| Project name | `Synthetic exome batch A` |
| Requested analysis | `variant_annotation` |
| Contact email | `lab-contact@example.org` |

Files are in `tests\fixtures\manifests\`.

## Step 1: browser check (open item from task 1.5)

Not timed. Tick each line, or write down what differs.

- [x] The real file uploader accepts `invalid_values.csv` (no automated test can drive it).
- [x] The result reads "Validation failed. Errors: 12. Warnings: 1."
- [x] The issues table marks errors red and the warning yellow, with line numbers and columns.
- [x] "Download report (CSV)" saves a file with a header line and 13 issue lines. If Excel puts everything in one column, use "import from CSV".
- [x] "Download report (HTML)" saves a file that opens and shows the verdict, counts and issues.
- [x] `valid.csv` reads "Validated and stored. Errors: 0. Warnings: 0."
- [x] Uploading `valid.csv` again shows the yellow "already submitted" message and the earlier result.
- [x] Under "Recent submissions", choosing the older entry and pressing "Show result and reports" opens it.
- [x] After stopping the API (Ctrl+C in terminal 2) and reloading, the page says the API is not running. Start it again.
- [x] Take a screenshot of the failed result with the issues table and save it as `docs/evidence/month-1-screen.png`.

## Step 2: reset before recording

The same bytes cannot be submitted twice, so remove the submissions made during the check. **This deletes every submission in the local database.** Run it only when no other session is using the database.

```powershell
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "delete from submissions;"'
```

Their issues are deleted with them. Reload the page afterwards; it should say "No submissions yet."

## Step 3: record (ScreenToGif, about 60 seconds)

Before pressing record:

- Reload the page and type the four form values, so no time is spent typing.
- Open an Explorer window on `tests\fixtures\manifests\`, ready to drag files onto the uploader.
- Set the recording region to the page content only. Leave out the address bar, bookmarks, other windows and file dialogs: they can show your user name or private items. This matters most when the HTML report opens, because its address is a local file path.

| Time | Screen | Action | What must be visible |
|---|---|---|---|
| 0-6 s | Empty form | Pause | Title "Submission intake" and the "Not clinical decision support" caption |
| 6-16 s | Form | Drag `invalid_values.csv` onto the uploader, press "Upload and validate" | "Validation failed. Errors: 12. Warnings: 1." |
| 16-28 s | Result | Scroll slowly through the record and the issues table | SHA-256 hash, then codes, line numbers and columns |
| 28-38 s | Report | Press "Download report (HTML)", open the file, scroll once | The report's verdict and issue list |
| 38-50 s | Form | Back on the page, drag `valid.csv`, press "Upload and validate" | "Validated and stored. Errors: 0. Warnings: 0." |
| 50-60 s | Recent submissions | Scroll to the list | Both submissions with their statuses |

Save the recording as `docs/evidence/month-1.gif`. GitHub shows images in a Markdown page only up to about 10 MB, so lower the frame rate (about 10 fps) or the region size if it is larger. Then update the demo line in [month-1.md](month-1.md), which describes how the current recording was made.

## If something fails

| Symptom | Cause and fix |
|---|---|
| `alembic` says it cannot locate a revision | Another branch migrated the shared database. Stop and sort that out before recording; do not delete data to get past it. |
| Port 8011 or 8501 already in use | Pick another with `--port` (API) or `--server.port` (screen), and set `API_BASE_URL` to match. |
| "This exact file was already submitted" on the first upload | Repeat step 2. |
| Database errors (503) | Check `docker compose ps`; `DATABASE_URL` in `.env` must use `127.0.0.1`. |

Stop with Ctrl+C in terminals 2 and 3, then `docker compose stop`.
