# Simulated manual baseline (Track A intake)

Date: 2026-12-05. Task 5.2. Design: [ADR 0020](../decisions/0020-simulated-manual-baseline.md). Results: [`evaluation/baseline/v1/simulated_baseline.csv`](../../evaluation/baseline/v1/simulated_baseline.csv).

> **Simulated baseline.** This is a model of manual manifest checking built from stated assumptions. Nothing in it was observed or measured: no lab was timed, no person checked these files. Every figure below is a simulated baseline figure for the synthetic batch `v1` and describes that batch only. A difference between it and the automated workflow is a modelled difference, never an observed saving.

## What it is for

Track A spec section 12 defines the baseline and section 11 the KPIs; plan section 8.5 asks for KPIs measured on a synthetic batch "against a documented simulated baseline". Task 5.3 measures the automated workflow on batch `v1` ([README](../../evaluation/batches/README.md)). This page says what the same batch would cost and how much of it a person would catch, under assumptions anyone can change and rerun.

The manual process modelled is spec section 2, steps 2 to 4: a staff member opens each manifest, checks it by eye against a checklist that holds the rule set v1 rules, emails the client when something is wrong, and transcribes accepted manifests into a tracking sheet.

## The model

For each of the 200 submissions, as expected values (no random sampling):

```text
rows_read = data_rows, except in a file whose file-level fault shows on opening:
            data_rows x [(1 - miss_file_header) x faulty_file_rows_read + miss_file_header]
P(reject) = 1 - product of the miss rates of its blocking mistakes
minutes   = fixed_check + per_row x rows_read
          + P(reject) x rejection_email
          + (1 - P(reject)) x transcribe_per_row x data_rows
```

- **Blocking mistakes** are every error label in `labels.csv` and every label in `uncatchable_labels.csv`. A person who notices a sample pointing at another sample's variant file, or a collection year a century early, would query it, so those can cause a rejection in the manual process even though rule set v1 passes them.
- **Warnings** (`UNKNOWN_COLUMN`) count towards recall but never cause a rejection, as in rule set v1.
- **Misses are independent**: noticing one mistake does not change the chance of noticing another. A real checker who finds one problem may look harder, or stop and send the file back; both would change `P(reject)` little but change recall in ways this model does not capture.
- **Expected recall** for a class of mistakes is one minus its miss rate; the batch only sets how many labels fall in each class.
- The script reads `submissions.csv`, `labels.csv` and `uncatchable_labels.csv`. It does not open the manifests and does not run the validator.

## Two decisions

### Rows in files with a file-level fault

The batch has 7,464 data rows; 2,201 are in the two `TOO_MANY_ROWS` files (`sub-010.csv`, 1,200 rows; `sub-014.csv`, 1,001 rows). Charged at the per-row rate, two edge-case files would make up almost a third of the reading time and push the simulated baseline in the automated workflow's favour.

The manual checker is modelled as applying the same rule set v1 checklist by eye, file-level faults first, as the validator does (spec section 9: "A file-level error stops further checks"). What matters is whether the fault **shows on opening**:

- `EMPTY_FILE`, `NO_DATA_ROWS`, `TOO_MANY_ROWS` and `TOO_MANY_COLUMNS` do: an empty sheet, or a row or column count, is visible at once. Once such a fault is noticed, the share of rows read is the assumption `faulty_file_rows_read`: 0 at low and central (rejected on sight: fixed minutes and a rejection email, no per-row minutes), 1 at high (every row read before the fault is noticed). If the fault is missed (`miss_file_header`), every row is read, as in any other file.
- `MALFORMED_CSV` does not: broken quoting, a NUL byte, a stray byte or a repeated column name shows only when the checker reaches it. The five such files (84 rows) are read in full in every scenario.

Transcription minutes still apply to the expected share of faulty files a person misses and accepts.

### Different miss rates for different mistakes

Spec section 12 has one miss rate. The model has three, because the mistakes differ in how visible they are and because the batch was built so that automated recall on one class is zero by design:

| Class | Labels in `v1` | Why separate |
|---|---|---|
| `miss_file_header`: file- and header-level rule mistakes (empty file, too many rows, missing or unknown column) | 54 | Visible on opening the file, without reading cells |
| `miss_cell_row`: cell- and row-level rule mistakes | 240 | Needs every cell read and compared with the checklist |
| `miss_uncatchable`: mistakes rule set v1 has no rule for | 30 | A person may notice an implausible year; a repeated label in a long sheet is hard to see by eye. The automated workflow catches none of these by construction, so leaving them out would make the comparison unfair to manual checking |

One rate covers all three kinds of uncatchable mistake (repeated `variant_file`, repeated label, implausible year), though a century-early year is probably easier to see than a repeated label. Splitting them would add two more unsupported parameters for 10 labels each; the wide 20% to 90% range is meant to cover the difference.

## Assumptions

Each value is labelled with its basis: a source that was opened and read for this task, or "assumed". Low values make manual work cheaper or more accurate for every assumption, so `all_low` is the scenario most favourable to manual checking and `all_high` the least.

<!-- generated: assumptions table, python -m lifesciences_platform.analytics.baseline --markdown -->
| Key | Assumption | Unit | Low | Central | High |
|---|---|---|---|---|---|
| `fixed_check_minutes` | Minutes to open one manifest and check it by eye, fixed part | minutes | 2 (assumed) | 5 (assumed; spec section 12 placeholder) | 15 (assumed) |
| `per_row_minutes` | Additional minutes per data row read | minutes per row | 0.1 (assumed) | 0.5 (assumed; spec section 12 placeholder) | 1 (assumed) |
| `faulty_file_rows_read` | Share of data rows read in a file whose file-level fault shows on opening (EMPTY_FILE, NO_DATA_ROWS, TOO_MANY_ROWS, TOO_MANY_COLUMNS), once the fault is noticed; a missed fault means every row is read, and a MALFORMED_CSV file is always read in full | share | 0% (assumed; rejected on sight, as the validator stops at a file fault) | 0% (assumed; same as low) | 100% (assumed; every row read before the fault is noticed) |
| `miss_file_header` | Share of file- and header-level rule mistakes a manual check misses | share | 0% (assumed) | 2% (assumed) | 10% (assumed) |
| `miss_cell_row` | Share of cell- and row-level rule mistakes a manual check misses | share | 5% (assumed) | 10% (assumed; spec section 12 placeholder) | 30% (See 2015; upper end of the 20% to 30% missed defects quoted for visual inspection) |
| `miss_uncatchable` | Share of mistakes rule set v1 cannot catch that a manual check misses | share | 20% (assumed) | 50% (assumed) | 90% (assumed) |
| `rejection_email_minutes` | Minutes to write one rejection email | minutes | 5 (assumed) | 10 (assumed; spec section 12 placeholder) | 20 (assumed) |
| `transcribe_per_row_minutes` | Minutes per data row to transcribe an accepted manifest into a tracking sheet | minutes per row | 0.1 (assumed) | 0.3 (assumed; spec section 12 placeholder) | 0.6 (assumed) |

- **See 2015**: See, J. E. (2015). Visual inspection reliability for precision manufactured parts. Human Factors, 57(8). doi:10.1177/0018720815602389. Read at <https://www.osti.gov/servlets/purl/1236203>. Measured: Accepted manuscript, line 56: 'For most inspection tasks, missed defects typically range from 20% to 30% (Drury & Fox, 1975).' Line 272: 'Inspectors detected an average of 85% (SD = 10%) of defective items in Part 1' of the study itself. Both checked against the manuscript text on 2026-12-05. Why only related: Visual inspection of manufactured parts, not of spreadsheet cells; the 20% to 30% figure is quoted from Drury & Fox (1975), which was not read for this task.
<!-- end generated -->

No public source was found for minutes per manifest, per row, per rejection email or per transcribed row at a sequencing service, or for miss rates on manifest checking. Those values are assumed; they are the first thing a service provider reviewing the spec (plan section 8.1) should replace.

## Inputs taken from the batch

<!-- generated: inputs table -->
| From the batch | Count |
|---|---|
| Submissions | 200 |
| Data rows | 7,464 |
| Submissions with a file-level fault visible on opening | 11 |
| Data rows in those submissions | 2,213 |
| Rule labels, file and header level | 54 |
| of which warnings (never cause a rejection) | 23 |
| Rule labels, cell and row level | 240 |
| Uncatchable labels | 30 |
| Submissions with no label at all | 72 |
<!-- end generated -->

## Results (simulated baseline)

Every row is the simulated baseline for batch `v1`. Rows after the first three move one assumption to its low or high value and keep the others central. Recall is the expected share of labels a person notices; rule recall includes the 23 warnings.

<!-- generated: results table -->
| Scenario | Total hours | Minutes per submission | Expected rejections | Expected rule recall | Expected uncatchable recall |
|---|---|---|---|---|---|
| `central` | 91.5 | 27.4 | 105.9 | 91.5% | 50.0% |
| `all_low` | 28.8 | 8.6 | 112.1 | 95.9% | 80.0% |
| `all_high` | 236.5 | 70.9 | 93.8 | 73.7% | 10.0% |
| `fixed_check_minutes=low` | 81.5 | 24.4 | 105.9 | 91.5% | 50.0% |
| `fixed_check_minutes=high` | 124.8 | 37.4 | 105.9 | 91.5% | 50.0% |
| `per_row_minutes=low` | 56.2 | 16.9 | 105.9 | 91.5% | 50.0% |
| `per_row_minutes=high` | 135.6 | 40.7 | 105.9 | 91.5% | 50.0% |
| `faulty_file_rows_read=low` | 91.5 | 27.4 | 105.9 | 91.5% | 50.0% |
| `faulty_file_rows_read=high` | 109.6 | 32.9 | 105.9 | 91.5% | 50.0% |
| `miss_file_header=low` | 90.9 | 27.3 | 106.3 | 91.8% | 50.0% |
| `miss_file_header=high` | 93.7 | 28.1 | 104.3 | 90.0% | 50.0% |
| `miss_cell_row=low` | 91.5 | 27.5 | 106.3 | 95.6% | 50.0% |
| `miss_cell_row=high` | 91.4 | 27.4 | 103.0 | 75.1% | 50.0% |
| `miss_uncatchable=low` | 91.7 | 27.5 | 111.4 | 91.5% | 80.0% |
| `miss_uncatchable=high` | 91.2 | 27.4 | 98.7 | 91.5% | 10.0% |
| `rejection_email_minutes=low` | 82.7 | 24.8 | 105.9 | 91.5% | 50.0% |
| `rejection_email_minutes=high` | 109.1 | 32.7 | 105.9 | 91.5% | 50.0% |
| `transcribe_per_row_minutes=low` | 82.8 | 24.8 | 105.9 | 91.5% | 50.0% |
| `transcribe_per_row_minutes=high` | 104.5 | 31.4 | 105.9 | 91.5% | 50.0% |
<!-- end generated -->

Reading the table:

- **Range.** Simulated manual time for the batch runs from 28.8 hours (all low) to 236.5 hours (all high), 91.5 at central values. The range is wide because the inputs are assumptions; it is the honest result.
- **What moves time most.** Minutes per row (56.2 to 135.6 hours) and the fixed minutes per manifest (81.5 to 124.8 hours). Reading every row of files whose fault shows on opening adds 18.1 hours at central values, almost all of it from the two `TOO_MANY_ROWS` files.
- **What moves recall.** Only the miss rates. Rule recall runs from 73.7% to 95.9% and is dominated by `miss_cell_row` (240 of 294 labels). Uncatchable recall is one minus its miss rate, 10% to 80%.
- **Manual intervention rate** in the manual process is 100% by definition: a person opens every submission. It is not a result of the model.

## How task 5.3 compares against it

| KPI (spec section 11) | Automated, measured in 5.3 | Simulated baseline counterpart | Rule |
|---|---|---|---|
| Planted errors caught | Recall on `labels.csv` (match on file, row, column, code) | `rule_recall` | Show all three of `central`, `all_low`, `all_high` |
| Mistakes rule set v1 cannot catch | Recall on `uncatchable_labels.csv`, reported apart | `uncatchable_recall` | Expect the simulated baseline to be higher; say so |
| Human time | Human minutes left in the automated flow, stated with their own assumptions | `minutes_per_submission`, `total_minutes` | Compare human minutes with human minutes; machine processing time is a separate KPI, not set against these |
| Exceptions | Submissions `VALIDATION_FAILED` | `expected_rejections` | The simulated baseline counts rejections for uncatchable mistakes too |
| Manual intervention rate | Measured share | 100% by definition | Say it is definitional |
| False positives, rework, report time, reviewer time | Measured or "not measurable" | None | No comparison: the simulated baseline does not model them |

Rules for every comparison, from spec section 12: name it "simulated baseline"; list the assumptions next to it (link this page); show the low and high results, not only central; describe differences as modelled, never as observed savings; and note that 5.1 compared validator and labels once before 5.3 ([handoff](../handoff/5.1.md)), so the automated rule recall is not a blind first result.

## Limitations

- Every time value and most miss rates are assumed. The one sourced value (`miss_cell_row` high) comes from visual inspection of manufactured parts, not data.
- Misses are modelled as independent, and every submission is checked by the same kind of person at the same speed: no fatigue, no learning, no second reviewer.
- False positives by a person (a correct cell queried) are not modelled; neither is time spent on a client's reply, rework or resubmission.
- The baseline costs only intake (spec section 2, steps 2 to 4). Report and reviewer time have no simulated baseline.
- The mix of mistakes is the batch's, which is itself assumed (ADR 0013). A different mix changes every recall and rejection figure.

## Reproduce

```text
python -m lifesciences_platform.analytics.baseline --batch evaluation/batches/v1 --out evaluation/baseline/v1 --markdown
python -m pytest tests/unit/test_baseline.py
```

The test fails if `simulated_baseline.csv` or any generated table on this page differs from a fresh run. To change an assumption, edit `src/lifesciences_platform/analytics/baseline/assumptions.py`, rerun the command, and paste the printed tables over the generated blocks above.
