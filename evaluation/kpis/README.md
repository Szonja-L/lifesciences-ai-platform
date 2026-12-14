# Intake KPI results

KPIs of the automated intake workflow on the [synthetic batch](../batches/README.md) `v1`. Read them with their definitions, assumptions and limitations in [docs/evaluation/kpis.md](../../docs/evaluation/kpis.md). Design: [ADR 0021](../../docs/decisions/0021-kpi-measurement.md).

**Synthetic data. Comparisons are with a simulated baseline, a model and not a measurement. No saving has been observed.**

## Regenerate

```text
python -m lifesciences_platform.analytics.kpis measure --batch evaluation/batches/v1 --out evaluation/kpis/v1
```

A test reruns this and fails if the three CSV files differ. `processing_time.json` is made by the `time` command, which needs a running API with an empty database ([steps](../../docs/evaluation/kpis.md#reproduce)).

## `v1/`

| File | Reproducible | Contents |
|---|---|---|
| `results.csv` | byte for byte | One line per KPI and subset: `kpi`, `subset`, `measure` (`measured`, `modelled`, `recorded separately`, `not measurable`), `unit`, `value` (shares from 0 to 1; empty when there is none), `numerator`, `denominator`, `note` |
| `comparison.csv` | byte for byte | The automated figure and how it was obtained, next to `simulated_baseline_central`, `simulated_baseline_all_low` and `simulated_baseline_all_high` |
| `mismatches.csv` | byte for byte | Every missed rule label, false positive, caught uncatchable mistake, severity difference, engine crash and status that differs from the batch index. Only the header when there is nothing. Uncatchable mistakes that were not caught are not listed |
| `processing_time.json` | no (a measurement) | One recorded run through the API: date, setup, seconds per upload, a summary, and the comparison of stored results with the engine |
