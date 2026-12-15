"""How much between-sample variation in burden does superpopulation explain (ADR 0027)?

Run for three per-sample counts (counts.py): protein-altering sites (primary), annotated
sites (broader, defined in advance) and all non-reference sites. Every setting here was
fixed before any count was computed, and nothing is tuned:

- model: the training-set mean of the sample's superpopulation;
- baseline: the training-set mean of all samples;
- effect size, on the test set: R^2 = 1 - SSE(model) / SSE(baseline), the share of the
  baseline's squared error that the group mean removes;
- error comparison: MAE of each, the MAE ratio model / baseline, and RMSE;
- per superpopulation: the test-set mean minus the training-set overall mean;
- intervals: 95% percentile intervals from a cluster bootstrap that resamples test
  families with replacement within each superpopulation (2000 resamples, seed 2026).
  The training means are held fixed, so the intervals show test-sampling spread only.

The per-population tables use all samples and are descriptive only: no model and no
choice is made from them.
"""

import math
import random
import statistics
from collections.abc import Sequence
from dataclasses import dataclass

from lifesciences_platform.analysis.variant_burden.counts import (
    OUTCOMES,
    PROTEIN_ALTERING_TERMS,
    CountRow,
)
from lifesciences_platform.analysis.variant_burden.samples import (
    SPLIT_SEED,
    SUPERPOPULATIONS,
    TEST,
    TEST_FRACTION,
    TRAIN,
    AnalysisInputError,
    check_no_overlap,
)

BOOTSTRAP_SEED = 2026
BOOTSTRAP_RESAMPLES = 2000
INTERVAL = 0.95
DIGITS = 6

OUTCOME_ROLES = {
    "protein_altering_sites": "primary",
    "annotated_sites": "broader burden, defined in advance",
    "nonref_sites": "computed first under the earlier brief; reported, not selected",
}
OUTCOME_DEFINITIONS = {
    "protein_altering_sites": "records where the sample carries the ALT allele and a bcftools "
    "csq consequence is protein-altering (terms in settings)",
    "annotated_sites": "records where the sample carries the ALT allele and bcftools csq "
    "gives any consequence",
    "nonref_sites": "records where the sample carries the ALT allele (SNVs and indels "
    "after the task 3.3 filters)",
}
assert tuple(OUTCOME_ROLES) == OUTCOMES

JsonValue = float | int | str | None | list["JsonValue"] | dict[str, "JsonValue"]


@dataclass(frozen=True)
class Point:
    family_id: str
    group: str
    value: int


def quantile(values: Sequence[float], q: float) -> float:
    """Linear interpolation between order statistics (numpy's default, type 7)."""
    if not values:
        raise ValueError("quantile of no values")
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low = math.floor(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def _round(value: float) -> float:
    return round(value, DIGITS)


def _interval(values: Sequence[float]) -> dict[str, JsonValue]:
    tail = (1 - INTERVAL) / 2
    return {"low": _round(quantile(values, tail)), "high": _round(quantile(values, 1 - tail))}


def holdout_metrics(
    points: Sequence[Point], grand_mean: float, group_means: dict[str, float]
) -> dict[str, float]:
    """Error of both predictors on the given test points."""
    n = len(points)
    if n == 0:
        raise AnalysisInputError("no test points")
    base_err = [p.value - grand_mean for p in points]
    model_err = [p.value - group_means[p.group] for p in points]
    mae_base = sum(abs(e) for e in base_err) / n
    mae_model = sum(abs(e) for e in model_err) / n
    sse_base = sum(e * e for e in base_err)
    sse_model = sum(e * e for e in model_err)
    return {
        "mae_baseline": mae_base,
        "mae_model": mae_model,
        "mae_ratio": mae_model / mae_base if mae_base else math.nan,
        "rmse_baseline": math.sqrt(sse_base / n),
        "rmse_model": math.sqrt(sse_model / n),
        "r2": 1 - sse_model / sse_base if sse_base else math.nan,
    }


def _summary(values: Sequence[int]) -> dict[str, JsonValue]:
    return {
        "n": len(values),
        "mean": _round(statistics.fmean(values)),
        "sd": _round(statistics.stdev(values)) if len(values) > 1 else None,
        "min": min(values),
        "max": max(values),
        "zeros": sum(1 for v in values if v == 0),
    }


def _points(
    rows: Sequence[CountRow], split: dict[str, str], side: str, outcome: str
) -> list[Point]:
    return [
        Point(r.sample.family_id, r.sample.superpopulation, r.outcome(outcome))
        for r in rows
        if split[r.sample.sample_id] == side
    ]


def analyse_outcome(
    rows: Sequence[CountRow],
    split: dict[str, str],
    outcome: str,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, JsonValue]:
    """Model against baseline for one outcome, with bootstrap intervals."""
    train = _points(rows, split, TRAIN, outcome)
    test = _points(rows, split, TEST, outcome)
    for group in SUPERPOPULATIONS:
        for side, points in ((TRAIN, train), (TEST, test)):
            if not any(p.group == group for p in points):
                raise AnalysisInputError(f"no {side} samples in {group}")

    grand_mean = statistics.fmean(p.value for p in train)
    group_means = {
        g: statistics.fmean(p.value for p in train if p.group == g) for g in SUPERPOPULATIONS
    }
    point = holdout_metrics(test, grand_mean, group_means)

    # Test families per superpopulation, each with its members' points, in a fixed order.
    families: dict[str, dict[str, list[Point]]] = {g: {} for g in SUPERPOPULATIONS}
    for p in test:
        families[p.group].setdefault(p.family_id, []).append(p)
    family_lists = {g: [families[g][f] for f in sorted(families[g])] for g in SUPERPOPULATIONS}

    # One generator per outcome with the same seed: every outcome sees the same resamples.
    rng = random.Random(seed)
    boot: dict[str, list[float]] = {key: [] for key in point}
    boot_diff: dict[str, list[float]] = {g: [] for g in SUPERPOPULATIONS}
    for _ in range(resamples):
        sample: list[Point] = []
        for g in SUPERPOPULATIONS:
            chosen = rng.choices(family_lists[g], k=len(family_lists[g]))
            group_points = [p for family in chosen for p in family]
            sample.extend(group_points)
            boot_diff[g].append(statistics.fmean(p.value for p in group_points) - grand_mean)
        for key, value in holdout_metrics(sample, grand_mean, group_means).items():
            boot[key].append(value)

    groups: list[JsonValue] = []
    for g in SUPERPOPULATIONS:
        train_values = [p.value for p in train if p.group == g]
        test_values = [p.value for p in test if p.group == g]
        diff = statistics.fmean(test_values) - grand_mean
        groups.append(
            {
                "superpopulation": g,
                "train": _summary(train_values),
                "test": _summary(test_values),
                "test_families": len(family_lists[g]),
                "test_mean_minus_train_overall_mean": _round(diff),
                "interval": _interval(boot_diff[g]),
            }
        )

    populations: dict[tuple[str, str], list[int]] = {}
    for r in rows:
        group_key = (r.sample.superpopulation, r.sample.population)
        populations.setdefault(group_key, []).append(r.outcome(outcome))
    descriptive: list[JsonValue] = [
        {"superpopulation": sp, "population": pop, **_summary(values)}
        for (sp, pop), values in sorted(populations.items())
    ]

    return {
        "all_samples": _summary([r.outcome(outcome) for r in rows]),
        "train_overall_mean": _round(grand_mean),
        "metrics": {
            key: {"value": _round(value), "interval": _interval(boot[key])}
            for key, value in point.items()
        },
        "superpopulations": groups,
        "populations_all_samples": descriptive,
    }


def analyse(
    rows: Sequence[CountRow],
    split: dict[str, str],
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, JsonValue]:
    """The whole analysis as a JSON-ready dict, rounded to DIGITS decimals."""
    check_no_overlap([r.sample for r in rows], split)
    train_families = {r.sample.family_id for r in rows if split[r.sample.sample_id] == TRAIN}
    test_families = {r.sample.family_id for r in rows if split[r.sample.sample_id] == TEST}
    outcomes: dict[str, JsonValue] = {
        name: {
            "role": role,
            "definition": OUTCOME_DEFINITIONS[name],
            **analyse_outcome(rows, split, name, resamples, seed),
        }
        for name, role in OUTCOME_ROLES.items()
    }
    return {
        "settings": {
            "model": "training-set superpopulation mean",
            "baseline": "training-set overall mean",
            "split_seed": SPLIT_SEED,
            "test_fraction_of_families": TEST_FRACTION,
            "bootstrap": "cluster bootstrap of test families within superpopulation, "
            "training means fixed",
            "bootstrap_resamples": resamples,
            "bootstrap_seed": seed,
            "interval": INTERVAL,
            "protein_altering_terms": list[JsonValue](sorted(PROTEIN_ALTERING_TERMS)),
        },
        "sizes": {
            "samples": len(rows),
            "train_samples": sum(1 for r in rows if split[r.sample.sample_id] == TRAIN),
            "test_samples": sum(1 for r in rows if split[r.sample.sample_id] == TEST),
            "train_families": len(train_families),
            "test_families": len(test_families),
        },
        "outcomes": outcomes,
    }
