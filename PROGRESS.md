# Progress

Claude reads this file first in every session and updates it at the end of every task. Keep it short. History lives in git and CHANGELOG.md, not here.

## Current phase

Phase 2: document intelligence (plan weeks 5-8). Task blocks: `prompts/phase-2.md`, expanded 2026-12-04; tasks run in the order of its table, not in id order. Phase 1 closed with tag `v0.1` on 848a6d9 (CI green); patch release `v0.1.1` (2026-12-05) is the one to install. Phase 0 closed with tag `v0.0.1` on 2026-11-25.

## Current task

None in progress. 2.3 is done on `task/2.3-llmclient` (pushed, not merged); Szonja merges it through a pull request.

## Done

| Task | Date | Commit | Tag |
|---|---|---|---|
| Plan, CLAUDE.md, ADR 0001 | 2026-11-13 | 8310bf7 | |
| Prompt kit, PROGRESS.md | 2026-11-13 | c2809ca | |
| 0.1 Python project skeleton, ADR 0002 | 2026-11-25 | 9babe88 | |
| 0.2 FastAPI app, health endpoint, settings, ADR 0003 | 2026-11-25 | ab8cce4 | |
| 0.3 GitHub Actions CI, README badge | 2026-11-25 | 49497cd | |
| 0.4 Track A spec, five manifest fixtures, evaluation/ README | 2026-11-25 | fec1c7d | v0.0.1 |
| 1.1 Postgres (compose), models, Alembic migration 0001, CI service container, ADR 0004 | 2026-11-25 | 90a465e | |
| 1.2 `POST /submissions`, upload storage, ADR 0005 | 2026-11-27 | b1c17c1 | |
| 1.3 Validation engine, rule set v1, ADR 0006 | 2026-11-27 | cec510c | |
| 1.4 Validation on upload, `GET /submissions` and `/{id}`, column cap, ADR 0007 | 2026-11-27 | 1904da8 | |
| 1.5 Streamlit screen, CSV/HTML validation reports, ADR 0008 | 2026-11-27 | e4c7539 | |
| 1.6 End-to-end tests on all fixtures, `docs/evaluation/intake-mvp.md` | 2026-12-03 | d82a6e8 | |
| 1.7 Evidence package 1, version 0.1.0, README setup fix (CI green) | 2026-12-04 | 848a6d9 | v0.1 |
| Phase 2 planning: `prompts/phase-2.md` task blocks 2.2-2.13 | 2026-12-04 | aee1379 | |
| 3.1 Variant dataset (ADR 0009) and workflow engine (ADR 0010), run ahead of Phase 1 | 2026-12-03 | cad5d1e | |
| 3.2 Variant region download, config schema, pipeline layout, fixture VCF (ADR 0011), run ahead of Phase 1 | 2026-12-04 | 0ae664d | |
| Evidence 1 follow-up: scripted browser check (closes the open 1.5 item), screenshot, demo GIF | 2026-12-05 | 48ce828 | |
| Release 0.1.1: dependency limit, version bump, changelog (tag after green CI) | 2026-12-05 | the commit tagged `v0.1.1` | v0.1.1 |
| 2.3 LLMClient: cache, cost log (migration 0002), fail-closed EUR budget, versioned prompts, ADR 0014; live smoke call 0.000063 USD, repeat a cache hit at 0 | 2026-12-15 | (recorded in the next commit) | |

## Next task

2.2 PDF ingestion (Sonnet), once 2.1 and 2.3 are merged. After merging 2.3, run `alembic upgrade head` from `main` to move the shared database to 0002. State of the branches on 2026-12-04, `main` at 848a6d9 (read again before relying on it):

| Branch (worktree `../lsp-task-*`) | Ahead / behind `main` | On GitHub | Uncommitted in its worktree |
|---|---|---|---|
| `task/2.1-corpus` (57035d5) | 2 / 1 | yes | none |
| `task/2.3-llmclient` (done 2026-12-15) | `main` 4edcbd6 merged in; 0 behind then | yes | none |
| `task/5.1-batch` (49aec3b) | 2 / 1 | yes | none |

- Proposed merge order (Szonja merges, each through a pull request so CI runs, with a merge commit so the recorded hashes stay valid): 3.1 and 3.2 went first, together, through pull request #2; then 2.1, then 5.1 (pull request #1; `.gitattributes` conflict with 3.2: keep both lines), then 2.3 once committed and brought up to date with `main`. Paste each `docs/handoff/*.md` into the shared files, then delete it.
- ADR numbers: 0009-0013 used on branches; 0014-0018 reserved for Phase 2 (see `prompts/phase-2.md`); other sessions start at 0019.
- Migrations: 2.3 owns 0002, 2.2 takes 0003, then each task takes the next number from `main`. The 2.3 worktree uses its own database `lifesciences_llm` (at 0002); the shared `lifesciences` is at 0001 and is upgraded only from `main`.
- The 3.1 and 3.2 handoff notes are already in the shared files. `docs/handoff/3.2.md` stays until task 3.3 (Sonnet) has read it.

## Open questions for Szonja

- The first upload after an API start failed in two of three observations on 2026-12-05 (`docs/evidence/month-1.md`, known limitations). Worth a task to find the cause?
- The HTML report says "1 warnings". Fix in a later task?
- `pyproject.toml` limits `opentelemetry-api` to below 1.46 (2026-12-05): with 1.46.0, FastAPI 0.165 raised `TypeError` on requests and CI failed. Remove the limit once a FastAPI release works with it. Branches need `main` merged in to get the fix. Tag `v0.1` does not have it; `v0.1.1` does.
- Evidence 1 drafts: finish the CV bullets in the Job Scout workspace; read the LinkedIn post before posting it.
- Mentor conversation (plan section 3): date not yet booked. Until it happens, corpus topic, document language (English) and sample documents stay provisional. Mentor review 1 (task 2.12) also needs a date.
- API spend so far in Phase 2: 0.000063 USD (one 2.3 smoke call, `llm_calls` in `lifesciences_llm`). The API key expires about 2027-01-14; create a new one before 2.4.
- The cost log stores a failed call's error class and HTTP status only, so a billing refusal ("credit balance too low") looks the same as a malformed request. Also store the API's error type and message (Anthropic's text, not document text)? Small change for 2.4 or 2.6.
- Spend limit in the Anthropic console: set one under Settings → Limits if not done yet.
- Phase 2 time: skim the 2.1 corpus titles; about 10 hours of labelling after 2.5; 50 questions after 2.9; judging 100 answers after 2.10.
- `prompts/phase-3.md` calls the Track C records "ADR 0005" and "ADR 0006"; they are 0009 and 0010. `prompts/phase-4.md` gives task 4.1 "ADR 0007", which is taken. Renumber when those phases are planned (next free: 0019).
- A semicolon-separated file fails with `MISSING_COLUMN` errors that never mention the separator (`docs/evaluation/intake-mvp.md`). Worth a future task?
- PROJECT_PLAN.md section 19 (status tracker) is out of date.
- ADR 0009 and 0010 are "proposed": accept them, or say what to change.
- Should one run with `--verify-parent-md5` (streams the 425 MB chr22 file, saves nothing) be recorded before Phase 3 closes? It has not been run.
- WSL runs as root by default. Create a normal user before 3.3 installs more there?

## Blockers

None.

## Usage notes

Default model Sonnet 5.5. Record here when a task needed Opus 5.5 and why.

- 0.1 ran on Opus 5.5: task block names Opus because it sets the conventions every later task follows.
- 0.2 ran on Sonnet 5.5 as the block says.
- 0.3 ran on Sonnet 5.5 as the block says.
- 0.4 ran on Opus 5.5: the block names Opus because the whole of Track A rests on this spec.
- 1.1 ran on Opus 5.5: the block names Opus because the data model persists for the whole programme.
- 1.2 ran on Sonnet 5.5 as the block says.
- 1.3 ran on Sonnet 5.5 as the block says.
- 1.4 ran on Sonnet 5.5 as the block says.
- 1.5 ran on Sonnet 5.5 as the block says.
- 1.6 ran on Sonnet 5.5 as the block says.
- 1.7 ran on Sonnet 5.5 as the block says.
- 3.1 ran on Opus 5.5: the block names Opus because the dataset and engine choices fix the shape of Track C.
- 3.2 ran on Sonnet 5.5 as the task table says.
- 2.3 ran on Opus 5.5: the block names Opus because every later API call goes through this client, so budget and cache logic must be right.
- The Anthropic account was on the free evaluation plan, which does not allow API calls: the first live call got HTTP 400 "credit balance too low" (logged as `failed`, 0 cost) until funds were added.
- Naming Clementine: on 2026-12-05 Szonja confirmed that the README keeps naming them.
- The evidence 1 browser check used Playwright with the installed Edge, in a throwaway environment outside the repository (not a project dependency), against a temporary database that was dropped afterwards.
- WSL2 (Ubuntu 24.04, user root): Miniforge in /root/miniforge3, installed without `conda init`, so call /root/miniforge3/bin/conda. Environment lsp-variant-download holds bcftools 1.25.
- Phase 2 planning ran on Opus 5.5, as `prompts/plan-phase.md` says. Prices checked on the pricing page on 2026-12-04; corpus averages about 16 pages per paper (rough count, 36 of 45 PDFs).
- `gh` is not installed; CI status can be read from GitHub's public API.
- `pytest` for 213 tests took 53 s on 2026-12-04 and 105 s on 12-03 (about 3.5 minutes in an earlier run). ruff and mypy without caches add several minutes.
- DATABASE_URL must use `127.0.0.1`, not `localhost`: on this machine `localhost` tries IPv6 first and stalls (container is IPv4-bound).
- Python start-up on this machine is slow (~8 s per command, likely antivirus scanning `.venv`); not a code issue.
- Docker Desktop stopped mid-session on 2026-11-25 and 2026-12-04; if DB tests skip or fail as unreachable, check `docker info` first. On 12-04 `docker desktop restart` could not close the hung app; ending the "Docker Desktop" processes and starting it again worked.
- Fixtures are LF-only via `.gitattributes` (Windows has core.autocrlf=true); upload tests hash them.
- Port 8765 on this machine is used by the Job Scout control server; use `--port 8011` (or 8000) for this API.
- Installing the `app` extra (Streamlit) took over 10 minutes on this machine.
- Environment: venv + pip (uv not installed); GNU Make 4.4.1 installed via winget on 2026-11-25. Open a new terminal before using `make`.
