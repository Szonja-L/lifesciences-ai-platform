# Progress

Claude reads this file first in every session and updates it at the end of every task. Keep it short. History lives in git and CHANGELOG.md, not here.

## Current phase

Phase 2: document intelligence (plan weeks 5-8); Phase 3 (Track C) is finished with task 3.8, tag `v0.3` to be created by Szonja after CI is green on `main`. Task blocks: `prompts/phase-2.md`, expanded 2026-12-04; tasks run in the order of its table, not in id order. Phase 1 closed with tag `v0.1` on 848a6d9 (CI green); patch release `v0.1.1` (2026-12-05) is the one to install. Phase 0 closed with tag `v0.0.1` on 2026-11-25.

## Current task

5.6 Analytical question (variant burden by superpopulation): merged through pull request #15 (3f9ac16, merge commit, 2026-12-17); run ahead of Phase 5 with Szonja's approval for this task only. ADR 0027 accepted. CI on 2e8c3fd (`main` 920bd5c merged in): `check` job 113 s, `pipeline` job 111 s. 5.7 (Track B inside Track A) is not ready: it needs retrieval with citations (2.9 or 2.10), SOP and client-request documents that do not exist yet, and an expanded task block.

2.4 Paper record schema and single-paper extraction: merged through pull request #18 (merge commit, 2026-12-16). `PaperRecord` with explicit `unknown`, page-tagged extraction, evidence check in code (`v1-whitespace`), migrations 0004 and 0005, ADR 0016; 3 development papers, 100/100 items verified, 0.586796 USD. The shared `lifesciences` database is upgraded to 0005 from `main` after the merge. 2.5 Dev/test split, labelling guide and label tooling: merged through pull request #21. Szonja labels the 30 test papers (about 12 hours, `evaluation/papers/GUIDE.md`) before 2.7 and 2.8. Next in Phase 2 is 2.6 (Sonnet).

3.8 Evidence package 3 (Track C): merged through pull request #16 (merge commit, 2026-12-16). Documentation only: `docs/evidence/month-3*.md`, README status section, CHANGELOG `0.3.0`, interview notes; no code, config, fixture, Snakefile or output changed (15 hashes unchanged). Tag `v0.3` is not created: Szonja runs `git tag -a v0.3` and `git push --tags` on `main` after CI is green. CI on `main` at 4ff2f78 (3.7 merged): `check` job 92 s, `pipeline` job 110 s (job start to end, from the GitHub API). `v0.2` was never tagged.

3.7 Reference comparison: merged through pull request #13 (4ff2f78, 2026-12-16). CI on 6869350: `check` job 92 s (lint, type-check and test step 40 s), `pipeline` job 131 s with a warm environment cache (fixture run step 90 s); the 5-minute limit holds. Earlier `pipeline` timings were 102 s warm and 106 s cold; the 3.7 unit tests run in `check`, not in `pipeline`, and the 131 s is one run, so the difference is not explained. 3.6 is merged (pull request #11, cdcd5e1), 3.5 (pull request #8, abbffe4) and 3.4 (pull request #5, a4681fb) too; next Track C task 3.8. Phase 2: 2.1, 2.2 (pull request #12, 0396f23) and 2.3 are merged; next in Phase 2 is 2.4 (Opus). Task 5.5 (document classification) was run ahead of Phase 5 and is merged (pull request #9, ebbceca).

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
| Release 0.1.1: dependency limit, version bump, changelog (tag after green CI) | 2026-12-05 | 4edcbd6 | v0.1.1 |
| `main` (v0.1.1) merged into branches 2.1, 5.1, 5.2; 2.3 by its own session; month 1 CV bullets stored in Job Scout | 2026-12-06 | 572b52f | |
| 3.3 Variant validation, QC statistics, config-driven filtering, per-rule environments, pipeline CI job (ADR 0019), run ahead of Phase 3 planning; merged through pull request #3 (68a905e) on 2026-12-14 | 2026-12-05 | eec3aee | |
| 3.3 handoff applied to the shared files; pull request #4 merged by Claude at Szonja's request (7a546e7) | 2026-12-15 | 204c46d | |
| 3.4 Annotation with `bcftools csq` against Ensembl release 116, reference download with BSD sum and SHA-256 checks, committed reference cut for CI (ADR 0022); merged through pull request #5 (a4681fb) | 2026-12-15 | a57c573 | |
| 2.3 LLMClient: cache, cost log (migration 0002), fail-closed EUR budget, versioned prompts, ADR 0014; live smoke call 0.000063 USD, repeat a cache hit at 0 | 2026-12-15 | e9e2136 | |
| 2.3 merged through pull request #6 (CI green); shared database upgraded to 0002 | 2026-12-15 | d547a79 | |
| 2.1 Paper corpus (45 CC BY papers, pinned manifest, download script), ADR 0012; run ahead of Phase 1 closing; merged through a pull request on 2026-12-15 | 2026-12-03 | 760c3b6 | |
| 3.5 Summary tables, provenance manifest, HTML report (Jinja), `report.yaml` environment, hashes of the new outputs (ADR 0023) | 2026-12-15 | 564d9d4 | |
| 5.5 Document classification: TF-IDF + logistic regression against Claude Haiku 5.5 on the 45 corpus titles, 5x10 stratified cross-validation, confusion matrix, calibration, committed predictions, ADR 0024 (written as 0023, renumbered because 3.5 merged first); run ahead of Phase 5; merged through pull request #9 (ebbceca) | 2026-12-15 | 3fcbc6e | |
| 3.6 Per-rule tests (51 unit cases, 15 workflow tests: each rule alone through Snakemake), Windows note run in a clean Ubuntu 24.04 WSL distro, ADR 0025 (WSL2 only, no container); merged through pull request #11 (cdcd5e1) | 2026-12-15 | 1a4eeab | |
| 2.2 PDF ingestion: PyMuPDF (AGPL, accepted), migration 0003 `documents` and `document_pages`, 45 papers / 727 pages ingested, `docs/evaluation/ingestion.md`, ADR 0015; merged through pull request #12 (0396f23) | 2026-12-15 | 1216cde | |
| 3.7 Reference comparison: cached VEP REST snapshot of 10,773 variants (release 116 before and after), term mapping fixed before any response was read, coverage and agreement per feature, runtime and memory, `docs/evaluation/variant-pipeline.md`, ADR 0026 (with an amendment made before the snapshot); merged through pull request #13 (4ff2f78) | 2026-12-15 | 24d3566 | |
| 2.4 PaperRecord schema with explicit `unknown`, page-tagged extraction, evidence check in code (`v1-whitespace`), migrations 0004 `paper_records` and 0005 (`llm_calls` API error type and message), ADR 0016; 3 development papers, 100/100 items verified, 0.586796 USD; merged through pull request #18 | 2026-12-16 | 55c073a | |
| 3.8 Evidence package 3: `docs/evidence/month-3.md` (built, measured with denominators, learned, limitations), demo steps, LinkedIn and CV bullet drafts, README status, CHANGELOG `0.3.0`; tag `v0.3` created and pushed on 1b8cef2 on 2026-12-16 | 2026-12-16 | 785e92c | v0.3 |
| 5.6 Analytical question: variant burden by superpopulation (protein-altering, annotated and all non-reference sites per sample, chr22 region, 3202 samples), family-level split before any count, cluster bootstrap, ADR 0027; superpopulation explains R^2 0.036 (0.010 to 0.059) of the protein-altering count; no API spend. Run ahead of its phase; merged through pull request #15 (3f9ac16) | 2026-12-15 | 3e44a14 | |
| 2.5 Dev/test split (seed 20261216, 30 test / 15 development, three 2.4 papers forced into development), labelling guide with five decisions, CSV templates and validators for fields and entity spans, `labels.jsonl` and `entity_labels.jsonl` writers, synthetic dry run, ADR 0028; no labels exist yet | 2026-12-17 | c0f3f1e | |
| 2.5 follow-up: `--fields-only` on `validate` and `build` (writes `labels.jsonl` alone, so 2.7 does not wait for entity labels) and `suggest-authors` (UNVERIFIED author names from the corpus manifest, a typing aid); ADR 0028 amendment 1, made before any real label existed; merged through pull request #23 (24804e0) | 2026-12-18 | 17212c8 | |

## Next task

Track C: nothing further planned in Phase 3 (3.8 done). Phase 2: 2.6 Message Batches and bulk extraction (Sonnet; depends on 2.4 only, not on labels). 2.5 is done: `evaluation/papers/split.csv` puts PMC9833042, PMC9883528 and PMC10804481 in the development set (used for 2.4 prompt work, ADR 0016). 2.1 to 2.5 are merged. State of the branches on 2026-12-15, against `main` at 68a905e (not rechecked in 3.8; read again before relying on it; checks are from 2026-12-06, against 4edcbd6):

| Branch (worktree `../lsp-task-*`) | Head | Behind / ahead | Checks after the merge |
|---|---|---|---|
| `task/2.1-corpus` | merged 2026-12-15 | - | CI green on its pull request |
| `task/2.3-llmclient` | merged 2026-12-15 (pull request #6, d547a79) | - | CI green on its pull request |
| `task/5.1-batch` (pull request #1) | c464fd3, pushed | 3 / 4 | ruff, mypy clean; 323 passed locally; CI green |
| `task/5.2-baseline` | e231fd7, pushed | 3 / 5 | ruff, mypy clean; 355 passed locally |
| `task/5.3-kpis` | 5406b30 | 4 / 7 | not rechecked |
| `task/5.4-dashboard` | 5406b30 | 4 / 7 | not rechecked |

- Proposed merge order (Szonja merges, each through a pull request so CI runs, with a merge commit so the recorded hashes stay valid): 3.1 and 3.2 went first, together, through pull request #2; 3.3 went through pull request #3 (merged 2026-12-14); then 2.1, then 5.1 (pull request #1; `.gitattributes` conflict with 3.2: keep both lines), then 2.3 once committed and brought up to date with `main`. Paste each `docs/handoff/*.md` into the shared files, then delete it.
- ADR numbers: 0012 (2.1), 0013 (5.1), 0014 (2.3) on branches; 0015 is 2.2's (on `main`); 0016 is 2.4's (paper schema and evidence check); 0017-0018 reserved for Phase 2 (see `prompts/phase-2.md`); 0019 is 3.3's (on `main`); 0020 and 0021 are on the 5.2 and 5.3 branches; 0022 is 3.4's; 0023 is 3.5's; 0024 is 5.5's (written as 0023, renumbered because 3.5 merged first); 0025 is 3.6's (written as 0024, renumbered because the 5.5 handoff merged first); 0026 is 3.7's; 0027 is 5.6's (written as 0025, renumbered because 3.6 and 3.7 merged first); 0028 is 2.5's (evaluation labels, split and guide); next free: 0029. Two files are numbered 0022: `0022-variant-annotation-tool.md` on `main` and `0022-kpi-dashboard.md` on `task/5.4-dashboard`; renumber the latter before it merges.
- Migrations: 0002 is 2.3's and 0003 is 2.2's (both on `main`); 0004 and 0005 are 2.4's (`paper_records`; `llm_calls.api_error_type` and `api_error_message`); then each task takes the next number from `main`. The 2.4 worktree uses `lifesciences_extract` (at 0005, holds the 3 records and their cost log) and `lifesciences_extract_test` (empty, for tests). A test fails when Alembic has more than one head. The 2.3 worktree uses its own database `lifesciences_llm` (at 0002); the 2.2 worktree uses `lifesciences_docs` (at 0003); the shared `lifesciences` is upgraded only from `main`.
- The 3.1, 3.2 and 3.3 handoff notes are in the shared files and their files are deleted.

## Open questions for Szonja

- 2.5: the labelling guide implies about 12 hours (10 fields + 2 entity spans), more than the 10 the block budgeted, because every item needs a quote and Methods and the Data availability statement must be checked. Time your first two papers; if each takes over 30 minutes, say so before labelling more, because a rule (for example no quote for `techniques`) can be relaxed before 30 papers are done, not after.
- 2.5: guide decisions 1 and 3 do not match the extraction prompt `paper_record/v1` (year "of publication", accessions "deposited or reused"). Until a prompt version aligns them, 2.7 will count reused accessions as false positives and may count an issue year as wrong. Align the prompt in 2.6 or 2.7 (development papers only), or report it as a measured wording gap?
- 2.5: validation of real labels needs the corpus ingested in a database; CI has none, so it only validates the synthetic example. Acceptable?
- 2.5: ADR 0028 is marked accepted, on Szonja's approval of the design and the five answers. Say if it should read proposed.
- 2.7 is waiting for `evaluation/papers/labels.jsonl`. Szonja labels the seven fields of the 30 test papers (`fields.csv`, `evaluation/papers/GUIDE.md`; entities can wait for 2.8), running `template --all` and `suggest-authors --all` first, `validate --fields-only` as she goes and `build --fields-only --require-all` at the end, then commits the 30 `fields.csv` files with `labels.jsonl`. No model output (`paper_records`, `docs/evaluation/extraction-*.md`, the bulk-extraction page) is opened until the build is done (GUIDE rule 2).
- 2.5 follow-up: time the first three papers (minutes each), so the 12-hour estimate above can be replaced by a measured figure.
- 2.5 follow-up: `suggest-authors` names come from the corpus manifest, and the validator does not check the page of an author row. Check each name and its page against the PDF before pasting. If the manifest differs from the printed names often, say so and the suggestions can be dropped.
- 2.5 follow-up: ADR 0028 amendment 1 is written as part of an accepted ADR on Szonja's approval of the design (2026-12-18). Say if it should read proposed.
- 3.8: the tag `v0.3` will not match the package version (`pyproject.toml` still 0.1.1, so `/health` says 0.1.1), because the task allowed no code change. Bump it in a small later task? `v0.2` was never tagged and Phase 2 is unfinished, so `main` at `v0.3` also holds 2.1 to 2.3 and 5.5; the CHANGELOG lists them under a separate heading. Tag `v0.2` when Phase 2 closes, or never?
- 3.8: `docs/evidence/month-3.gif` was built on 2026-12-17 as a slideshow from the real fixture-run outputs, not a screen recording (`month-3-demo.md` says which frames are screenshots and which are rendered); you post the LinkedIn text yourself (`month-3-linkedin.md`; it does not name Clementine because they review Track B, not this pipeline). The two CV bullets in `month-3-cv-bullets.md` are stored in the Job Scout bullet bank as LW-03 and LW-04 with the flag `check` (Snakemake is `touched` there; bcftools, VEP and conda are not in its skills file).
- 3.8: the interview notes for 3.5 to 3.8 sit at the end of `docs/interview-notes.md`, after Phase 0, not under the "Phase 3" heading. Move them?
- The first upload after an API start failed in two of three observations on 2026-12-05 (`docs/evidence/month-1.md`, known limitations). Worth a task to find the cause?
- The HTML report says "1 warnings". Fix in a later task?
- `pyproject.toml` limits `opentelemetry-api` to below 1.46 (2026-12-05): with 1.46.0, FastAPI 0.165 raised `TypeError` on requests and CI failed. Remove the limit once a FastAPI release works with it. Branches need `main` merged in to get the fix. Tag `v0.1` does not have it; `v0.1.1` does.
- LinkedIn post for month 1: Szonja posts it herself (text in `docs/evidence/month-1-linkedin.md`, GIF `month-1.gif`). Not posted as far as this file knows.
- Job Scout records the new tools at `touched` depth, so the two stored CV bullets are flagged for a check before first use. Raise the depth once the service and CI can be explained in an interview.
- Mentor conversation (plan section 3): date not yet booked. Until it happens, corpus topic, document language (English) and sample documents stay provisional. Mentor review 1 (task 2.12) also needs a date.
- API spend so far in Phase 2: 0.000063 USD (2.3 smoke call, `lifesciences_llm`) and 0.586796 USD (2.4, 3 Opus 5.5 calls, `lifesciences_extract`). Task 5.5 (run ahead): 0.007241 EUR on Haiku 5.5, 91 calls, `llm_calls` in the database `lifesciences_cls`. The API key expires about 2027-01-14; create a new one before 2.4.
- 2.4 records: 100 of 100 items verified means the quotes are on their pages, not that values are right. Seen while reading (not measured): some quotes support only part of their value; PMC9833042's year is 2023 in the record (issue) and 2022 in the manifest; accession ranges kept as one item; reused reference accessions and a synteny comparison species included. The 2.5 labelling guide should decide each of these (year = issue or online? expand accession ranges? reused accessions? comparison species?).
- The budget cap is counted per database: `lifesciences_extract` started at 0 spent and does not see spend in other worktree databases. The console limit (10 USD a month) is the real backstop.
- Anthropic console spend limit: 10 USD a month (set by Szonja on 2026-12-15).
- 2.1 corpus: skim the titles in `data/README.md` and swap any paper you could not label confidently (they were selected from titles and listing details, not read). Topic stays provisional until the mentor conversation.
- 5.5 classification: the labels are the two selection topics and the text is the title, so the result is a pipeline check and a ceiling (`docs/evaluation/classification.md`). A reader's label (about 1 to 1.5 hours) plus abstracts from 2.2 would make it informative; that would be a `v2/`.
- 5.6 v2 could recount protein-altering sites with the VEP terms from the 3.7 snapshot as a second consequence model, reported next to csq, never in its place. Worth it?
- ADR 0024 is marked accepted, on Szonja's approval of the design and the merge on 2026-12-15. Say if it should read proposed.
- Phase 2 time: skim the 2.1 corpus titles; about 10 hours of labelling after 2.5; 50 questions after 2.9; judging 100 answers after 2.10.
- `prompts/phase-4.md` gives task 4.1 "ADR 0007", which is taken. Renumber when Phase 4 is planned (next free: 0029).
- A semicolon-separated file fails with `MISSING_COLUMN` errors that never mention the separator (`docs/evaluation/intake-mvp.md`). Worth a future task?
- PROJECT_PLAN.md section 19 (status tracker) is out of date.
- A downloaded VCF whose `provenance.json` was deleted will not run by default (ADR 0023): give it with `--config input_vcf` and the manifest says no record was read. Acceptable, or should a missing record be a warning?
- Ensembl release drift (ADR 0022): settled for 3.7. The snapshot was taken on 2026-12-15 on release 116, read before and after (manifest). If 117 appears later, the committed snapshot and the pins both still describe 116; moving the pipeline to 117 would need a new snapshot, new pins, new `config_version` and hashes.
- ADR 0022 is marked accepted, on Szonja's approval of the design on 2026-12-15. Say if it should read proposed. Task 3.7 added an erratum to it (BCSQ entries are not all per transcript).
- 3.7: ADR 0026 is marked accepted on your approval of the design. Its amendment 1 changed the unit of comparison (csq prints `intron` and `non_coding` with gene and biotype and no transcript) and was written before any VEP request was sent. Say if it should read proposed.
- 3.7 results to decide about: (a) the term mapping is a judgement and three rows carry most of the disagreement (csq `non_coding` against VEP `intron`, and the newer VEP splice terms mapped to `splice_region`). A second mapping could be run as a sensitivity analysis and reported next to the first, never in its place. Want that? (b) Two causes are not established: the two genes without a symbol that only csq annotates (801 features), and the biotypes (`protein_coding_CDS_not_defined`, `TEC`) that csq never writes. Reading csq's source or the GFF3 attributes would answer both; a small task?
- 3.7 and the older text: `PROJECT_PLAN.md` 7.4 says "agreement with Ensembl's published consequences"; the page says VEP REST release 116 and calls the result agreement between two tools, not accuracy. Change the plan's wording?
- The existing WSL distro `Ubuntu` still runs as root. `windows-wsl2.md` was run as a normal user in a throwaway distro (removed afterwards), so the route works for both. Switch this machine to a normal user, or leave it? It would need its own Miniforge.
- Plan 7.1 says Track C is "containerised"; the pipeline uses per-rule conda environments and ADR 0025 says no container route is supported. Change the plan's wording, or schedule a container task later?
- Every earlier WSL timing here (3.3 to 3.5) was taken with the repository on `/mnt/c`: one fixture run took 738 s there and 65 s from a clone in the WSL file system (2026-12-15, one run each, environments built). Task 3.7 ran everything from a clone at `/root/lsp-3.7` in the Ubuntu distro (fixture 12 to 14 s, full region 56 to 59 s, 5 and 3 repeats): move the working copy for pipeline runs into Ubuntu for good?
- Editing the Ubuntu clone from Windows tools (VS Code's WSL extension) was not checked; the note says so.

- PyMuPDF is AGPL-3.0 (accepted by Szonja on 2026-12-15 for this public repository, ADR 0015). The repository has no LICENSE file: decide on one, with the AGPL dependency in mind?
- 2.2 changed the approved design in two places while testing (ADR 0015, "Refusals"): owner-password-only PDFs are refused as encrypted, and a PDF MuPDF had to repair is refused as damaged. Say if you disagree. ADR 0015 is marked accepted; say if it should read proposed.
- The `needs_ocr` threshold (50 non-whitespace characters) has never met a real scanned page: the 45 papers have none (thinnest page 132). Add one scanned sample to the 2.11 tests?
- Uploads (2.11) go straight to MuPDF, a C parser. Run extraction in a separate process and cap the page count there (ADR 0015, consequences).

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
- 3.3 ran on Sonnet 5.5 as the task table says.
- WSL2: environment lsp-variant-snakemake (snakemake-minimal 9.27.2) in /root/miniforge3; rule environments in /root/.snakemake-conda (set with SNAKEMAKE_CONDA_PREFIX, 733 MB on 2026-12-05). Still no conda init and still user root.
- CI on 68a905e: `pipeline` job 92 s, `check` job 75 s.
- CI on 3fcc703 (pull request #8, cold rule environments, new `report` environment included): `pipeline` job 106 s, `check` job 83 s; both green.
- CI on fcbcb4f (pull request #11, rule environments restored from the cache, 33 workflow tests): `pipeline` job 102 s, of which the test step 68 s; `check` job 82 s; both green. No earlier warm run exists to subtract, so what the 15 new tests add is not isolated; the job limit is 300 s.
- 3.4 ran on Opus 5.5: the task table names Opus because the annotation route fixes what task 3.7 can compare.
- 3.4 in WSL2 on 2026-12-15: reference download 67 s (data/raw/reference/ensembl-116, 14 MB); one fixture run 243 s including building the annotate_variants environment.
- 3.5 ran on Sonnet 5.5 as the task table says.
- 3.6 ran on Sonnet 5.5 as the task table says.
- 3.7 ran on Sonnet 5.5 as the task table says.
- 3.8 ran on Sonnet 5.5 as the task table says. Local checks on 2026-12-16 (Windows, worktree `../lsp-task-3.8`): ruff clean, mypy strict no issues in 125 files, pytest 780 passed, 126 skipped (database tests: no `DATABASE_URL` in the worktree; Snakemake tests: WSL only), 303.7 s. CI on pull request #16 (commit 4f4b716): `check` job 127 s (lint, type-check and test step 50 s), `pipeline` job 107 s (fixture run and tests step 71 s); the 5-minute limit holds.

- 3.7 in WSL2 (clone at /root/lsp-3.7 in the existing Ubuntu distro, user root, 2026-12-15): first full-region run 167 s wall (largest process 88,796 kB), then 5 fixture and 3 full-region repeats in `evaluation/variant_pipeline/v1/runtime.tsv`; the VEP fetch took 53 requests in 18 minutes (about 13 s each, the server's time) after a one-request trial. The 15 hashes were checked identical on a fixture run from the branch.
- 3.6 in WSL2 (clean Ubuntu 24.04 distro, normal user, 2026-12-15): Miniforge 126 s, Snakemake environment 298 s, first fixture run including rule environments 827 s, `tests/workflow/test_variant_pipeline.py` 33 passed in 570 s, `tests/unit/test_variant_*.py` 310 passed in 14 s. The 15 new workflow tests take about 115 s on this machine (5 to 16 s each, measured with `--durations`); CI time: next line.
- 3.5 in WSL2 on 2026-12-15: fixture run 256 s including building the new `report` environment; `tests/workflow/test_variant_pipeline.py` 18 passed in 407 s (165 s in an earlier run, the machine is uneven).
- This machine's time zone is UTC+8 (W. Australia Standard Time); provenance times are UTC.
- On 2026-12-05 the first full test run on the merged 2.1 branch had 7 errors in `tests/integration/test_db.py`; they did not recur alone or in a full rerun (391 passed). Cause not established.
- 2.1 ran on Sonnet 5.5 as the block says. Database tests were skipped in that session (no DATABASE_URL in the worktree).
- Corpus PDFs live in `data/raw/corpus/` (git-ignored, about 168 MiB); each checkout fetches its own with `python scripts/download_corpus.py`.
- 2.2 ran on Sonnet 5.5 as the block says. Ingesting the 45 papers took 62 s, a rerun 18 s; `pytest` on the branch: 644 passed, 13 skipped (snakemake, WSL only), baseline 598 passed. Worktree database `lifesciences_docs` (at 0003); the shared `lifesciences` is still at 0002.
- 2.3 ran on Opus 5.5: the block names Opus because every later API call goes through this client, so budget and cache logic must be right.
- 2.4 ran on Opus 5.5: the block names Opus because the schema fixes the label format, the evaluation and the tables for the rest of the phase.
- 2.4 live run (2026-12-16): 3 calls on claude-opus-5-5, effort medium, all end_turn; 31,463 / 29,952 / 50,944 input tokens for 66k / 65k / 114k characters of page-tagged text (about 2.1 characters per token, not 4: estimate input from that); output 1,584-2,715 tokens; no thinking tokens reported. Worst-case reservations 0.57-0.75 EUR per call.
- LLM_EUR_PER_USD set to 0.93 on 2026-12-16 (ECB reference rate 1.0733 USD per EUR on 2026-12-15).
- 2.4 tests ran against an empty database `lifesciences_extract_test` with REQUIRE_DB=1, because the work database holds a real cost log.
- 5.6 ran on Opus 5.5: the task block names Opus because the train/test design and the limits of the claim decide whether the result is honest. Its tests ran against an empty database `lifesciences_va56_test` (REQUIRE_DB=1), dropped after the merge.
- 2.5 ran on Sonnet 5.5 as the block says. Database tests ran against an empty database `lifesciences_labels_test` (migration 0005) with `REQUIRE_DB=1`, as a login role with a one-off password (`lsp_labels_test`); the shared `lifesciences` was not touched. The test database and role are left in place: `DROP DATABASE lifesciences_labels_test; DROP ROLE lsp_labels_test;` when done.
- 2.5 follow-up ran on Sonnet 5.5. Local checks on 2026-12-18 (Windows, worktree `../lsp-task-2.5b`, the main repo's venv with `PYTHONPATH=src`): ruff check and format clean, mypy strict no issues in 172 files, pytest 1008 passed, 189 skipped (database tests: no `DATABASE_URL`; Snakemake tests: WSL only), 180 s; 21 new tests. CI on pull request #23 (commit 17212c8): `check` and `pipeline` both green.
- pip upgrade inside a new venv failed with "access denied" on this machine (antivirus), and two parallel `pip install` runs into one venv collided; one install at a time worked.
- 5.6 in WSL2 on 2026-12-15: region download 3 min 54 s, reference download 1 min 57 s, pipeline to QC 5 min 53 s, annotation of the 3202-sample region 4 min 20 s.
- 5.5 ran on Sonnet 5.5 as the block says. Database tests ran against a separate empty database (`lifesciences_cls_test`): the work database held the real cost log, and task 2.3's tests assume an empty `llm_calls`. CI caught a CRLF/LF hash difference in the corpus manifest that local Windows runs could not show; the code now hashes with LF.
- The Anthropic account was on the free evaluation plan, which does not allow API calls: the first live call got HTTP 400 "credit balance too low" (logged as `failed`, 0 cost) until funds were added.
- Naming Clementine: on 2026-12-05 Szonja confirmed that the README keeps naming them.
- The evidence 1 browser check used Playwright with the installed Edge, in a throwaway environment outside the repository (not a project dependency), against a temporary database that was dropped afterwards.
- WSL2 (Ubuntu 24.04, user root): Miniforge in /root/miniforge3, installed without `conda init`, so call /root/miniforge3/bin/conda. Environment lsp-variant-download holds bcftools 1.25.
- Phase 2 planning ran on Opus 5.5, as `prompts/plan-phase.md` says. Prices checked on the pricing page on 2026-12-04; corpus averages about 16 pages per paper (rough count, 36 of 45 PDFs).
- `gh` is installed (C:\Program Files\GitHub CLI\gh.exe). On 2026-12-15 `gh pr list` failed with a GraphQL EOF and `gh api` (REST) worked.
- `pytest` for 213 tests took 53 s on 2026-12-04 and 105 s on 12-03 (about 3.5 minutes in an earlier run). ruff and mypy without caches add several minutes.
- DATABASE_URL must use `127.0.0.1`, not `localhost`: on this machine `localhost` tries IPv6 first and stalls (container is IPv4-bound).
- Python start-up on this machine is slow (~8 s per command, likely antivirus scanning `.venv`); not a code issue.
- Docker Desktop stopped mid-session on 2026-11-25 and 2026-12-04; if DB tests skip or fail as unreachable, check `docker info` first. On 12-04 `docker desktop restart` could not close the hung app; ending the "Docker Desktop" processes and starting it again worked.
- Fixtures are LF-only via `.gitattributes` (Windows has core.autocrlf=true); upload tests hash them.
- Port 8765 on this machine is used by the Job Scout control server; use `--port 8011` (or 8000) for this API.
- Installing the `app` extra (Streamlit) took over 10 minutes on this machine.
- Environment: venv + pip (uv not installed); GNU Make 4.4.1 installed via winget on 2026-11-25. Open a new terminal before using `make`.
