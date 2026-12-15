"""Classification metrics, written out so every definition is visible (ADR 0024).

Pure functions on `Outcome` lists; no scikit-learn, so the report can be rebuilt from the
committed prediction files with nothing but the standard library.

Definitions that matter when the numbers are read:

- A prediction that is not the true class is wrong, whatever it is. That includes
  `unclear` (the model declined to choose) and `no answer` (a refusal, a cut-off or an
  invalid answer). They are counted in the denominator, never dropped.
- Precision, recall and F1 of a class with no predictions or no true members are 0.0, not
  skipped, so a classifier cannot raise its macro F1 by never predicting a class.
- Calibration looks only at answers that name a class and carry a confidence. Brier is the
  mean squared gap between the stated confidence of the chosen label and whether it was
  right ("top-label Brier"). ECE is the count-weighted mean gap between mean confidence and
  accuracy over the bins.
"""

import itertools
import math
from dataclasses import dataclass

UNCLEAR = "unclear"
NO_ANSWER = "no answer"

# Equal-width bins of stated confidence; the last one includes 1.0.
DEFAULT_BIN_EDGES = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)
# A bin with fewer answers than this is flagged: its accuracy is a handful of papers.
MIN_BIN_COUNT = 5


@dataclass(frozen=True)
class Outcome:
    """One document's result: the true class and what a classifier said about it."""

    pmcid: str
    true_label: str
    predicted_label: str  # one of the classes, UNCLEAR or NO_ANSWER
    confidence: float | None  # of predicted_label; None when there is no usable answer


@dataclass(frozen=True)
class ReliabilityBin:
    low: float
    high: float
    count: int
    mean_confidence: float | None  # None when the bin is empty
    accuracy: float | None


@dataclass(frozen=True)
class PairedCounts:
    """Two classifiers on the same documents: who was right where."""

    both_correct: int
    first_only: int
    second_only: int
    neither: int


def _require_outcomes(outcomes: list[Outcome]) -> None:
    if not outcomes:
        raise ValueError("No outcomes to score.")


def correct_count(outcomes: list[Outcome]) -> int:
    return sum(outcome.predicted_label == outcome.true_label for outcome in outcomes)


def accuracy(outcomes: list[Outcome]) -> float:
    _require_outcomes(outcomes)
    return correct_count(outcomes) / len(outcomes)


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion (z = 1.96).

    Chosen over the normal approximation because it stays inside [0, 1] and behaves at
    45 of 45, where the normal interval collapses to a single point.
    """
    if total <= 0 or not 0 <= successes <= total:
        raise ValueError(f"Need 0 <= successes <= total and total > 0; got {successes}/{total}.")
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


def precision_recall_f1(outcomes: list[Outcome], label: str) -> tuple[float, float, float]:
    """Precision, recall and F1 of one class; 0.0 where a denominator is zero."""
    true_positive = sum(o.true_label == label and o.predicted_label == label for o in outcomes)
    predicted = sum(o.predicted_label == label for o in outcomes)
    actual = sum(o.true_label == label for o in outcomes)
    precision = true_positive / predicted if predicted else 0.0
    recall = true_positive / actual if actual else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def macro_f1(outcomes: list[Outcome], classes: list[str]) -> float:
    """Unweighted mean of the per-class F1 over `classes`."""
    _require_outcomes(outcomes)
    return sum(precision_recall_f1(outcomes, label)[2] for label in classes) / len(classes)


def prediction_columns(classes: list[str]) -> list[str]:
    """The columns of a confusion matrix: every class, then the two ways to not choose one."""
    return [*classes, UNCLEAR, NO_ANSWER]


def confusion_counts(outcomes: list[Outcome], classes: list[str]) -> dict[tuple[str, str], int]:
    """Counts keyed by (true class, predicted label), every cell present, zeros included."""
    counts = {(t, p): 0 for t in classes for p in prediction_columns(classes)}
    for outcome in outcomes:
        key = (outcome.true_label, outcome.predicted_label)
        if key not in counts:
            raise ValueError(
                f"Outcome {outcome.pmcid}: unknown true or predicted label {key!r} "
                f"for classes {classes}."
            )
        counts[key] += 1
    return counts


def _confident_answers(outcomes: list[Outcome], classes: list[str]) -> list[Outcome]:
    return [o for o in outcomes if o.predicted_label in classes and o.confidence is not None]


def reliability_bins(
    outcomes: list[Outcome],
    classes: list[str],
    edges: tuple[float, ...] = DEFAULT_BIN_EDGES,
) -> list[ReliabilityBin]:
    """Per bin: how many answers, their mean stated confidence and their accuracy."""
    answers = _confident_answers(outcomes, classes)
    bins: list[ReliabilityBin] = []
    for index, (low, high) in enumerate(itertools.pairwise(edges)):
        last = index == len(edges) - 2
        members = [
            o
            for o in answers
            if o.confidence is not None
            and (low <= o.confidence < high or (last and o.confidence == high))
        ]
        if not members:
            bins.append(ReliabilityBin(low, high, 0, None, None))
            continue
        confidences = [o.confidence for o in members if o.confidence is not None]
        bins.append(
            ReliabilityBin(
                low=low,
                high=high,
                count=len(members),
                mean_confidence=sum(confidences) / len(members),
                accuracy=correct_count(members) / len(members),
            )
        )
    return bins


def brier_score(outcomes: list[Outcome], classes: list[str]) -> float | None:
    """Top-label Brier score over confident answers; None if there are none."""
    answers = _confident_answers(outcomes, classes)
    if not answers:
        return None
    return sum(
        ((o.confidence or 0.0) - (o.predicted_label == o.true_label)) ** 2 for o in answers
    ) / len(answers)


def expected_calibration_error(
    outcomes: list[Outcome],
    classes: list[str],
    edges: tuple[float, ...] = DEFAULT_BIN_EDGES,
) -> float | None:
    """Count-weighted mean |accuracy - confidence| over the bins; None if no answers."""
    bins = reliability_bins(outcomes, classes, edges)
    total = sum(b.count for b in bins)
    if total == 0:
        return None
    return sum(
        b.count / total * abs((b.accuracy or 0.0) - (b.mean_confidence or 0.0))
        for b in bins
        if b.count
    )


def paired_counts(first: list[Outcome], second: list[Outcome]) -> PairedCounts:
    """Who is right where, for two classifiers over the same documents.

    Raises ValueError if the two lists do not hold the same documents with the same labels.
    """
    first_by_id = {o.pmcid: o for o in first}
    second_by_id = {o.pmcid: o for o in second}
    if len(first_by_id) != len(first) or len(second_by_id) != len(second):
        raise ValueError("A document appears twice in one list.")
    if first_by_id.keys() != second_by_id.keys():
        raise ValueError("The two lists do not cover the same documents.")
    both = first_only = second_only = neither = 0
    for pmcid, a in first_by_id.items():
        b = second_by_id[pmcid]
        if a.true_label != b.true_label:
            raise ValueError(f"Document {pmcid} has two different true labels.")
        a_right = a.predicted_label == a.true_label
        b_right = b.predicted_label == b.true_label
        if a_right and b_right:
            both += 1
        elif a_right:
            first_only += 1
        elif b_right:
            second_only += 1
        else:
            neither += 1
    return PairedCounts(both, first_only, second_only, neither)
