# KPIs of the automated intake workflow (synthetic batch v1)

Date: 2026-12-06. Task 5.3. Design: [ADR 0021](../decisions/0021-kpi-measurement.md). Committed results: [`evaluation/kpis/v1/`](../../evaluation/kpis/README.md).

> **Read this first.**
> - The batch is [synthetic](../../evaluation/batches/README.md), and its mix of mistakes is assumed. Every figure here describes that batch only.
> - Every comparison is with a **simulated baseline**: a model of manual checking built from [stated assumptions](baseline.md#assumptions), not a measurement. No lab was timed. **No saving has been observed.**
> - Rule recall is **not a blind first result**. Task 5.1 compared validator output with the labels once (2026-12-03: no differences, no generator change afterwards; [handoff](../handoff/5.1.md)).
> - The generator and the validator were written from the same specification by the same author ([ADR 0013](../decisions/0013-synthetic-batch-ground-truth.md)). High rule recall on planted rule mistakes is close to a conformance test. It says nothing about the mistakes real clients make.

## Results

Every KPI in [spec section 11](../architecture/track-a-spec.md).

<!-- generated: kpi table -->
| KPI (spec section 11) | Definition used | Result | Basis |
|---|---|---|---|
| Validation pass rate | Submissions ending `VALIDATED` (no error issue; warnings allowed) over all submissions | 51.0% (102 of 200) | measured |
| Planted errors caught | Labels in `labels.csv` matched by an issue with the same file, row, column and code, over all those labels (warnings included) | rule recall 100.0% (294 of 294) | measured |
| Mistakes rule set v1 cannot catch | Labels in `uncatchable_labels.csv` whose cell got any issue, over all those labels; reported apart | uncatchable recall 0.0% (0 of 30) | measured |
| False positives | Issues left after one-to-one matching, other than the first issue on a cell that holds only an uncatchable label | 0 of 294 issues (0 `unlabelled_location`, 0 `wrong_code`, 0 `extra_on_labelled`); precision 100.0% | measured |
| Processing time per submission | Wall-clock time from sending `POST /submissions` to receiving `VALIDATED` or `VALIDATION_FAILED` | median 88 ms, 95th percentile 3272 ms (200 of 200 uploads reached a final state) | recorded measurement, 2026-12-06, one machine |
| Report time per submission | Time to produce the analysis report of a submission | **not measurable from this batch.** The batch holds intake submissions only: no analysis result and no draft report exists (later phases). The validation report is a different thing and its time is not substituted. | not measurable |
| Manual intervention rate | Submissions the automated flow did not bring to `VALIDATED` or `VALIDATION_FAILED`, over all submissions | 0.0% (0 of 200 from the engine; through the API 0 of 200) | measured |
| Rework rate | Submissions resubmitted at least once, over all submissions | **not measurable from this batch.** The batch holds no corrected resubmissions, and the system does not link a new submission to the one it corrects. | not measurable |
| Reviewer time per report | Time a reviewer spends approving or rejecting one report | **not measurable from this batch.** No report, review step or approval exists yet, and nobody was timed. | not measurable |
<!-- end generated -->

## Comparison with the simulated baseline

The pairs follow the table in [baseline.md](baseline.md#how-task-53-compares-against-it). The simulated baseline is shown at `central`, `all_low` (most favourable to manual checking) and `all_high` (least favourable). Its assumptions are in [baseline.md](baseline.md#assumptions); the assumptions behind the automated human time are [below](#human-minutes-left-in-the-automated-flow). Both are all open to change.

<!-- generated: comparison table -->
| KPI | Automated | How the automated figure was obtained | Simulated baseline `central` | Simulated baseline `all_low` | Simulated baseline `all_high` |
|---|---|---|---|---|---|
| `rule_recall` (share) | 100.0% | measured | 91.5% | 95.9% | 73.7% |
| `uncatchable_recall` (share) | 0.0% | measured | 50.0% | 80.0% | 10.0% |
| `exceptions` (submissions) | 98 | measured | 105.9 | 112.1 | 93.8 |
| `manual_intervention_rate` (share) | 0.0% | measured | 100.0% | 100.0% | 100.0% |
| `human_hours_total` (hours) | 0.0 | modelled, low human-time assumptions | 91.5 | 28.8 | 236.5 |
| `human_minutes_per_submission` (minutes per submission) | 0.00 | modelled, low human-time assumptions | 27.45 | 8.63 | 70.94 |
| `human_hours_total` (hours) | 33.5 | modelled, high human-time assumptions | 91.5 | 28.8 | 236.5 |
| `human_minutes_per_submission` (minutes per submission) | 10.06 | modelled, high human-time assumptions | 27.45 | 8.63 | 70.94 |
<!-- end generated -->

No comparison is made for false positives, rework, report time or reviewer time: the simulated baseline does not model them. Processing time is machine time and is not set against human minutes.

Reading the table:

- **Planted rule mistakes.** The automated check reported all of them. The simulated baseline expects a person to notice 91.5% (95.9% at `all_low`, 73.7% at `all_high`). See the two caveats on rule recall above.
- **Mistakes rule set v1 cannot catch.** Here the simulated baseline is higher at all three scenarios: 50.0% (80.0%, 10.0%) against 0.0%. The automated check has no rule for them, so it passes them: 18 of the 102 `VALIDATED` submissions hold one.
- **Exceptions.** 98 submissions fail validation; the simulated baseline expects 105.9 rejections (112.1, 93.8). It includes rejections for mistakes a person notices and no rule covers, and loses rejections for mistakes a person misses.
- **Manual intervention rate.** 0.0% rests on the definition: a submission needs a person only if the automated flow leaves it without a final state. The 98 failed submissions are exceptions that the flow hands back to the client. If every one of them needed staff, the rate would be 49.0% (98 of 200). The simulated baseline's 100% is true by definition (a person opens every file) and is not a finding.
- **Human time: which side is lower depends on the assumptions.**
  - With the low assumptions the automated flow needs 0.0 hours. That is what the low values say (nobody looks, the client reads the report, nothing is copied), not something observed.
  - With the high assumptions it needs 33.5 hours. That is below the simulated baseline at `central` (91.5) and `all_high` (236.5), but **above it at `all_low` (28.8)**. That pair puts an optimistic manual process (5 minutes per rejection email, 0.1 per row copied) next to a pessimistic automated one (10 and 0.3).
  - Under the high assumptions the checking itself is gone, but answering failed submissions (980 of 2,011.9 minutes) and copying accepted rows (831.9) remain. The Phase 1 system stores each file and a submission record, not a table of samples.

## How it was measured

### Run

The 200 manifests are regenerated from the batch's seed and each is checked against its committed SHA-256. Rule set v1 runs on every file, with the batch's reference date as the validation date and its row limit. Pass rate, recall, false positives and the modelled minutes come from calling the validation engine directly, so they are the same on every run and a test compares the committed files with a fresh run. The [processing-time run](#processing-time) checks that the API and database store the same statuses and issues.

### Matching labels and issues

A rule label is matched one-to-one by an issue in the same file with the same row, column and code. An empty row or column matches only an empty one. Every other issue is classified by where it sits:

| An issue left over that sits on | Counts as |
|---|---|
| a cell with only an uncatchable label (the first such issue, any code) | uncatchable mistake caught |
| a cell with a rule label that no issue matched | false positive, `wrong_code`; the label is also a miss |
| any other labelled cell, including a second issue on a matched cell | false positive, `extra_on_labelled` |
| a cell with no label | false positive, `unlabelled_location` |

Spec section 11 describes false positives as issues on cells with no planted error; that is the `unlabelled_location` count. The total here is stricter and also counts the other two kinds. Precision is matched issues over matched plus false positives. Every miss and unmatched issue is listed in `mismatches.csv`; in this run it holds no line.

### Human minutes left in the automated flow

These values are **all assumed** and were fixed before the KPIs were first computed. "Spec placeholder" marks a value reused from spec section 12, which is itself assumed. No public source was looked for in this task. Not counted: the client's time, setting up and running the system, and the later cost of mistakes that pass.

<!-- generated: human assumptions -->
| Key | Assumption | Unit | Low | High |
|---|---|---|---|---|
| `status_check_minutes` | Minutes staff spend looking at the status of a submission that reached a final state | minutes | 0 (assumed; nobody looks at a submission that needs nothing) | 1 (assumed) |
| `exception_minutes` | Minutes staff spend on a VALIDATION_FAILED submission: sending the report, answering the client | minutes | 0 (assumed; the client reads the validation report without help) | 10 (assumed; spec section 12 rejection email placeholder) |
| `accepted_row_copy_minutes` | Minutes per data row of a VALIDATED submission to copy it into a tracking sheet or LIMS; the Phase 1 system stores the file but no per-sample table | minutes per row | 0 (assumed; the stored record is enough) | 0.3 (assumed; spec section 12 transcription placeholder) |
| `needs_staff_minutes` | Minutes staff spend on a submission that reached no final state | minutes | 5 (assumed) | 15 (assumed) |
<!-- end generated -->

<!-- generated: human minutes -->
| Counted in the automated run | Count |
|---|---|
| Submissions that reached a final state | 200 |
| of which `VALIDATION_FAILED` | 98 |
| Data rows in `VALIDATED` submissions | 2,773 |
| Submissions with no final state | 0 |

| Modelled human minutes, automated flow | Low assumptions | High assumptions |
|---|---|---|
| Looking at statuses | 0.0 | 200.0 |
| Handling failed submissions | 0.0 | 980.0 |
| Copying accepted rows | 0.0 | 831.9 |
| No final state | 0.0 | 0.0 |
| **Total minutes** | 0.0 | 2,011.9 |
| Total hours | 0.0 | 33.5 |
| Minutes per submission | 0.00 | 10.06 |
<!-- end generated -->

## Detail

### Validation pass rate

The pass rate follows from the assumed mix of the batch; it is not an estimate of how often real submissions pass. The final status equals the batch index's `expected_status` for all 200 submissions.

<!-- generated: pass rate -->
| `validation_pass_rate` | Result | Count |
|---|---|---|
| `all` | 51.0% | 102 of 200 |
| `validated_holding_an_uncatchable_mistake` | 17.6% | 18 of 102 |
| `validated_holding_a_planted_rule_error` | 0.0% | 0 of 102 |
<!-- end generated -->

### Rule recall

<!-- generated: rule recall -->
| `rule_recall` | Result | Count |
|---|---|---|
| `all` | 100.0% | 294 of 294 |
| `errors` | 100.0% | 271 of 271 |
| `warnings` | 100.0% | 23 of 23 |
| `level=file_header` | 100.0% | 54 of 54 |
| `level=cell_row` | 100.0% | 240 of 240 |
| `code=EMPTY_FILE` | 100.0% | 3 of 3 |
| `code=MALFORMED_CSV` | 100.0% | 5 of 5 |
| `code=NO_DATA_ROWS` | 100.0% | 4 of 4 |
| `code=TOO_MANY_ROWS` | 100.0% | 2 of 2 |
| `code=TOO_MANY_COLUMNS` | 100.0% | 2 of 2 |
| `code=MISSING_COLUMN` | 100.0% | 15 of 15 |
| `code=UNKNOWN_COLUMN` | 100.0% | 23 of 23 |
| `code=MISSING_VALUE` | 100.0% | 60 of 60 |
| `code=INVALID_TYPE` | 100.0% | 36 of 36 |
| `code=INVALID_VALUE` | 100.0% | 72 of 72 |
| `code=OUT_OF_RANGE` | 100.0% | 36 of 36 |
| `code=DUPLICATE_SAMPLE_ID` | 100.0% | 18 of 18 |
| `code=INCONSISTENT_REFERENCE` | 100.0% | 18 of 18 |
<!-- end generated -->

### Uncatchable recall

Zero is what is expected by construction: rule set v1 has no rule for these. The figure is reported so that rule recall cannot be read as recall over all mistakes.

<!-- generated: uncatchable recall -->
| `uncatchable_recall` | Result | Count |
|---|---|---|
| `all` | 0.0% | 0 of 30 |
| `mutation=duplicate_variant_file` | 0.0% | 0 of 10 |
| `mutation=duplicate_client_sample_label` | 0.0% | 0 of 10 |
| `mutation=implausible_collection_year` | 0.0% | 0 of 10 |
<!-- end generated -->

### False positives

The batch includes valid but awkward files (byte-order mark, padded cells, blank lines, reordered columns, quoted values that span lines). No false positive here does not mean none on real files.

<!-- generated: false positives -->
| `false_positives` | Result | Count |
|---|---|---|
| `all` | 0 | 0 of 294 |
| `unlabelled_location` | 0 | 0 of 294 |
| `wrong_code` | 0 | 0 of 294 |
| `extra_on_labelled` | 0 | 0 of 294 |
<!-- end generated -->

## Processing time

**Upload to final state** is the wall-clock time from sending `POST /submissions` to receiving the response with `VALIDATED` or `VALIDATION_FAILED`; validation runs inside that request (ADR 0007). The batch was uploaded once, one file at a time, with no warm-up upload and no retry. Before the first upload the client read `/health` and the submission list, so the database connection was already open. This is a recorded measurement of one run on one machine: it is not compared byte for byte, and another run will give other numbers.

<!-- generated: processing time -->
| Processing time, recorded run | Value |
|---|---|
| Recorded on | 2026-12-06 |
| Python and system | 3.12.10, Windows 11 |
| API version, rule set | 0.1.0, v1 |
| Setup | uvicorn (one process, no reload) and the client on the same Windows machine over 127.0.0.1; PostgreSQL 16 in a Docker container on that machine; empty temporary database; other programs were left running |
| Uploads that reached a final state | 200 of 200 |
| Median | 88 ms |
| Mean | 515 ms |
| 95th percentile (nearest rank) | 3,272 ms |
| Fastest | 46 ms |
| Slowest | 14,586 ms |
| First upload | 107 ms |
| Uploads that took over 1 s | 23 |
| All uploads, one after another | 103.0 s |
| Stored results compared with the engine | 200 |
| Differences found | 0 |
<!-- end generated -->

- **The times are skewed.** The median is far below the mean. The slow uploads are spread across the run, and file size does not explain them: `sub-010.csv` (1,200 rows) took 4.2 s and `sub-014.csv` (1,001 rows) 0.13 s, while the slowest, `sub-160.csv` (14.6 s), has 28 rows. **The cause was not investigated.** Other programs were running on the machine.
- The times exclude a real network, the client preparing the file and any person.
- The first upload after starting the API has failed on this machine before ([month 1 evidence](../evidence/month-1.md)). It did not in this run; one run says nothing about how often it happens.

## Not measurable from this batch

| KPI | What would be needed |
|---|---|
| Report time per submission | An analysis report to produce (a later phase) |
| Rework rate | Corrected resubmissions, linked to the submission they correct |
| Reviewer time per report | Reports, a review and approval step, and reviewers who are timed |

None of these has a simulated baseline either.

## Limitations

- Synthetic data with an assumed mix; rates, recall and counts of exceptions change with the mix.
- Rule recall and the absence of false positives are conformance-level evidence (see the top of this page).
- Uncatchable recall depends on which uncatchable mistakes were planted, and how many.
- Every human-time value on both sides is assumed, apart from the one sourced miss rate in the simulated baseline.
- Processing time: one run, one machine, loopback, no concurrency.
- Nothing here is clinical decision support.

## Reproduce

Pass rate, recall, false positives, minutes and comparison (no database):

```text
python -m lifesciences_platform.analytics.kpis measure --batch evaluation/batches/v1 --out evaluation/kpis/v1 --markdown
python -m pytest tests/unit/test_kpis.py tests/unit/test_kpi_timing_client.py
```

Processing time, in PowerShell, with the database container running. Use an empty database made for this run, never one with data in it:

```text
docker compose exec db createdb -U <user> lifesciences_kpi
$env:DATABASE_URL = "postgresql+psycopg://<user>:<password>@127.0.0.1:5432/lifesciences_kpi"
$env:UPLOAD_DIR = "$env:TEMP\kpi-uploads"
python -m alembic upgrade head
python -m uvicorn lifesciences_platform.api.main:app --host 127.0.0.1 --port 8011
```

In a second terminal:

```text
python -m lifesciences_platform.analytics.kpis time --batch evaluation/batches/v1 --out evaluation/kpis/v1 --api-url http://127.0.0.1:8011 --setup "describe how it was run"
python -m lifesciences_platform.analytics.kpis measure --batch evaluation/batches/v1 --out evaluation/kpis/v1 --markdown
```

Then stop the server and drop the database (`docker compose exec db dropdb -U <user> lifesciences_kpi`). `time` replaces `processing_time.json`; paste the printed tables over the generated blocks above, and revise the sentences that quote them. A test fails if a committed result or a generated table differs from the code and the timing record.
