"""Markdown tables rebuilt from results.json, so the write-up never holds a hand-typed number."""

from collections.abc import Mapping
from typing import Any

OUTCOME_TITLES = {
    "protein_altering_sites": "Protein-altering sites per sample",
    "annotated_sites": "Annotated sites per sample",
    "nonref_sites": "All non-reference sites per sample",
}
METRIC_LABELS = (
    ("r2", "R^2 against the baseline (variation explained)"),
    ("mae_baseline", "MAE, baseline (overall mean)"),
    ("mae_model", "MAE, model (superpopulation mean)"),
    ("mae_ratio", "MAE ratio, model / baseline"),
    ("rmse_baseline", "RMSE, baseline"),
    ("rmse_model", "RMSE, model"),
)
RATIOS = ("mae_ratio", "r2")


def _num(value: Any, digits: int = 1) -> str:
    return "n/a" if value is None else f"{value:,.{digits}f}"


def _interval(item: Mapping[str, Any], digits: int) -> str:
    return f"{_num(item['low'], digits)} to {_num(item['high'], digits)}"


def _outcome_section(name: str, result: Mapping[str, Any], digits: int) -> list[str]:
    everyone = result["all_samples"]
    lines = [
        f"## {OUTCOME_TITLES[name]} (`{name}`, {result['role']})",
        "",
        f"Definition: {result['definition']}.",
        "",
        f"All {everyone['n']} samples: mean {_num(everyone['mean'], digits)}, "
        f"SD {_num(everyone['sd'], digits)}, range {everyone['min']} to {everyone['max']}, "
        f"{everyone['zeros']} samples with 0. "
        f"Training-set overall mean: {_num(result['train_overall_mean'], digits)}.",
        "",
        "| Metric | Value | Interval |",
        "|---|---|---|",
    ]
    for key, label in METRIC_LABELS:
        item = result["metrics"][key]
        d = 3 if key in RATIOS else digits
        lines.append(f"| {label} | {_num(item['value'], d)} | {_interval(item['interval'], d)} |")
    lines += [
        "",
        "| Superpopulation | Train n | Train mean (SD) | Test n (families) | Test mean (SD) "
        "| Test mean minus train overall mean | Interval |",
        "|---|---|---|---|---|---|---|",
    ]
    for g in result["superpopulations"]:
        tr, te = g["train"], g["test"]
        diff = g["test_mean_minus_train_overall_mean"]
        lines.append(
            f"| {g['superpopulation']} | {tr['n']} | {_num(tr['mean'], digits)} "
            f"({_num(tr['sd'], digits)}) | {te['n']} ({g['test_families']}) "
            f"| {_num(te['mean'], digits)} ({_num(te['sd'], digits)}) "
            f"| {_num(diff, digits)} | {_interval(g['interval'], digits)} |"
        )
    return [*lines, ""]


def render_tables(results: Mapping[str, Any]) -> str:
    sizes = results["sizes"]
    settings = results["settings"]
    outcomes = results["outcomes"]
    lines = [
        "# Variant burden by superpopulation: tables (task 5.6)",
        "",
        "Rebuilt by `python -m lifesciences_platform.analysis.variant_burden analyse` "
        "from `per_sample_counts.csv` and `split.csv`. Do not edit by hand.",
        "",
        "Descriptive population structure in one region of public reference data. "
        "Nothing here is about the health, risk or traits of any person or group.",
        "",
        f"Samples: {sizes['samples']} ({sizes['train_samples']} train in "
        f"{sizes['train_families']} families, {sizes['test_samples']} test in "
        f"{sizes['test_families']} families).",
        "",
        f"Model: {settings['model']}. Baseline: {settings['baseline']}. "
        f"Intervals: {round(settings['interval'] * 100)}% percentile, "
        f"{settings['bootstrap']}, {settings['bootstrap_resamples']} resamples, "
        f"seed {settings['bootstrap_seed']}.",
        "",
        "Protein-altering terms: "
        + ", ".join(f"`{term}`" for term in settings["protein_altering_terms"])
        + ".",
        "",
    ]
    for name in OUTCOME_TITLES:
        lines += _outcome_section(name, outcomes[name], 2 if name != "nonref_sites" else 1)
    lines += [
        "## By population, all samples (descriptive only)",
        "",
        "Mean (SD) of each count. No model was fitted to this table and no choice was "
        "made from it.",
        "",
        "| Superpopulation | Population | n | Protein-altering | Annotated | Non-reference |",
        "|---|---|---|---|---|---|",
    ]
    tables = [outcomes[name]["populations_all_samples"] for name in OUTCOME_TITLES]
    for altering, annotated, nonref in zip(*tables, strict=True):
        cells = [
            f"{_num(p['mean'], d)} ({_num(p['sd'], d)})"
            for p, d in ((altering, 2), (annotated, 1), (nonref, 1))
        ]
        lines.append(
            f"| {altering['superpopulation']} | {altering['population']} | {altering['n']} | "
            + " | ".join(cells)
            + " |"
        )
    return "\n".join(lines) + "\n"
