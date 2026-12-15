"""Turn the prediction files into the committed results, tables and figures (ADR 0023).

`build_report` reads only `baseline_predictions.csv` and `llm_<model>.csv` from one results
folder and returns every output file as bytes. No API, no database, no scikit-learn, and no
clock: the same prediction files always give the same bytes, so a test can check that the
committed results are not stale.

Scope of each number, so nothing is mistaken for something larger:

- Baseline, headline: repeat 0 of the repeated cross-validation, 45 out-of-fold predictions.
  The spread over all 10 repeats is in `baseline_repeats.csv` and the markdown tables.
- LLM: one run over the same 45 documents. Variation between runs is not measured.
- Confusion matrices, reliability tables and the paired comparison use the same 45
  predictions (baseline repeat 0).
"""

import csv
import io
from dataclasses import dataclass
from decimal import Decimal
from math import sqrt
from pathlib import Path
from xml.sax.saxutils import escape

from lifesciences_platform.documents.classification.metrics import (
    MIN_BIN_COUNT,
    NO_ANSWER,
    UNCLEAR,
    Outcome,
    ReliabilityBin,
    accuracy,
    brier_score,
    confusion_counts,
    correct_count,
    expected_calibration_error,
    macro_f1,
    paired_counts,
    prediction_columns,
    reliability_bins,
    wilson_interval,
)
from lifesciences_platform.documents.classification.predictions import (
    STATUS_ANSWERED,
    STATUS_UNCLEAR,
    BaselinePrediction,
    LLMPrediction,
    PredictionFileError,
    baseline_outcomes,
    llm_outcomes,
    read_baseline_csv,
    read_llm_csv,
)
from lifesciences_platform.documents.classification.protocol import ARM_NAME

BASELINE_FILE = "baseline_predictions.csv"
LLM_PREFIX = "llm_"
HEADLINE_REPEAT = 0


@dataclass(frozen=True)
class Evaluation:
    """Everything `report` needs, read from one results folder."""

    classes: list[str]
    conditions: list[str]
    # condition -> repeat -> predictions
    baseline: dict[str, dict[int, list[BaselinePrediction]]]
    # model -> condition -> predictions
    llm: dict[str, dict[str, list[LLMPrediction]]]


def load_evaluation(directory: Path) -> Evaluation:
    """Read and cross-check the prediction files. Raises PredictionFileError."""
    classes, baseline_rows = read_baseline_csv(directory / BASELINE_FILE)
    baseline: dict[str, dict[int, list[BaselinePrediction]]] = {}
    for row in baseline_rows:
        baseline.setdefault(row.condition, {}).setdefault(row.repeat, []).append(row)
    conditions = sorted(baseline)
    reference: dict[str, dict[str, str]] = {}  # condition -> pmcid -> true label
    for condition, repeats in baseline.items():
        if HEADLINE_REPEAT not in repeats:
            raise PredictionFileError(f"{BASELINE_FILE}: condition {condition!r} has no repeat 0.")
        reference[condition] = {p.pmcid: p.true_label for p in repeats[HEADLINE_REPEAT]}
        for repeat, rows in repeats.items():
            if {p.pmcid: p.true_label for p in rows} != reference[condition] or len(rows) != len(
                reference[condition]
            ):
                raise PredictionFileError(
                    f"{BASELINE_FILE}: repeat {repeat} of {condition!r} does not hold each "
                    "document exactly once with the same label as repeat 0."
                )
    llm: dict[str, dict[str, list[LLMPrediction]]] = {}
    for path in sorted(directory.glob(f"{LLM_PREFIX}*.csv")):
        file_rows = read_llm_csv(path)
        models = {row.model for row in file_rows}
        if len(models) != 1:
            raise PredictionFileError(f"{path.name}: expected one model, found {sorted(models)}.")
        by_condition: dict[str, list[LLMPrediction]] = {}
        for file_row in file_rows:
            by_condition.setdefault(file_row.condition, []).append(file_row)
        for condition, condition_rows in by_condition.items():
            if condition not in reference:
                raise PredictionFileError(f"{path.name}: unknown condition {condition!r}.")
            if {p.pmcid: p.true_label for p in condition_rows} != reference[condition] or len(
                condition_rows
            ) != len(reference[condition]):
                raise PredictionFileError(
                    f"{path.name}: {condition!r} does not cover the baseline's documents "
                    "exactly once with the same labels."
                )
        llm[models.pop()] = by_condition
    return Evaluation(classes=classes, conditions=conditions, baseline=baseline, llm=llm)


# ---------------------------------------------------------------- small formatting helpers


def _num(value: float | None, places: int = 4) -> str:
    return "" if value is None else f"{value:.{places}f}"


def _csv(header: list[str], rows: list[list[str]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def _md_table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines)


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in name)


# ---------------------------------------------------------------- the numbers


def _headline_outcomes(evaluation: Evaluation) -> dict[tuple[str, str], list[Outcome]]:
    """(arm, condition) -> the 45 outcomes the headline numbers come from."""
    outcomes: dict[tuple[str, str], list[Outcome]] = {}
    for condition, repeats in evaluation.baseline.items():
        outcomes[(ARM_NAME, condition)] = baseline_outcomes(repeats[HEADLINE_REPEAT])
    for model, by_condition in evaluation.llm.items():
        for condition, rows in by_condition.items():
            outcomes[(model, condition)] = llm_outcomes(rows)
    return outcomes


def _ordered(outcomes: dict[tuple[str, str], list[Outcome]]) -> list[tuple[str, str]]:
    # baseline first, then models by name; conditions by name inside each arm
    return sorted(outcomes, key=lambda key: (key[0] != ARM_NAME, key[0], key[1]))


def _scope(arm: str) -> str:
    return "repeat 0 of 10 (out-of-fold)" if arm == ARM_NAME else "single run"


def results_csv(evaluation: Evaluation) -> bytes:
    outcomes = _headline_outcomes(evaluation)
    rows: list[list[str]] = []
    for arm, condition in _ordered(outcomes):
        scored = outcomes[(arm, condition)]
        right = correct_count(scored)
        low, high = wilson_interval(right, len(scored))
        rows.append(
            [
                arm,
                condition,
                _scope(arm),
                str(len(scored)),
                str(right),
                _num(accuracy(scored)),
                _num(low),
                _num(high),
                _num(macro_f1(scored, evaluation.classes)),
                str(sum(o.predicted_label in evaluation.classes for o in scored)),
                str(sum(o.predicted_label == UNCLEAR for o in scored)),
                str(sum(o.predicted_label == NO_ANSWER for o in scored)),
                _num(brier_score(scored, evaluation.classes)),
                _num(expected_calibration_error(scored, evaluation.classes)),
            ]
        )
    header = [
        "arm",
        "condition",
        "scope",
        "n",
        "correct",
        "accuracy",
        "accuracy_ci95_low",
        "accuracy_ci95_high",
        "macro_f1",
        "named_a_class",
        "unclear",
        "no_answer",
        "brier_top_label",
        "ece_5_bins",
    ]
    return _csv(header, rows)


def baseline_repeats_csv(evaluation: Evaluation) -> bytes:
    rows: list[list[str]] = []
    for condition in evaluation.conditions:
        for repeat in sorted(evaluation.baseline[condition]):
            scored = baseline_outcomes(evaluation.baseline[condition][repeat])
            rows.append(
                [
                    condition,
                    str(repeat),
                    str(correct_count(scored)),
                    _num(accuracy(scored)),
                    _num(macro_f1(scored, evaluation.classes)),
                    _num(brier_score(scored, evaluation.classes)),
                    _num(expected_calibration_error(scored, evaluation.classes)),
                ]
            )
    return _csv(
        ["condition", "repeat", "correct", "accuracy", "macro_f1", "brier_top_label", "ece_5_bins"],
        rows,
    )


def confusion_csv(evaluation: Evaluation) -> bytes:
    outcomes = _headline_outcomes(evaluation)
    rows: list[list[str]] = []
    for arm, condition in _ordered(outcomes):
        counts = confusion_counts(outcomes[(arm, condition)], evaluation.classes)
        for (true_label, predicted), count in counts.items():
            rows.append([arm, condition, true_label, predicted, str(count)])
    return _csv(["arm", "condition", "true_label", "predicted_label", "count"], rows)


def calibration_csv(evaluation: Evaluation) -> bytes:
    outcomes = _headline_outcomes(evaluation)
    rows: list[list[str]] = []
    for arm, condition in _ordered(outcomes):
        for bin_ in reliability_bins(outcomes[(arm, condition)], evaluation.classes):
            rows.append(
                [
                    arm,
                    condition,
                    _num(bin_.low, 1),
                    _num(bin_.high, 1),
                    str(bin_.count),
                    _num(bin_.mean_confidence),
                    _num(bin_.accuracy),
                ]
            )
    return _csv(
        ["arm", "condition", "bin_low", "bin_high", "count", "mean_confidence", "accuracy"], rows
    )


def comparison_csv(evaluation: Evaluation) -> bytes:
    outcomes = _headline_outcomes(evaluation)
    rows: list[list[str]] = []
    for condition in evaluation.conditions:
        first = outcomes[(ARM_NAME, condition)]
        for arm, other_condition in _ordered(outcomes):
            if arm == ARM_NAME or other_condition != condition:
                continue
            counts = paired_counts(first, outcomes[(arm, condition)])
            rows.append(
                [
                    condition,
                    ARM_NAME,
                    arm,
                    str(counts.both_correct),
                    str(counts.first_only),
                    str(counts.second_only),
                    str(counts.neither),
                ]
            )
    return _csv(
        [
            "condition",
            "first_arm",
            "second_arm",
            "both_correct",
            "first_only_correct",
            "second_only_correct",
            "neither_correct",
        ],
        rows,
    )


def per_fold_csv(evaluation: Evaluation) -> bytes:
    """Accuracy on each test fold of repeat 0, for every arm (nine papers or so each)."""
    outcomes = _headline_outcomes(evaluation)
    rows: list[list[str]] = []
    for condition in evaluation.conditions:
        fold_of = {p.pmcid: p.fold for p in evaluation.baseline[condition][HEADLINE_REPEAT]}
        for arm, arm_condition in _ordered(outcomes):
            if arm_condition != condition:
                continue
            for fold in sorted(set(fold_of.values())):
                members = [o for o in outcomes[(arm, condition)] if fold_of[o.pmcid] == fold]
                rows.append(
                    [
                        condition,
                        str(fold),
                        arm,
                        str(len(members)),
                        str(correct_count(members)),
                        _num(accuracy(members)),
                    ]
                )
    return _csv(["condition", "fold", "arm", "n", "correct", "accuracy"], rows)


def llm_runs_csv(evaluation: Evaluation) -> bytes:
    rows: list[list[str]] = []
    for model in sorted(evaluation.llm):
        for condition in sorted(evaluation.llm[model]):
            predictions = evaluation.llm[model][condition]
            known_costs = [p.cost_eur for p in predictions if p.cost_eur is not None]
            rows.append(
                [
                    model,
                    condition,
                    ";".join(sorted({p.prompt_ref for p in predictions})),
                    ";".join(sorted({p.prompt_sha256 for p in predictions})),
                    str(len(predictions)),
                    str(sum(p.status == STATUS_ANSWERED for p in predictions)),
                    str(sum(p.status == STATUS_UNCLEAR for p in predictions)),
                    str(
                        sum(p.status not in (STATUS_ANSWERED, STATUS_UNCLEAR) for p in predictions)
                    ),
                    str(sum(p.cache_hit for p in predictions)),
                    f"{sum(known_costs, Decimal(0)):.6f}",
                ]
            )
    return _csv(
        [
            "model",
            "condition",
            "prompt_ref",
            "prompt_sha256",
            "documents",
            "answered",
            "unclear",
            "no_answer",
            "cache_hits",
            "cost_eur_of_answers_in_file",
        ],
        rows,
    )


# ---------------------------------------------------------------- figures


def calibration_svg(title: str, bins: list[ReliabilityBin]) -> str:
    """A reliability diagram. Circle area grows with the number of answers in the bin;
    hollow circles have fewer than MIN_BIN_COUNT answers, so their height is a handful
    of papers."""
    left, top, size = 60.0, 40.0, 280.0

    def x(value: float) -> float:
        return left + value * size

    def y(value: float) -> float:
        return top + (1 - value) * size

    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="400" '
        'viewBox="0 0 400 400" role="img" font-family="sans-serif" font-size="11">',
        f"<title>{escape(title)}</title>",
    ]
    described = "; ".join(
        f"confidence {b.low:.1f} to {b.high:.1f}: {b.count} answers"
        + (
            f", mean confidence {b.mean_confidence:.3f}, accuracy {b.accuracy:.3f}"
            if b.count and b.mean_confidence is not None and b.accuracy is not None
            else ""
        )
        for b in bins
    )
    parts.append(f"<desc>{escape('Reliability diagram. ' + described)}</desc>")
    parts.append('<rect width="400" height="400" fill="white"/>')
    for tick in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0):
        parts.append(
            f'<line x1="{x(tick):.1f}" y1="{y(0):.1f}" x2="{x(tick):.1f}" y2="{y(1):.1f}" '
            'stroke="#dddddd"/>'
        )
        parts.append(
            f'<line x1="{x(0):.1f}" y1="{y(tick):.1f}" x2="{x(1):.1f}" y2="{y(tick):.1f}" '
            'stroke="#dddddd"/>'
        )
        parts.append(
            f'<text x="{x(tick):.1f}" y="{y(0) + 16:.1f}" text-anchor="middle">{tick:.1f}</text>'
        )
        parts.append(
            f'<text x="{x(0) - 8:.1f}" y="{y(tick) + 4:.1f}" text-anchor="end">{tick:.1f}</text>'
        )
    parts.append(
        f'<line x1="{x(0):.1f}" y1="{y(0):.1f}" x2="{x(1):.1f}" y2="{y(1):.1f}" '
        'stroke="#888888" stroke-dasharray="5 4"/>'
    )
    parts.append(
        f'<text x="{left + size / 2:.1f}" y="{y(0) + 36:.1f}" text-anchor="middle">'
        "mean stated confidence in the bin</text>"
    )
    parts.append(
        f'<text transform="translate(16 {top + size / 2:.1f}) rotate(-90)" '
        'text-anchor="middle">accuracy in the bin</text>'
    )
    parts.append(f'<text x="{left:.1f}" y="22" font-size="13">{escape(title)}</text>')
    for b in bins:
        if b.count == 0 or b.mean_confidence is None or b.accuracy is None:
            continue
        radius = 3.0 + 2.5 * sqrt(b.count)
        fill = "#1f5fa8" if b.count >= MIN_BIN_COUNT else "white"
        parts.append(
            f'<circle cx="{x(b.mean_confidence):.1f}" cy="{y(b.accuracy):.1f}" r="{radius:.1f}" '
            f'fill="{fill}" stroke="#1f5fa8" stroke-width="2"/>'
        )
        parts.append(
            f'<text x="{x(b.mean_confidence) + radius + 3:.1f}" y="{y(b.accuracy) + 4:.1f}">'
            f"n={b.count}</text>"
        )
    parts.append(
        f'<text x="{left:.1f}" y="392" font-size="10">dashed line = perfect calibration; '
        f"hollow = fewer than {MIN_BIN_COUNT} answers</text>"
    )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def figures(evaluation: Evaluation) -> dict[str, bytes]:
    outcomes = _headline_outcomes(evaluation)
    files: dict[str, bytes] = {}
    for arm, condition in _ordered(outcomes):
        bins = reliability_bins(outcomes[(arm, condition)], evaluation.classes)
        title = f"Calibration: {arm}, {condition}"
        name = f"figures/calibration_{_safe(arm)}_{_safe(condition)}.svg"
        files[name] = calibration_svg(title, bins).encode("utf-8")
    return files


# ---------------------------------------------------------------- markdown tables


def _spread(values: list[float]) -> str:
    return f"{sum(values) / len(values):.3f} ({min(values):.3f} to {max(values):.3f})"


def markdown_tables(evaluation: Evaluation) -> str:
    outcomes = _headline_outcomes(evaluation)
    classes = evaluation.classes
    sections: list[str] = []

    rows = []
    for arm, condition in _ordered(outcomes):
        scored = outcomes[(arm, condition)]
        right = correct_count(scored)
        low, high = wilson_interval(right, len(scored))
        rows.append(
            [
                arm,
                condition,
                _scope(arm),
                f"{right}/{len(scored)}",
                f"{accuracy(scored):.3f} ({low:.3f} to {high:.3f})",
                f"{macro_f1(scored, classes):.3f}",
                str(sum(o.predicted_label == UNCLEAR for o in scored)),
                str(sum(o.predicted_label == NO_ANSWER for o in scored)),
            ]
        )
    sections.append(
        "### Headline\n\n"
        + _md_table(
            [
                "Arm",
                "Condition",
                "Scope",
                "Correct",
                "Accuracy (95% Wilson interval)",
                "Macro F1",
                "unclear",
                "no answer",
            ],
            rows,
        )
    )

    rows = []
    for condition in evaluation.conditions:
        scored_repeats = [
            baseline_outcomes(evaluation.baseline[condition][repeat])
            for repeat in sorted(evaluation.baseline[condition])
        ]
        briers = [brier_score(s, classes) for s in scored_repeats]
        eces = [expected_calibration_error(s, classes) for s in scored_repeats]
        rows.append(
            [
                condition,
                str(len(scored_repeats)),
                _spread([accuracy(s) for s in scored_repeats]),
                _spread([macro_f1(s, classes) for s in scored_repeats]),
                _spread([b for b in briers if b is not None]),
                _spread([e for e in eces if e is not None]),
            ]
        )
    sections.append(
        "### Baseline spread over repeats (mean, with minimum to maximum)\n\n"
        + _md_table(
            ["Condition", "Repeats", "Accuracy", "Macro F1", "Brier (top label)", "ECE (5 bins)"],
            rows,
        )
    )

    columns = prediction_columns(classes)
    for arm, condition in _ordered(outcomes):
        counts = confusion_counts(outcomes[(arm, condition)], classes)
        rows = [[f"true {t}", *(str(counts[(t, p)]) for p in columns)] for t in classes]
        sections.append(
            f"### Confusion matrix: {arm}, {condition}\n\n"
            + _md_table(["", *(f"predicted {p}" for p in columns)], rows)
        )

    for arm, condition in _ordered(outcomes):
        bins = reliability_bins(outcomes[(arm, condition)], classes)
        rows = [
            [
                f"{b.low:.1f} to {b.high:.1f}",
                str(b.count) + (" (few)" if 0 < b.count < MIN_BIN_COUNT else ""),
                _num(b.mean_confidence, 3),
                _num(b.accuracy, 3),
            ]
            for b in bins
        ]
        sections.append(
            f"### Calibration: {arm}, {condition}\n\n"
            + _md_table(["Stated confidence", "Answers", "Mean confidence", "Accuracy"], rows)
        )

    rows = []
    for condition in evaluation.conditions:
        first = outcomes[(ARM_NAME, condition)]
        for arm, other_condition in _ordered(outcomes):
            if arm == ARM_NAME or other_condition != condition:
                continue
            pair = paired_counts(first, outcomes[(arm, condition)])
            rows.append(
                [
                    condition,
                    arm,
                    str(pair.both_correct),
                    str(pair.first_only),
                    str(pair.second_only),
                    str(pair.neither),
                ]
            )
    if rows:
        sections.append(
            "### Who is right where (baseline repeat 0 against each LLM)\n\n"
            + _md_table(
                [
                    "Condition",
                    "LLM",
                    "Both right",
                    f"Only {ARM_NAME} right",
                    "Only LLM right",
                    "Neither",
                ],
                rows,
            )
        )
    return "\n\n".join(sections) + "\n"


# ---------------------------------------------------------------- everything


def build_report(directory: Path) -> dict[str, bytes]:
    """Every generated file, keyed by its path relative to `directory`."""
    evaluation = load_evaluation(directory)
    files: dict[str, bytes] = {
        "results.csv": results_csv(evaluation),
        "baseline_repeats.csv": baseline_repeats_csv(evaluation),
        "confusion.csv": confusion_csv(evaluation),
        "calibration.csv": calibration_csv(evaluation),
        "comparison.csv": comparison_csv(evaluation),
        "per_fold.csv": per_fold_csv(evaluation),
        "tables.md": markdown_tables(evaluation).encode("utf-8"),
    }
    if evaluation.llm:
        files["runs_llm.csv"] = llm_runs_csv(evaluation)
    files.update(figures(evaluation))
    return files
