# Simulated manual baseline

Output of the simulated manual baseline for Track A intake. **Simulated baseline: a model built from stated assumptions, not a measurement.** No result here was observed. Assumptions, sources and how to read the results: [docs/evaluation/baseline.md](../../docs/evaluation/baseline.md). Design: [ADR 0020](../../docs/decisions/0020-simulated-manual-baseline.md).

## Regenerate

```text
python -m lifesciences_platform.analytics.baseline --batch evaluation/batches/v1 --out evaluation/baseline/v1
```

Add `--markdown` to print the tables that `baseline.md` embeds. A test reruns the command and fails if `v1/simulated_baseline.csv` or those tables differ.

## `v1/simulated_baseline.csv`

One row per scenario: `central`, `all_low`, `all_high`, then every assumption alone at its low and its high value with the others central. The first columns hold the value used for each assumption; then:

| Column | Meaning |
|---|---|
| `rows_read` | Expected data rows a person reads (in a file whose fault shows on opening, a noticed fault means only `faulty_file_rows_read` of its rows; a missed one, all of them) |
| `check_minutes` | Fixed minutes per manifest plus minutes per row read |
| `rejection_minutes` | Expected rejection emails times minutes per email |
| `transcription_minutes` | Expected accepted rows times minutes per row transcribed |
| `total_minutes`, `minutes_per_submission` | Sum of the three, and that sum over 200 submissions |
| `expected_rejections` | Sum over submissions of the probability that at least one blocking mistake is noticed |
| `rule_labels`, `expected_rule_caught`, `rule_recall` | `labels.csv` (warnings included) and the expected share a person notices |
| `uncatchable_labels`, `expected_uncatchable_caught`, `uncatchable_recall` | The same for `uncatchable_labels.csv` |

All are expected values for batch `v1`; they describe that synthetic batch only.
