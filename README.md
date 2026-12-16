# Life Sciences AI and Workflow Automation Platform

[![CI](https://github.com/Szonja-L/lifesciences-ai-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/Szonja-L/lifesciences-ai-platform/actions/workflows/ci.yml)

Portfolio programme, started November 2026. One platform, three tracks:

- **Track A.** Genomics service-provider workflow: submission intake, validation, QC, pipeline execution, draft report, human approval, audit trail.
- **Track B.** Scientific document intelligence: typed extraction from PDFs with page-level provenance, entity extraction, search, question answering with citations, measured against a hand-labelled set.
- **Track C.** One professional-grade variant QC and annotation pipeline in Snakemake, run in CI, with provenance and a reference comparison.

Developed in discussion with Clementine, who mentors and reviews the document-intelligence work. All data is public or synthetic and labelled as such. Nothing here is clinical decision support.

The full plan and roadmap are in [PROJECT_PLAN.md](PROJECT_PLAN.md). The running state is in [PROGRESS.md](PROGRESS.md). Paste-ready session and task prompts are in [prompts/](prompts/README.md). Decisions are recorded in `docs/decisions/`. Monthly evidence packages live in `docs/evidence/`.

## Status

Release `v0.3` (2026-12-16): the Track C variant QC and annotation pipeline, on top of the Track A submission-intake MVP of `v0.1.1`. The Python package is still version 0.1.1, because this release changed no code. A fresh install of `v0.1` breaks API requests (see [CHANGELOG.md](CHANGELOG.md)); use `v0.1.1` or later. Track B (documents) has its first three building blocks but no extraction, search or answers yet, and there is no `v0.2` tag.

**What works now**

- **Track C, a Snakemake pipeline on public 1000 Genomes genotypes** (GRCh38, chr22:30,000,000-30,500,000, 3,202 samples). It validates the VCF and the sample table, collects `bcftools stats` before and after filtering, filters from a versioned config, predicts consequences with `bcftools csq` against Ensembl release 116, and writes four summary tables, a provenance manifest and a self-contained HTML report. One conda environment per rule.
- **CI runs a committed 282-record, 7-sample extract** through all nine rules and compares 15 output hashes.
- **A reference comparison** of `bcftools csq` against Ensembl VEP REST (release 116) on 10,773 variants, with coverage, agreement per feature, runtime and memory: [docs/evaluation/variant-pipeline.md](docs/evaluation/variant-pipeline.md). It measures agreement between two tools, not correctness. Research and educational use only; nothing here is clinical decision support.
- **Track A, upload a sample manifest (CSV)** through the API or a one-page screen. It is checked against a versioned rule set, stored in PostgreSQL with its SHA-256 hash and issues, and a validation report can be downloaded as CSV or HTML. It runs locally only and has no authentication. Limits: [docs/evaluation/intake-mvp.md](docs/evaluation/intake-mvp.md).
- **Track B so far:** a pinned corpus of 45 open-access papers, an LLM client with a response cache, cost log and monthly budget cap, and page-by-page PDF ingestion. Nothing reads the papers yet.

**How to run the pipeline.** Snakemake and the bioinformatics tools are Linux-only, so on Windows 11 the one supported route is WSL2 ([windows-wsl2.md](pipelines/variant_annotation/windows-wsl2.md), [ADR 0025](docs/decisions/0025-windows-route-wsl2-only.md)). Clone the repository inside Ubuntu, not below `/mnt/c/`; one fixture run took 738 s from `/mnt/c/` and 65 s from a clone in the Linux file system (one run each, on 2026-12-15). With the Snakemake environment active, from the repository root:

```bash
snakemake --snakefile pipelines/variant_annotation/workflow/Snakefile \
  --directory pipelines/variant_annotation --sdm conda --cores 2 \
  --config input_vcf=tests/fixtures/variants/chr22_30300000_30399999.7samples.vcf \
           sample_table=tests/fixtures/variants/7samples_ped_population.txt \
           reference_fasta=tests/fixtures/variants/reference/Homo_sapiens.GRCh38.dna.chromosome.22.fixture.fa.gz \
           reference_gff=tests/fixtures/variants/reference/Homo_sapiens.GRCh38.116.chromosome.22.fixture.gff3
```

Results go below `pipelines/variant_annotation/results/`; open `report/report.html`. The full region needs the downloads described in [pipelines/variant_annotation/README.md](pipelines/variant_annotation/README.md).

**How to run the intake MVP:** [set up](#running-locally), start the [database](#database), the [API](#starting-the-api) and the [screen](#the-screen).

**What is next:** Phase 2 continues at task 2.4 (paper record schema and typed extraction with a page reference for each field), measured against hand labels. `v0.2` is not tagged yet. Running state: [PROGRESS.md](PROGRESS.md). Evidence: [month 1](docs/evidence/month-1.md), [month 3](docs/evidence/month-3.md).

## Running locally

Requirements: Python 3.12 and GNU Make. On Windows, Make was installed with `winget install ezwinports.make --source winget` (open a new terminal afterwards so `make` is on the PATH).

Windows (PowerShell), as run on 2026-11-25:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
make install   # editable install, the screen's packages, ruff, mypy, pytest
make check     # lint, type-check, tests
```

Linux or macOS:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
make install
make check
```

## Database

PostgreSQL 16 runs in Docker (Docker Desktop on Windows). Copy the settings template once and choose your own local password in `.env` (change it in both `POSTGRES_PASSWORD` and `DATABASE_URL`):

```powershell
Copy-Item .env.example .env       # then edit the password in .env
docker compose up -d              # start Postgres (data kept in the `pgdata` volume)
python -m alembic upgrade head    # create or update the tables
python -m alembic current         # shows "0001 (head)" when up to date
```

`DATABASE_URL` must start with `postgresql+psycopg://` and use `127.0.0.1`, not `localhost`: on Windows `localhost` tries IPv6 first, and the container listens on IPv4 only. Stop the database with `docker compose down`; `docker compose down -v` also deletes its data.

The database tests (`pytest -m db`) run inside a rolled-back transaction, so they never change your data. If Postgres is not running they are skipped with a message; set `REQUIRE_DB=1` to make that a failure instead (CI does). After changing a model, create a migration with `python -m alembic revision --autogenerate -m "what changed"`, read it, then apply it. Design choices are in [docs/decisions/0004-database-and-status-column.md](docs/decisions/0004-database-and-status-column.md).

## Starting the API

With `.env` and the database set up (see Database above), start the server from the activated virtual environment:

```powershell
python -m uvicorn lifesciences_platform.api.main:app --reload
```

Open <http://127.0.0.1:8000/health>; it returns `{"status":"ok","version":"0.1.1"}`. Interactive docs are at <http://127.0.0.1:8000/docs>. If port 8000 is taken, add `--port 8011` (or any free port). Settings are described in `.env.example`; `.env` is git-ignored and must never be committed.

## The screen

A one-page Streamlit app for uploading a manifest, reading the result and downloading the validation report. It uses the API, so start the database and the API first (above). Then, in a second terminal, from the repository root with the virtual environment activated:

```powershell
make install                      # once, to get Streamlit
python -m streamlit run apps/streamlit_app/Home.py
```

Open <http://127.0.0.1:8501>. To try it, upload a file from `tests/fixtures/manifests/` with client id `C-001`, any project name and an `@example.org` email.

- If the API is not on port 8000, set `API_BASE_URL` in `.env` (for example `http://127.0.0.1:8011`).
- Start it from the repository root: that is where `.env` and `.streamlit/config.toml` are read. The config keeps the app on this machine only; there is no authentication, so use synthetic or public data.
- Reports can be downloaded as CSV (one line per issue) or HTML (record, counts and issues). A submission whose validation did not complete has no report.
- "Recent submissions" shows the newest 20; pick one to see its result and reports again.

Design: [docs/decisions/0008-streamlit-screen-and-reports.md](docs/decisions/0008-streamlit-screen-and-reports.md).

## Uploading a manifest

`POST /submissions` takes one `.csv` file and four form fields. With the database up and the API running, in PowerShell (use `curl.exe`; plain `curl` is a PowerShell alias for a different command):

```powershell
curl.exe -X POST http://127.0.0.1:8000/submissions `
  -F "file=@tests/fixtures/manifests/valid.csv;type=text/csv" `
  -F "client_id=C-001" `
  -F "project_name=Synthetic exome batch A" `
  -F "requested_analysis=variant_annotation" `
  -F "contact_email=lab-contact@example.org"
```

On Linux or macOS use `curl` and `\` line endings. Keep `;type=text/csv`: curl does not recognise `.csv` and would send a type the API rejects.

The file is validated as part of the upload. A 201 response means it was accepted and recorded, not that it is valid; read `status`:

| `status` | Meaning |
|---|---|
| `VALIDATED` | No errors (there may be warnings) |
| `VALIDATION_FAILED` | At least one error; read the issues |
| `SUBMITTED` | Validation could not be completed; the reason is in the server log |

The response also holds the submission id, filename, SHA-256 hash, size, time and rule set version. The rules are in `src/lifesciences_platform/common/validation/`.

| Response | Meaning |
|---|---|
| 409 `DUPLICATE_FILE` | These exact bytes were already submitted; the response names that submission |
| 413 `FILE_TOO_LARGE` | Over `MAX_UPLOAD_BYTES` (default 5 MB) |
| 415 `UNSUPPORTED_FILE_TYPE` | Not a `.csv` file, or not sent as `text/csv` or `application/vnd.ms-excel` |
| 422 | A file or form field is missing or invalid |
| 503 | The database or the upload folder is unavailable |

Files are stored as `<hash>.csv` in `UPLOAD_DIR`, by default `~/.lifesciences-platform/uploads`. Why: [docs/decisions/0005-upload-storage.md](docs/decisions/0005-upload-storage.md).

## Reading results

```powershell
curl.exe "http://127.0.0.1:8000/submissions?limit=20&offset=0"
curl.exe http://127.0.0.1:8000/submissions/<id>
```

The list is newest first, with `limit` from 1 to 100 (default 20), and returns `items`, `total`, `limit` and `offset`. Each item includes `project_name` but no other metadata. One submission by id adds its metadata and every issue (`severity`, `code`, `message`, `row`, `column`, `rule_set_version`); an unknown id gives 404. All three endpoints are described at <http://127.0.0.1:8000/docs>. Design: [docs/decisions/0007-validation-on-upload-and-read-api.md](docs/decisions/0007-validation-on-upload-and-read-api.md).

## Checks and CI

CI (GitHub Actions, `.github/workflows/ci.yml`) runs `make check` on Ubuntu with Python 3.12 for every push to `main` and every pull request: ruff lint and format check, strict mypy and pytest. A PostgreSQL 16 service container is started first and `alembic upgrade head` is applied, so the database tests run in CI too.

Individual targets: `make lint`, `make typecheck`, `make test`. Tool choices are explained in [docs/decisions/0002-python-tooling.md](docs/decisions/0002-python-tooling.md).
