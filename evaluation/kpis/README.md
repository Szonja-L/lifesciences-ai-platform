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
| `results.csv` | byte for byte | One line per KPI and subset: `kpi`, `subset`, `measure` (`measured`, `modelled`, `recorded separately`, `not measurable`), `unit`, `value` (shares from 0 to 1; empty when there is none), `numerator`, `denominator`, `note`. The `human_minutes_automated_flow` rows (all `modelled`) have `subset` `<simulated baseline scenario>:<level>:<part>`, for example `central:high:total` |
| `comparison.csv` | byte for byte | One row per KPI, basis and simulated baseline scenario (`central`, `all_low`, `all_high`): `kpi`, `unit`, `automated_basis`, `simulated_baseline_scenario`, `automated`, `simulated_baseline`, `note`. A measured figure repeats across scenarios; the modelled human minutes differ by scenario |
| `mismatches.csv` | byte for byte | Every missed rule label, false positive, caught uncatchable mistake, severity difference, engine crash and status that differs from the batch index. Only the header when there is nothing. Uncatchable mistakes that were not caught are not listed |
| `processing_time.json` | no (a measurement) | One recorded run through the API: date, setup, seconds per upload, a summary, and the comparison of stored results with the engine |
