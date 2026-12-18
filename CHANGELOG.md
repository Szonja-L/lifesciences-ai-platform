# Changelog

All notable changes to this project are recorded here. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow semantic versioning.

## [Unreleased]

### Added

- Track B evaluation labels: seeded 30/15 dev/test split of the corpus (`evaluation/papers/split.csv`), labelling guide with the five decisions from ADR 0016, CSV templates and validators for field labels and entity spans, `labels.jsonl` and `entity_labels.jsonl` writers and a synthetic dry run (task 2.5, ADR 0028).
- Variant burden analysis: protein-altering, annotated and all non-reference sites per sample in the 1000 Genomes chr22 region, superpopulation mean against overall mean on held-out families, with committed split, counts and results rebuilt by `python -m lifesciences_platform.analysis.variant_burden` (task 5.6, ADR 0027). No new dependency.
- Paper record extraction: `PaperRecord` schema (title, authors, year, organisms, techniques, data accessions, key findings; explicit `unknown`, page and verbatim quote per value), page-tagged document text from `document_pages`, prompt `paper_record/v1`, evidence check in code that marks quotes not found on their stated page `unverified`, `paper_records` table (migration 0004), `scripts/extract_papers.py` (at most 3 named papers) and `docs/evaluation/extraction-dev-sample.md`; `llm_calls` now keeps Anthropic's error type and message for failed calls (migration 0005); ADR 0016 (task 2.4).
- Label tooling: `validate --fields-only` and `build --fields-only` (check `fields.csv` alone, write `labels.jsonl` alone, byte for byte the line a full build writes) and `suggest-authors` (writes the corpus manifest's author names to an UNVERIFIED file for pasting after a check); ADR 0028 amendment 1 (task 2.5 follow-up).

## [0.3.0] - 2026-12-16

Track C, the variant QC and annotation pipeline (Phase 3, tag `v0.3`, evidence package 3). Tag `v0.2` was never created: Phase 2 (Track B) is not finished, so the work from Phase 2 and task 5.5 that was merged to `main` before this tag is listed separately below. The package version in `pyproject.toml` is still 0.1.1; this release changes no code, so `/health` still reports 0.1.1.

### Added

- Track C pipeline rules: VCF and sample table validation, `bcftools stats` before and after filtering, config-driven filtering (config schema 2), one conda environment per rule, a CI job that runs the fixture and compares output hashes, and ADR 0019 (task 3.3). No new dependency in `pyproject.toml`.
- Track C annotation: rule `annotate_variants` runs `bcftools csq` against Ensembl release 116 (config schema 3), `download_reference.py` fetches and checks the chr22 FASTA and GFF3, a committed reference cut lets CI annotate offline, and ADR 0022 records why csq and not VEP REST (task 3.4). No new dependency in `pyproject.toml`.
- Track C reporting: rules `summary_tables`, `provenance_manifest` and `html_report` write four TSV tables, a provenance manifest (tool versions, parameters, input hashes, accession and retrieval time, or an explicit "no download record") and a self-contained HTML report with a research notice; `tool_versions` and the report's version block are left out of the output hashes; ADR 0023 (task 3.5). New conda file `workflow/envs/report.yaml` with `jinja2`; nothing new in `pyproject.toml`.
- Track C tests per rule (task 3.6): every script's command line is tested with a missing and an empty file for each input; each of the nine rules runs alone through Snakemake from only its declared inputs and must reproduce its committed hashes; empty-input failures are tested with real bcftools, including the two `bcftools stats` rules that have no script. `pipelines/variant_annotation/windows-wsl2.md` is the one Windows route, run step by step in a new Ubuntu 24.04 WSL distribution; ADR 0025 records that WSL2 is the only supported route (no container). An empty config file now gets a one-line error.
- Track C reference comparison (task 3.7): `vep_snapshot.py` takes a cached, resumable snapshot of Ensembl VEP REST for the 10,773 filtered non-structural variants of the full region (54 requests, 1.7 MB, release 116 before and after, only CHROM, POS, REF and ALT sent); `consequence_mapping.py` fixes the VEP-to-csq term mapping before any response was read; `compare_consequences.py` reports coverage, agreement per feature and a breakdown of disagreements; `measure_runtime.py` times whole runs and samples memory; results in `evaluation/variant_pipeline/v1/`, write-up in `docs/evaluation/variant-pipeline.md`, ADR 0026. No new dependency, no change to the config, the fixture or any rule output (the 15 hashes are unchanged).

### Also merged in this period (Phase 2 and task 5.5, not part of the Track C evidence)

- Track B paper corpus: 45 CC BY 4.0 articles (23 photosynthesis, 22 plant genomics) pinned by SHA-256 in `data/corpus/manifest.json`, with licences checked against the publisher's XML, PMC metadata and Crossref; `scripts/download_corpus.py` and `scripts/build_corpus_manifest.py`; `data/README.md` with attribution; offline tests; ADR 0012 (task 2.1).
- LLMClient over the official Claude SDK (`anthropic>=2.16,<3`) with response cache, per-call cost log (migration 0002: `llm_calls`, `llm_cache`), fail-closed monthly EUR budget cap and versioned prompt files; ADR 0014 (task 2.3). New settings in `.env.example`: `ANTHROPIC_API_KEY`, `LLM_MONTHLY_BUDGET_EUR`, `LLM_EUR_PER_USD`, `LLM_DEFAULT_MODEL`, `LLM_COMPARISON_MODEL`, `LLM_MAX_TOKENS`, `LLM_EFFORT`.
- Track B PDF ingestion (task 2.2): PyMuPDF text per page into `documents` and `document_pages` (migration 0003), refusals with a stored reason (not a PDF, encrypted, damaged, unreadable page, too large), `needs_ocr` flag and `unsupported` status for scanned files, idempotent on SHA-256; `scripts/ingest_corpus.py` checks each file against the manifest first; 45 papers, 727 pages measured in `docs/evaluation/ingestion.md`; a test that Alembic has one head; ADR 0015 (PyMuPDF is AGPL-3.0, accepted).
- Document classification evaluation: TF-IDF + logistic regression baseline against an LLM arm (Haiku 5.5, prompt `doc_topic@v1`) on the corpus titles, with stratified repeated cross-validation, confusion matrix, calibration, committed predictions and a report rebuilt from them; `scikit-learn` added to the `dev` extra (task 5.5, ADR 0024).

### Changed

- Final wording of the month 1 CV bullets noted next to the drafts; branch state updated in PROGRESS.md.

## [0.1.1] - 2026-12-05

Fixes a fresh install of the intake MVP (tag `v0.1.1`). Also contains the work merged to `main` since `v0.1`.

### Added

- ADR 0009 (Track C dataset: 1000 Genomes high-coverage GRCh38, chr22 region) and ADR 0010 (Snakemake, run through WSL2 on Windows), each with dated official sources (task 3.1).
- Track C input step: `pipelines/variant_annotation/` with a validated YAML config, a download script that extracts a chr22 region of the 1000 Genomes panel by tabix index and writes a provenance record, a 282-record public-genotype fixture VCF, and ADR 0011 (task 3.2). New dev dependencies: pyyaml, types-pyyaml.

### Changed

- `prompts/phase-2.md` expanded into task blocks 2.2-2.13 with run order, migration and ADR numbering rules, per-task API spend ceilings and the changes from the plan (Phase 2 planning).
- Month 1 evidence completed with a demo GIF and screenshot from a scripted browser check of the screen; two observed limitations added.

### Fixed

- API requests failing with `TypeError` on a fresh install, and CI red on `main`: `opentelemetry-api` (a FastAPI dependency) is limited to below 1.46 until FastAPI works with it. Tag `v0.1` does not include this limit.

## [0.1.0] - 2026-12-04

Submission-intake MVP (Phase 1, tag `v0.1`).

### Added

- PostgreSQL 16 via `docker-compose.yml`; SQLAlchemy 2 models `Submission` and `ValidationResult` with named constraints (status check, unique content hash); `common/db.py`; Alembic with migration 0001; DB tests (rolled back, skipped when unreachable, required in CI via a Postgres service container); ADR 0004 (task 1.1).
- `POST /submissions`: CSV upload with metadata, type and size checks, SHA-256 hash, duplicate refusal (409), files stored outside the repository (`UPLOAD_DIR`); settings `MAX_UPLOAD_BYTES`, `UPLOAD_DIR`; ADR 0005 (task 1.2).
- Manifest validation engine (`common/validation/`): rule set `v1` as data, `validate_manifest` returning typed issues with stable codes, row and column; spec clarified for cases it did not cover; not yet called by the API; ADR 0006 (task 1.3).
- Validation on upload (`VALIDATED` / `VALIDATION_FAILED`, issues stored with rule set version, `SUBMITTED` kept if validation cannot complete); `GET /submissions` (paginated) and `GET /submissions/{id}`; setting `MAX_MANIFEST_ROWS`; 50-column header limit (`TOO_MANY_COLUMNS`); ADR 0007 (task 1.4).
- Streamlit screen (`apps/streamlit_app/`): upload, result, recent submissions and CSV/HTML validation reports; `project_name` added to submission summaries; shared response models in `common/schemas.py`; setting `API_BASE_URL`; ADR 0008 (task 1.5).
- End-to-end tests taking all five manifest fixtures from upload to report (`tests/workflow/`) and `docs/evaluation/intake-mvp.md` with outcomes, failure catalogue and known limitations (task 1.6).
- Month 1 evidence package (`docs/evidence/`), README status section, package version 0.1.0 (task 1.7).

### Fixed

- README: the "Starting the API" step no longer repeats the `.env` copy, which overwrote the database password set earlier (task 1.7).

## [0.0.1] - 2026-11-25

Tooling, CI, health endpoint and Track A spec (Phase 0, tag `v0.0.1`).

### Added

- Python 3.12 project skeleton: `pyproject.toml` (hatchling build, `src` layout), package `lifesciences_platform` with `common` subpackage, smoke test.
- Tooling: ruff (lint and format), mypy (strict, two relaxations), pytest; `Makefile` targets `install`, `lint`, `typecheck`, `test`, `check`.
- ADR 0002: Python tooling.
- FastAPI app (`lifesciences_platform.api.main`) with `GET /health`, typed `Settings` (pydantic-settings, secrets as `SecretStr`), `.env.example`, unit and integration tests, ADR 0003, README start instructions (task 0.2).
- GitHub Actions CI (`.github/workflows/ci.yml`): `make check` (ruff, strict mypy, pytest) on Ubuntu, Python 3.12, pip cache, for pushes to `main` and pull requests; README badge (task 0.3).
- Track A discovery spec (`docs/architecture/track-a-spec.md`, illustrative): persona, process, manifest schema v1, file rules, issue codes, KPIs, simulated baseline; five synthetic manifest fixtures with expected issues; `evaluation/README.md`; `.gitattributes` keeping fixtures LF (task 0.4).
