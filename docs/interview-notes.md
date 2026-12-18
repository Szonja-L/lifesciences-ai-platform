# Interview notes

One block per task, appended by Claude at the end of each session (prompts/session-end.md step 5) and edited by Szonja. Format: task id and title, what was built, why this design, one trade-off, one thing that would break if done differently, one likely interviewer question with a two-sentence answer. Week 26 CV bullets and the LinkedIn write-up are drafted from this file.

## Phase 3

### 3.4 Variant annotation with bcftools csq (2026-12-15)

- Built: a Snakemake rule that runs `bcftools csq` against Ensembl release 116, a download script that checks Ensembl's BSD sums and pinned SHA-256 values, and a 420 KB cut of the reference so CI annotates the fixture offline (263 of 277 records get a consequence).
- Why: VEP REST cannot be pinned to a release and would make the task 3.7 comparison with Ensembl's consequences circular; csq is an independent tool on the same gene models, runs offline and gives identical bytes on a rerun.
- Trade-off: csq predicts transcript consequences only, so no SIFT, PolyPhen, regulatory or intergenic terms; task 3.7 must count those as a coverage gap, not as disagreement.
- Would break otherwise: Ensembl's FASTA is plain gzip, which htslib cannot index, and Ensembl calls the chromosome `22` where the VCF says `chr22`; without decompressing and `--unify-chr-names` csq finds no sequence.
- Interviewer question: "How do you know your small CI reference gives the same answers as the real one?" The cut keeps the chromosome's real length and every overlapping gene whole, with the rest set to N, and csq's output on the fixture was byte-identical with both. A test also checks the coordinates and genes of the committed cut.

### 3.3 Validation, QC and filtering in Snakemake (2026-12-05)

- Built: five Snakemake jobs with a conda environment per rule that validate a VCF and its sample table, run bcftools stats before and after, and filter from a versioned config; CI runs them on a 282-record fixture and compares output hashes.
- Why: a dry run never executes a rule, so CI does the real run; own checks give line numbers and enforce what later steps need, and bcftools parses the file a second time.
- Trade-off: frequency filtering is supported but off, because the panel was already quality filtered and a 1% cut would drop 79% of the region's sequence variants; that is a research choice, not QC.
- Would break otherwise: selecting FILTER=PASS, the usual habit, removes every record, because the released column is "."; a filter run that leaves nothing now fails loudly.
- Interviewer question: "How do you know the pipeline is reproducible?" Two runs must give identical content hashes and match committed ones; compressed bytes, version lines and paths are excluded, and only the main tools are version-pinned, so the environment is not locked completely.

### 3.2 Region download, config schema and fixture (2026-12-04)

- Built: a script that pulls 10,789 records of chr22 out of a 425 MB file by its tabix index, verifies what can be verified and writes a provenance record; a Pydantic-validated YAML config; a 282-record, 7-sample fixture.
- Why: the region (30.0-30.5 Mb) has 13 coding genes and no segmental duplication, and the fixture keeps a trio, all five superpopulations and structural variants so later filters have something to act on.
- Trade-off: the provider's MD5 covers the whole file, so a slice cannot be checked against it; the record says `parent_md5_verified: false` and instead pins the manifest, the verified index, the file size and the record count.
- Would break otherwise: the README says records were filtered to FILTER=PASS before phasing, but the released FILTER column is `.`, so a pipeline that kept only PASS would silently produce nothing.
- Interviewer question: "How do you know you downloaded the right data if you only took a slice?" I cannot prove the bytes match the published MD5 without reading the whole file, so the provenance states that, and a flag does the full stream when needed. Two runs on the same machine gave identical hashes.

### 3.1 Variant dataset and workflow engine (2026-12-03)

- Built: two ADRs. 0009 compares 1000 Genomes, GIAB HG001 and Arabidopsis 1001 Genomes from the providers' own files and terms; 0010 picks Snakemake and a WSL2 route on Windows. Every fact has a URL and date; gaps are marked unverified.
- Why: the 1000 Genomes high-coverage GRCh38 panel is open, has tabix indexes so one region can be pulled without a bulk download, and has a sample table that matches the VCF one to one, which gives the metadata validation step something real to check.
- Trade-off: the files sit in a `working/` folder, not `release/`, and include structural variants; the MD5 in the provenance manifest and an SV filter handle that, at the cost of extra config.
- Would break otherwise: Arabidopsis 1001 Genomes asks users not to redistribute the data during its waiting period, so a fixture cut from it could not safely be committed; and with no tabix index every CI run would start with an 18 GB download.
- Interviewer question: "Why not Nextflow, which most genomics teams use?" Both engines need WSL on Windows and both need Linux-only Bioconda tools, so the platform gave no reason to switch. Snakemake keeps the whole repository in one language and one test setup, and I can explain Nextflow's model because I compared them.

## Phase 2

### 2.4 Paper record schema and evidence check (2026-12-16)

- Built: a Pydantic record in which every field is `found` with items (value, PDF page, verbatim quote) or an explicit `unknown`, filled by one Opus call on page-tagged text and checked in code: a quote that is not on its stated page, after collapsing whitespace, marks the item `unverified`.
- Why: citations cannot be combined with structured outputs, and the model must not grade itself, so provenance is checked deterministically against the stored page text.
- Trade-off: the match is strict (no Unicode or hyphen normalisation), so some correct quotes can fail; a diagnostic counts how many would pass a looser rule without changing the verdict.
- Would break otherwise: correcting the page when the quote turns up elsewhere would hide the model's mistakes and make the verified rate meaningless.
- Interviewer question: "100 % verified - so the extraction is perfect?" No: verified only means the quote really is on that page; some quotes supported only part of their value. Accuracy is measured separately against hand labels on 30 test papers the prompt never saw.

### 2.2 PDF ingestion with page provenance (2026-12-15)

- Built: every corpus PDF stored as a `documents` row plus one `document_pages` row per page (PyMuPDF text, 727 pages from 45 papers), keyed by SHA-256 so a rerun changes nothing; refusals keep a stored reason; ADR 0015.
- Why: later answers must cite "document, page", so the page is the unit of storage, and page numbers are the position in the PDF file, not the journal's printed label.
- Trade-off: text is kept exactly as extracted (ligatures, no normalisation) so "CO₂" stays "CO₂"; the price is that keyword search must normalise at query time.
- Would break otherwise: a truncated PDF is silently "repaired" by MuPDF into blank pages that look scanned; without the `is_repaired` check it would be stored as a scanned document with a wrong reason.
- Interviewer question: "How do you handle scanned PDFs?" I flag pages with almost no text and mark a mostly-scanned document unsupported instead of guessing; OCR is out of scope, and the 50-character threshold has only been tested on synthetic pages, which I say openly.

### 2.3 LLMClient (2026-12-15)

- Built: one entry point for every Claude call, with a content-hash response cache, a per-call cost log in Postgres (migration 0002), a monthly EUR cap that fails closed, versioned prompt files and an explicit outcome for every `stop_reason`; ADR 0014. First live call: 383 input and 50 output tokens on Haiku 5.5, 0.000063 USD; the repeat came from the cache at 0.
- Why: later tasks spend real money in bulk, so budget, provenance and caching must not depend on each caller remembering them.
- Trade-off: before each call the budget reserves a worst-case cost (UTF-8 bytes plus `max_tokens`), about 3-4 times a real call, so the cap is reached early rather than late.
- Would break otherwise: with the SDK's `messages.parse()`, a refusal or truncation raises before the usage is read, so billed calls would be missing from the cost log; the client uses `create()` with the same schema and validates afterwards.
- Interviewer question: "Why an advisory lock around the budget check?" Two processes could each see room under the cap and both spend it. The transaction-scoped Postgres lock makes check-and-reserve atomic across processes on one database.

### Phase 2 planning (2026-12-04)

- Built: twelve task blocks for document intelligence, ordered by dependency, with numbering rules for migrations and ADRs, a spend ceiling per API task and the points where the work waits on my own labelling and judging.
- Why: five branches were developed in parallel, so the plan fixes who owns which migration and ADR number before any merge, and checks model prices and PDF token costs against the current documentation rather than the original plan.
- Trade-off: the corpus is split into 15 development and 30 test papers, so fewer papers are measured, in exchange for prompts that are never tuned on the papers that score them.
- Would break otherwise: asking the API for citations and a structured schema in one request returns a 400, so extraction checks its page evidence in code and native citations are kept for question answering.
- Interviewer question: "How did you keep LLM costs under control?" Every call goes through one client that refuses to run without a monthly cap and logs tokens and cost per call, and each task has a ceiling estimated from measured page counts. The cache makes re-runs free, and bulk runs use the Batch API at half price.

### 2.1 Paper corpus (2026-12-03)

- Built: a hand-edited list of PMC ids that a script turns into a pinned manifest of 45 CC BY papers (licence, DOI, SHA-256), plus a download script that verifies every file.
- Why: a licence counts only when the publisher's XML, PMC's metadata and the DOI registry do not disagree, and every bibliographic field comes from a source, so nothing is assumed or typed from memory.
- Trade-off: strict rules reject a whole build if one paper is unclear, in exchange for a corpus that never changes without a visible edit.
- Would break otherwise: reading any licence tag in the XML would let a reused figure's CC BY block stand in for the article's own licence.
- Interviewer question: "Why commit checksums instead of the PDFs?" The repository stays small and redistributes nothing, while the SHA-256 proves that my evaluation numbers refer to exactly these files. If a file changes upstream the download fails, and accepting the new version is a deliberate, reviewable rebuild.

## Phase 1

### 1.7 follow-up: dependency break and release 0.1.1 (2026-12-05)

- Built: a temporary ceiling on `opentelemetry-api`, which FastAPI installs, and release `v0.1.1` so the tagged version works from a fresh install.
- Why: 1.46.0 came out after `v0.1` and broke every API request in my tests; CI, which installs the newest allowed versions, turned red on a commit that changed only documentation.
- Trade-off: version ranges without a lock file show upstream breaks early, but the same commit can pass one day and fail the next.
- Would break otherwise: moving the `v0.1` tag to include the fix would silently change what anyone who already fetched it believes they have, so the fix got a new tag.
- Interviewer question: "CI broke and you had changed no code. What did you do?" I compared installed versions with a fresh resolution, reproduced the failure by adding only the new release on top (39 tests failed with `TypeError`), limited that one package, and released a patch version with a note to remove the limit.

### 1.7 Evidence package 1, version 0.1.0 (2026-12-04)

- Built: release notes for `v0.1`, a current README, a month 1 evidence page where every number links to the test or tool behind it, demo steps, LinkedIn and CV drafts, version 0.1.0.
- Why: evidence written while the work is fresh and tied to a run can be defended later; numbers recalled at week 25 cannot.
- Trade-off: only measured numbers are quoted, so there is no figure for speed, coverage or time saved, which a reader might expect.
- Would break otherwise: tagging without raising the package version would have shipped a `v0.1` whose `/health` still answered `0.0.1`.
- Interviewer question: "What does your 13 out of 13 result prove?" That the rules behave as written on a file built to exercise them, from upload to report. It is not a detection rate on realistic submissions, which I have not measured yet.

### 1.6 End-to-end tests and failure catalogue (2026-12-03)

- Built: all five fixtures tested from upload through the API to the CSV and HTML reports, and an evaluation document with outcomes, failure cases and known limitations.
- Why: each layer already had tests, but nothing showed that a planted error keeps its code, line and column from the file through the database to the report.
- Trade-off: the tests run each in a rolled-back transaction, which is fast and leaves local data alone, but cannot show anything about concurrent uploads, so those are listed as untested.
- Would break otherwise: reusing the shared 1 KiB test upload limit would have refused the largest fixture, so these tests use the real default limits.
- Interviewer question: "What does your MVP not handle?" Concurrency and large files are unmeasured, there is no authentication, and a semicolon-separated export fails without saying the separator is the problem. I wrote each one down with how I know it: tested, checked once, or untested.

### 1.5 Streamlit screen and validation report (2026-11-27)

- Built: a one-page screen over the HTTP API (upload, result, recent list), CSV and HTML validation reports, response models shared by API, screen and reports, ADR 0008.
- Why: the screen uses the same API as any client, so there is one set of rules, and the report builder is pure, so it is tested without a server and can move behind an endpoint later.
- Trade-off: Streamlit gave a usable screen with little code, but it controls the layout and its uploader cannot be driven by its own test tool.
- Would break otherwise: client text written straight into a CSV or a Markdown message box could run as a spreadsheet formula or render as a link.
- Interviewer question: "How did you handle untrusted input on the output side?" HTML is autoescaped, spreadsheet cells that look like formulas are prefixed with a quote, and the screen never passes client text to Markdown. A submission whose validation did not complete gets no report, because an empty one would look clean.

### 1.4 Persist results and read endpoints (2026-11-27)

- Built: validation on upload with stored issues and rule set version, a paginated list and a detail endpoint, a 50-column input limit, ADR 0007.
- Why: the upload commits as `SUBMITTED` first and the results go in a second transaction, so a crash leaves an honest state and never partial results or a false "valid".
- Trade-off: validation runs inside the request, which needs no queue or worker, but a submission stuck at `SUBMITTED` cannot yet be re-run.
- Would break otherwise: with one transaction, an engine crash would roll the submission away, and the client's upload would leave no trace for staff to follow up.
- Interviewer question: "Why return 201 when validation crashed?" The submission was accepted and stored, so a 5xx would invite a retry that is refused as a duplicate. The status in the body says it is not validated, and the log names the submission without quoting client data.

### 1.3 Validation engine (2026-11-27)

- Built: rule set `v1` as data, a pure `validate_manifest` that returns typed issues with stable codes, row and column, tests on all five fixtures, ADR 0006.
- Why: what is valid (rules) is separate from how to check (engine), and the validation date is passed in, so the same file and rule version always give the same result.
- Trade-off: rules are Python dataclasses rather than YAML, so mypy checks them and no loader is needed, but a rule change is a code change.
- Would break otherwise: converting before checking the format would accept `nan` or `1e2` as a DNA concentration, because Python's number parser allows them.
- Interviewer question: "How do you handle a malformed file?" File-level faults return one clear issue and stop, while header and cell faults are all collected so the client can fix everything in one pass. A file that cannot be opened raises instead, so a system fault is never blamed on the client's data.

### 1.2 File upload endpoint (2026-11-27)

- Built: `POST /submissions` with extension, content-type and size checks, SHA-256 hashing, hash-named storage outside the repository, a `SUBMITTED` row, clear 4xx/503 errors, ADR 0005.
- Why: intake rules are plain Python that raises typed errors and the route only maps them to HTTP, so the rules are testable without a server and reusable by another front end.
- Trade-off: files go to local disk, which is simple to run and inspect but ties the service to one machine until storage moves to an object store.
- Would break otherwise: checking "does this hash exist?" before inserting lets two simultaneous uploads both pass; relying on the unique constraint at flush time cannot.
- Interviewer question: "How do you keep the database and the file system consistent?" I flush the row, write the file with an atomic rename, then commit, so a failed write rolls the row back. The worst case is a stray file named by its own hash, which does no harm.

### 1.1 PostgreSQL, data models, first migration (2026-11-25)

- Built: Postgres 16 in Docker Compose, typed SQLAlchemy 2 models for submissions and validation results, Alembic migration 0001, database tests that roll back, a Postgres service container in CI, ADR 0004.
- Why: the database enforces the rules that must never break (unique file hash, allowed status, valid row numbers), so a bug in API code cannot store a duplicate upload or an unknown state.
- Trade-off: status is a VARCHAR with a named check constraint instead of a native Postgres ENUM; each new phase widens it with a small migration, in exchange for changes that are plain SQL and reversible.
- Would break otherwise: without the constraint naming convention, Postgres invents constraint names and a later migration that widens the status check could not reliably find the constraint to drop.
- Interviewer question: "How do you know your migrations match your models?" A test runs `alembic check` against the migrated database, which fails if a model changed without a migration. CI sets REQUIRE_DB=1 so that test cannot be silently skipped.

## Phase 0

### 0.4 Track A discovery spec and manifest fixtures (2026-11-25)

- Built: an illustrative requirements spec for a sequencing-service intake workflow (persona, process, manifest schema v1, 14 stable issue codes, KPIs, simulated baseline) and five synthetic fixtures whose expected issues are written down row by row.
- Why: the spec answers "what is a valid manifest" before any code exists, so the Phase 1 validator, upload endpoint and tests all build against one written contract instead of against each other.
- Trade-off: a small 9-column schema exercises every issue code but is simpler than a real provider's manifest; I kept it small and labelled the whole process as an unvalidated hypothesis.
- Would break otherwise: without `.gitattributes`, Windows checks the fixtures out with CRLF and CI with LF, so the same file would hash differently and duplicate-upload tests would pass on one machine and fail on the other.
- Interviewer question: "How do you claim business value without a real client?" I define a simulated manual baseline with every assumption stated and shown at a low and a high value, and label it simulated wherever it appears. I report measured detection rates on planted errors, never invented savings.

### 0.3 Continuous integration (2026-11-25)

- Built: one GitHub Actions workflow that installs the package and runs `make check` (ruff, strict mypy, pytest) on Ubuntu with Python 3.12, for pushes to `main` and every pull request, plus a README badge.
- Why: the workflow calls the same Makefile target I run locally, so a green local check and a green CI run mean the same thing, and the CI file stays about 30 lines.
- Trade-off: one combined step gives a less granular view than three separate steps, in exchange for no drift between local and CI commands.
- Would break otherwise: if CI listed the tool commands itself, adding a check to the Makefile (say a Snakemake dry run) would pass locally but never run in CI.
- Interviewer question: "How do you keep CI cheap and safe?" Read-only token permissions, no secrets, pip cache keyed on `pyproject.toml`, a 15-minute timeout and cancellation of superseded runs. Nothing in CI can publish or deploy.

### 0.2 FastAPI app, health endpoint, settings (2026-11-25)

- Built: a FastAPI app with `GET /health` (status + package version), a typed `Settings` class read from environment variables, `.env.example`, 11 new tests, ADR 0003.
- Why: configuration is validated once at start-up and secrets are `SecretStr`, so a bad `LOG_LEVEL` fails immediately and a key or database password never appears in a log line.
- Trade-off: the API sits inside the installed package instead of the root `api/` folder drawn in the plan, in exchange for it being imported, type-checked and tested like all other code.
- Would break otherwise: if empty values in `.env.example` were not treated as unset, copying the file would crash start-up on the empty budget number.
- Interviewer question: "Why a `create_app()` factory?" Tests and later routers each get a fresh app with no shared state, while uvicorn still gets the module-level `app` it needs.

### 0.1 Python project skeleton (2026-11-25)

- Built: installable Python 3.12 package in a `src` layout, ruff + strict mypy + pytest, one `Makefile` whose `make check` runs all three, ADR 0002.
- Why: the same five commands run on Windows and in CI, so "works on my machine" and "works in CI" mean the same thing.
- Trade-off: `src` layout forces an install before tests run (`pip install -e`), in exchange for tests importing the real installed package.
- Would break otherwise: with a flat layout, tests could pass by importing local files that never make it into the built package, and the bug only shows up on deployment.
- Interviewer question: "Why strict mypy on a portfolio project?" Strict mode stops untyped data, including parsed CSVs and LLM output later, from silently spreading as `Any`. I relaxed only the two checks that clash with FastAPI and Pydantic decorators and base classes, and wrote down why in an ADR.

### 3.5 Summary tables, HTML report, provenance manifest (2026-12-15)

- Built: three Snakemake rules writing four TSV tables, `provenance/manifest.json` and a self-contained Jinja HTML report with a research notice, one new conda file, ADR 0023, 37 unit tests and five pipeline tests.
- Why: the manifest says "no download record" for the CI fixture instead of copying the config's accession, so it never claims a provenance the file does not have; it also refuses a download record whose VCF content hash differs from the input's.
- Trade-off: `tool_versions` in the manifest and a marked block in the report are left out of the hash comparison, because library versions float within their pins; a tool upgrade is still caught through the VCFs and statistics.
- Would break otherwise: hashing the tool versions would make the identical-rerun test fail between a cached and a fresh CI environment, while hashing nothing from the manifest would let a changed config pass unnoticed.
- Interviewer question: "How do you know a rerun is really identical?" Content hashes of decompressed outputs, taken after removing only what depends on the machine, are compared with a committed file in CI; the removed parts are named in the ADR and recorded separately.

### 5.5 Document classification (2026-12-15)

- Built: a fixed-protocol comparison of TF-IDF + logistic regression with a zero-shot Claude Haiku on 45 paper titles, with every number rebuilt from committed prediction files.
- Why: "does a cheap baseline suffice?" needs both arms on the same papers, the same counting rules and the spread shown, not one lucky split.
- Result: Haiku 45/45 and the baseline 0.93 on average when the titles are as selected; with the ten search phrases deleted, 38/45 against 0.77 and no difference the data supports. The labels come from the search terms, so this is a pipeline check and a ceiling, not evidence about understanding plant science.
- Trade-off: nothing is tuned, so there is no held-out set to need, but the baseline is under-confident (probabilities near 0.5) and I report that instead of calibrating it away.
- Would break otherwise: fitting the vectoriser on all 45 titles before splitting leaks IDF weights across folds; it is fitted inside each training fold, and a test checks that train and test titles never overlap.
- Interviewer question: "Why not call the LLM better?" 45 papers, one run, overlapping intervals and, under masking, 9 papers one way and 6 the other; the LLM's run-to-run spread was not measured, so I can say what happened, not what generalises.
- Interviewer question: "Why not compare the LLM's confidence with the baseline's?" Claude gives no token probabilities, so its confidence is a stated number, not a probability.
- A bug CI found: hashing the corpus manifest gave different values on Windows (CRLF) and Linux (LF), so the check passed locally and failed in CI; the hash now reads CRLF as LF.

### 3.6 Per-rule tests and the Windows route (2026-12-15)

- Built: tests that run each of the nine Snakemake rules alone from only its declared inputs and compare its outputs with the committed hashes, missing and empty input cases for every script, real-bcftools failure tests, `windows-wsl2.md` run in a throwaway Ubuntu distribution, ADR 0025.
- Why: the full-run hash test cannot say which rule is wrong or whether a rule needs a file it never declared; staging only the declared inputs and running `--allowed-rules` makes both visible, and the `qc_stats` rules, which are one shell line, get their only test this way.
- Trade-off: the table `RULE_FILES` repeats each rule's inputs and outputs from the Snakefile, in exchange for a plain test; a test checks that the outputs cover all 15 hashed files, but a changed input list must still be edited by hand.
- Would break otherwise: if the note had been written from the machine that already had everything installed, a missing step (for example the environment variables living only in my shell) would only show on someone else's computer; the clean distribution found none, because the steps were run from the note's own code blocks.
- Interviewer question: "Why not just containerise it?" On Windows, Docker Desktop itself runs on WSL2, so a container adds a file nobody tests in CI without helping anyone who cannot use WSL; I recorded it as not supported and what would reopen it.

### 3.7 Reference comparison with Ensembl VEP (2026-12-15)

- Built: a cached, resumable VEP REST snapshot of 10,773 variants (54 requests, only CHROM, POS, REF, ALT sent), a term mapping written and committed before any response was read, a comparison that counts agreement per feature with every denominator, a runtime and memory script, and an evaluation page.
- Why: two tools on one Ensembl release is a fair comparison, but only if the rules are fixed first; otherwise the mapping drifts towards whatever makes the number look good.
- Result: 9,364 of 9,365 transcript features agree where both tools report one, but csq `non_coding` against VEP `intron` splits 4,163 gene-level features, and 801 features only csq reports sit in two genes without a symbol. The 82.2% overall figure is mostly a statement about vocabulary, not about gene models.
- Trade-off: the unit changed after I saw csq's own output (it prints `intron` and `non_coding` without a transcript id); I recorded that as an amendment before any VEP request was sent, instead of quietly changing the rules after seeing agreement figures.
- Would break otherwise: comparing per transcript only would have dropped 14,746 gene-level features from the denominator without saying so, and "100% agreement" would have been the headline.
- Interviewer question: "Does 82% agreement mean csq is 82% right?" No: both tools could share one wrong gene model, the mapping is my judgement, and the window is 500 kb of one chromosome; it says how often two tools give the same label under one stated mapping.
- Interviewer question: "Why did memory not grow with the input?" It was about 89 MB in the largest process for 282 and for 10,789 records; the tools stream, and the largest process is probably Snakemake itself, which I did not check.

### 3.8 Evidence package 3, Track C (2026-12-16)

- Built: the month 3 evidence page, demo steps, a LinkedIn draft and two CV bullet drafts, a README status section for the pipeline, and a 0.3.0 changelog heading; no code, config, fixture or output changed, so the 15 hashes are untouched.
- Why: every figure on the page is copied from a file a script wrote (`tables.md`, `summary.json`, `runtime.tsv`, the CI run) and carries its denominator, so a reader can check it and I cannot drift from the data by remembering it.
- Trade-off: `v0.3` is tagged on a `main` that also holds unfinished Phase 2 work and `v0.2` was never created; I kept the Track C claims separate in the changelog and the page instead of waiting, at the cost of a tag that does not match the package version (0.1.1).
- Would break otherwise: the first full run of the comparison session took 167 s and is not in `runtime.tsv`; written from memory it would have become the headline runtime instead of the 56 to 59 s range of the three recorded runs.
- Interviewer question: "You report 100% and 71% agreement for the same tools; which is it?" Both, for different units: 9,364 of 9,365 for transcript features and 10,464 of 14,746 for gene-and-biotype features, where most of the gap is two words (`non_coding`, `intron`) for the same position; neither says either tool is right.

### 5.6 Analytical question, variant burden by superpopulation (2026-12-17)

- Built: a held-out test of how much of the per-sample protein-altering variant count (bcftools csq) superpopulation explains, in 3202 public 1000 Genomes samples, against the overall mean.
- Why: "do groups differ?" is easy to overstate; R^2 on unseen families with an interval says how much, and the overall mean is the honest baseline.
- Result: R^2 0.036 (0.010 to 0.059) for protein-altering sites, against 0.21 for any annotated site; real but small, and nothing about health or individuals.
- Trade-off: training means are held fixed in the bootstrap, so the interval shows test-sampling spread only; with 390 to 719 training samples per group I accepted that and said so.
- Would break otherwise: a split by sample would put parents and children on both sides and leak shared variants; the split is by family, made from metadata before any count, and a test fails if a family is on both sides.
- Interviewer question: "Why keep the all-sites result you computed under the earlier brief?" It was defined before I saw it and run once; dropping it after seeing it would be a selection, so it is reported and labelled.

### 2.5 Dev/test split and label tooling (2026-12-17)

- Built: a seeded split of 45 papers (30 test, 15 development, three forced), a labelling guide, CSV templates, and validators that turn hand labels into JSONL in the same shape as the model's record.
- Why: a headline accuracy only means something if the answer key is independent of the model, checked by code, and made under written rules. The guide settles five questions the first model run raised (which year, ranges, reused accessions, comparison species, what a quote must support) before any test paper is read.
- Trade-off: the labels reuse `PaperRecord`, so comparison needs no translation; the price is that two guide rules disagree with the v1 prompt wording, which I report as a measured wording gap rather than bending the labels.
- Would break otherwise: ordering the split with Python's `random` could change with a Python version; ordering by `sha256(seed:pmcid)` can be redone by hand. Typed character offsets would be wrong all the time; the tool finds them from the text and only checks typed ones.
- Q: Why force three papers into development? A: Their records were seen during prompt work, so scoring on them would reward tuning. Forcing keeps the topic counts but shrinks the random draw (12 of 45 instead of 15) and removes the longest paper from test; the README says so.

### 2.5 follow-up: fields-only labels build (2026-12-18)

- Built: a `--fields-only` mode for the label build, so the field labels that task 2.7 needs exist without the entity spans that only task 2.8 needs, and a command that writes the corpus manifest's author names to a separate unverified file.
- Why: the answer key had a hard dependency between two files, so about half the labelling work blocked a task that never reads it. The change was made before any real label existed, so no result could have influenced it.
- Trade-off: a fields-only build breaks the rule that both files cover the same papers. It refuses to run while `entity_labels.jsonl` exists, and a test checks that its output is byte for byte what a full build writes.
- Would break otherwise: writing the suggested names straight into `fields.csv` would turn an unchecked listing into a label, and a wrong page on an author row passes the validator.
- Q: How do you keep a human answer key independent of the models you score? A: The labeller never sees model output, the labelling code imports no model or cost-log module (a test enforces it), and a typing aid is a separate file that only becomes a label when the person pastes it after checking.
