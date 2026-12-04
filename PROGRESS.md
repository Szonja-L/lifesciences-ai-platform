# Progress

Claude reads this file first in every session and updates it at the end of every task. Keep it short. History lives in git and CHANGELOG.md, not here.

## Current phase

Phase 2: document intelligence (plan weeks 5-8). Task blocks: `prompts/phase-2.md`, not yet expanded. Phase 1 closes with tag `v0.1` on the task 1.7 commit, created only after its CI run is green. Phase 0 closed with tag `v0.0.1` on 2026-11-25.

## Current task

Phase 2 planning session (`prompts/plan-phase.md`, Opus 5.5). Not started. It needs tag `v0.1` on `main`.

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
| 1.7 Evidence package 1, version 0.1.0, README setup fix | 2026-12-04 | not yet recorded | v0.1 |
| 3.1 Variant dataset (ADR 0009) and workflow engine (ADR 0010), run ahead of Phase 1 | 2026-12-03 | cad5d1e | |
| 3.2 Variant region download, config schema, pipeline layout, fixture VCF (ADR 0011), run ahead of Phase 1 | 2026-12-04 | 0ae664d | |

## Next task

Phase 2 planning session, after `v0.1` exists. Before expanding `prompts/phase-2.md`, check the later-phase branches. State on 2026-12-04, with `main` at 9cebbaa (each branch falls one further behind after the 1.7 commit). Other sessions may have moved on since.

| Branch (worktree `../lsp-task-*`) | Ahead / behind `main` | On GitHub | Uncommitted in its worktree |
|---|---|---|---|
| `task/2.1-corpus` (57035d5) | 2 / 0 | yes | none |
| `task/2.3-llmclient` (e4c7539) | 0 / 3 | no | 5 modified; new migration 0002, `common/llm/`, 6 test files |
| `task/5.1-batch` (49aec3b) | 2 / 0 | yes | none |

- Tasks 3.1 and 3.2 are no longer in this table: `task/3.2-download` holds both and was brought up to date with `main` at 848a6d9 (`v0.1`) for one pull request. Next Phase 3 task: 3.3 (Sonnet), notes in `docs/handoff/3.2.md`.
- `task/5.1-batch` has open pull request #1.
- Merge none of them before `v0.1` is on `main`.
- Branches hold their notes for the shared files in `docs/handoff/`.
- ADR numbers 0009 to 0011 come with 3.1 and 3.2; 0012 (2.1) and 0013 (5.1) are committed on their branches.
- The 2.1 handoff note says `prompts/phase-2.md` calls the LLMClient record "ADR 0004", which is taken.
- All worktrees can reach the same local database; if migration 0002 is applied there, `alembic` on `main` will fail.

## Open questions for Szonja

- Evidence 1: browser click-through and screenshot (open since 1.5) and the GIF, steps in `docs/evidence/month-1-demo.md`; then remove "pending" in `month-1.md`.
- README and the plan publicly name Clementine as mentor and reviewer; no agreement on naming them is recorded. Keep as is?
- Mentor conversation (plan section 3): date not yet booked.
- `prompts/phase-4.md` gives task 4.1 "ADR 0007", which is taken: renumber when Phase 4 is planned.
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
- WSL2 (Ubuntu 24.04, user root): Miniforge in /root/miniforge3, installed without `conda init`, so call /root/miniforge3/bin/conda. Environment lsp-variant-download holds bcftools 1.25.
- `gh` is not installed; CI status can be read from GitHub's public API.
- `pytest` for 213 tests took 53 s on 2026-12-04 and 105 s on 12-03 (about 3.5 minutes in an earlier run). ruff and mypy without caches add several minutes.
- DATABASE_URL must use `127.0.0.1`, not `localhost`: on this machine `localhost` tries IPv6 first and stalls (container is IPv4-bound).
- Python start-up on this machine is slow (~8 s per command, likely antivirus scanning `.venv`); not a code issue.
- Docker Desktop stopped mid-session on 2026-11-25 and 2026-12-04; if DB tests skip or fail as unreachable, check `docker info` first. On 12-04 `docker desktop restart` could not close the hung app; ending the "Docker Desktop" processes and starting it again worked.
- Fixtures are LF-only via `.gitattributes` (Windows has core.autocrlf=true); upload tests hash them.
- Port 8765 on this machine is used by the Job Scout control server; use `--port 8011` (or 8000) for this API.
- Installing the `app` extra (Streamlit) took over 10 minutes on this machine.
- Environment: venv + pip (uv not installed); GNU Make 4.4.1 installed via winget on 2026-11-25. Open a new terminal before using `make`.
