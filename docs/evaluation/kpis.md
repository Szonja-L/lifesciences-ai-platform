# KPIs of the automated intake workflow (synthetic batch v1)

Date: 2026-12-06, human-time model revised 2026-12-15 ([history](#history-of-the-human-time-model)). Task 5.3. Design: [ADR 0021](../decisions/0021-kpi-measurement.md). Committed results: [`evaluation/kpis/v1/`](../../evaluation/kpis/README.md).

> **Read this first.**
> - The batch is [synthetic](../../evaluation/batches/README.md), and its mix of mistakes is assumed. Every figure here describes that batch only.
> - Every comparison is with a **simulated baseline**: a model of manual checking built from [stated assumptions](baseline.md#assumptions), not a measurement. No lab was timed. **No saving has been observed.**
> - The modelled human minutes of the automated flow were **revised on 2026-12-15, after a first version had been computed**, to follow the design agreed before the work. [What changed and why](#history-of-the-human-time-model).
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

The pairs follow the table in [baseline.md](baseline.md#how-task-53-compares-against-it). The simulated baseline is shown at `central`, `all_low` (most favourable to manual checking) and `all_high` (least favourable). Its assumptions are in [baseline.md](baseline.md#assumptions); the assumptions behind the automated human time are [below](#human-minutes-left-in-the-automated-flow). Both sets of assumptions are assumed and open to change.

<!-- generated: comparison table -->
| KPI | Automated | How the automated figure was obtained | Simulated baseline `central` | Simulated baseline `all_low` | Simulated baseline `all_high` |
|---|---|---|---|---|---|
| `rule_recall` (share) | 100.0% | measured | 91.5% | 95.9% | 73.7% |
| `uncatchable_recall` (share) | 0.0% | measured | 50.0% | 80.0% | 10.0% |
| `exceptions` (submissions) | 98 | measured | 105.9 | 112.1 | 93.8 |
| `manual_intervention_rate` (share) | 0.0% | measured | 100.0% | 100.0% | 100.0% |
<!-- end generated -->

Modelled human time, in hours and minutes per submission. Each scenario of the simulated baseline is shown against the automated flow at both levels of its [human-time assumptions](#human-minutes-left-in-the-automated-flow). The high level costs an email and a copied row at that scenario's own rates, the two steps both flows share; looking at a status and deciding on a warning have no counterpart in the simulated baseline.

<!-- generated: human time comparison -->
| Simulated baseline scenario | Simulated baseline | Automated, low assumptions | Automated, high assumptions | Modelled difference in hours, low / high (simulated baseline minus automated) |
|---|---|---|---|---|
| `central` | 91.5 h (27.45 min per submission) | 0.0 h (0.00 min per submission) | 37.9 h (11.36 min per submission) | 91.5 h / 53.6 h |
| `all_low` | 28.8 h (8.63 min per submission) | 0.0 h (0.00 min per submission) | 20.5 h (6.14 min per submission) | 28.8 h / 8.3 h |
| `all_high` | 236.5 h (70.94 min per submission) | 0.0 h (0.00 min per submission) | 68.1 h (20.42 min per submission) | 236.5 h / 168.4 h |
<!-- end generated -->

No comparison is made for false positives, rework, report time or reviewer time: the simulated baseline does not model them. Processing time is machine time and is not set against human minutes.

Reading the table:

- **Planted rule mistakes.** The automated check reported all of them. The simulated baseline expects a person to notice 91.5% (95.9% at `all_low`, 73.7% at `all_high`). See the two caveats on rule recall above.
- **Mistakes rule set v1 cannot catch.** Here the simulated baseline is higher at all three scenarios: 50.0% (80.0%, 10.0%) against 0.0%. The automated check has no rule for them, so it passes them: 18 of the 102 `VALIDATED` submissions hold one.
- **Exceptions.** 98 submissions fail validation; the simulated baseline expects 105.9 rejections (112.1, 93.8). It includes rejections for mistakes a person notices and no rule covers, and loses rejections for mistakes a person misses.
- **Manual intervention rate.** 0.0% rests on the definition: a submission needs a person only if the automated flow leaves it without a final state. The 98 failed submissions are exceptions that the flow hands back to the client. If every one of them needed staff, the rate would be 49.0% (98 of 200). The simulated baseline's 100% is true by definition (a person opens every file) and is not a finding.
- **Human time: the automated side is lower in every pair, and every figure is assumed.**
  - With the low assumptions the automated flow needs 0.0 hours at every scenario. That is what the low values say (nobody looks, the client reads the report, nothing is copied), not something observed.
  - With the high assumptions it needs 37.9 hours against the simulated baseline's 91.5 at `central`, 20.5 against 28.8 at `all_low` and 68.1 against 236.5 at `all_high`. The high level costs an email and a copied row at the rates of the scenario it is compared with, so for the steps both flows share no pair sets an optimistic manual process against a pessimistic automated one. The narrowest modelled difference is 8.3 hours, at `all_low`.
  - What the high level still contains at `central`: looking at statuses (400.0 minutes), answering failed submissions (980.0), copying accepted rows (831.9) and deciding on warnings (60.0), 2,271.9 minutes in all. Only the checking by eye is gone. The Phase 1 system stores each file and a submission record, not a table of samples.
  - Both sides are assumed. The difference is modelled, not an observed saving. A real service may spend more on the remaining steps than assumed, which would narrow it.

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

These values are **all assumed**. They follow the design agreed on 2026-12-05, before any KPI was computed ([history](#history-of-the-human-time-model)). Phase 1 sends no email and stores no sample rows, so in the **high** case staff still answer each failed submission and still copy each accepted row, **at the rates of the simulated baseline scenario they are compared with**: an email costs what the baseline charges for an email in that scenario, a copied row what it charges for a transcribed row. Only the checking by eye is gone. In the **low** case the client reads the report and the stored file is the record. Looking at a status (2 minutes) and deciding on a warning (5 minutes) are assumed here and have no counterpart in the baseline. A submission that reaches no final state is checked by hand at both levels, at the baseline's cost for that file; none did in this run. Not counted: the client's time, setting up and running the system, and the later cost of mistakes that pass.

<!-- generated: human assumptions -->
| Key | Assumption | Unit | Low | High |
|---|---|---|---|---|
| `status_check_minutes` | Minutes staff spend looking at the status of a submission that reached a final state | minutes | 0 (assumed; nobody looks at a submission that needs nothing) | 2 (assumed) |
| `exception_minutes` | Minutes staff spend on a VALIDATION_FAILED submission: writing to the client (Phase 1 sends no email) | minutes | 0 (assumed; the client reads the validation report without help) | the simulated baseline's own `rejection_email_minutes` in the scenario compared: 5 / 10 / 20 for `all_low` / `central` / `all_high` (assumed there too) |
| `accepted_row_copy_minutes` | Minutes per data row of a VALIDATED submission to copy it into a tracking sheet or LIMS (the Phase 1 system stores the file, not a table of samples) | minutes per row | 0 (assumed; the stored file is the record) | the simulated baseline's own `transcribe_per_row_minutes` in the scenario compared: 0.1 / 0.3 / 0.6 for `all_low` / `central` / `all_high` (assumed there too) |
| `warning_decision_minutes` | Minutes staff spend deciding on a VALIDATED submission that has warnings (an approval point in spec section 10; Phase 1 accepts it automatically) | minutes | 0 (assumed; accepted automatically, as in Phase 1) | 5 (assumed) |
| no final state | A submission that reaches no final state is checked by hand | minutes | the simulated baseline's cost of checking that file, in the scenario compared | the same |
<!-- end generated -->

<!-- generated: human minutes -->
| Counted in the automated run | Count |
|---|---|
| Submissions that reached a final state | 200 |
| of which `VALIDATION_FAILED` | 98 |
| Data rows in `VALIDATED` submissions | 2,773 |
| `VALIDATED` submissions with a warning | 12 |
| Submissions with no final state | 0 |

| Simulated baseline scenario compared | Automated assumptions | Looking at statuses | Answering failed submissions | Copying accepted rows | Deciding on warnings | No final state | Total minutes | Total hours | Minutes per submission |
|---|---|---|---|---|---|---|---|---|---|
| `central` | low | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.00 |
| `central` | high | 400.0 | 980.0 | 831.9 | 60.0 | 0.0 | 2,271.9 | 37.9 | 11.36 |
| `all_low` | low | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.00 |
| `all_low` | high | 400.0 | 490.0 | 277.3 | 60.0 | 0.0 | 1,227.3 | 20.5 | 6.14 |
| `all_high` | low | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.00 |
| `all_high` | high | 400.0 | 1,960.0 | 1,663.8 | 60.0 | 0.0 | 4,083.8 | 68.1 | 20.42 |
<!-- end generated -->

### History of the human-time model

A first version of this page (commit `6be25de`, 2026-12-06) used other values for the automated flow's high level: 1 minute per status, a fixed 10 minutes per failed submission and a fixed 0.3 minutes per copied row at every scenario, no decision on warnings, and 5 or 15 minutes for a submission with no final state. It gave 33.5 hours, which put the automated flow **above** the simulated baseline at `all_low` (28.8 hours), because an email assumed at 10 minutes was set against a baseline email assumed at 5. That did not follow the design agreed before the work: email and copy rates that follow the scenario compared, a 2-minute status look-up, a 5-minute decision on warnings, and a baseline-cost fallback for a file with no final state. On 2026-12-15 the model was changed to that design. Measured figures (pass rate, recall, false positives, exceptions) did not change, and `mismatches.csv` is unchanged. The change was made after the first figures had been seen; the earlier values remain in the git history of this branch.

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
