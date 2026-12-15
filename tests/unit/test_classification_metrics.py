"""Classification metrics against values worked out by hand (ADR 0024)."""

import pytest

from lifesciences_platform.documents.classification.metrics import (
    NO_ANSWER,
    UNCLEAR,
    Outcome,
    accuracy,
    brier_score,
    confusion_counts,
    expected_calibration_error,
    macro_f1,
    paired_counts,
    precision_recall_f1,
    reliability_bins,
    wilson_interval,
)

CLASSES = ["a", "b"]


def outcome(pmcid: str, true: str, predicted: str, confidence: float | None = None) -> Outcome:
    return Outcome(pmcid, true, predicted, confidence)


def small_set() -> list[Outcome]:
    # true a, a, b, b; predicted a, b, b, b
    return [
        outcome("1", "a", "a"),
        outcome("2", "a", "b"),
        outcome("3", "b", "b"),
        outcome("4", "b", "b"),
    ]


def test_accuracy_and_macro_f1_match_hand_calculation() -> None:
    outcomes = small_set()

    assert accuracy(outcomes) == pytest.approx(0.75)
    # class a: precision 1/1, recall 1/2, F1 2/3. class b: precision 2/3, recall 2/2, F1 4/5.
    assert precision_recall_f1(outcomes, "a") == pytest.approx((1.0, 0.5, 2 / 3))
    assert precision_recall_f1(outcomes, "b") == pytest.approx((2 / 3, 1.0, 0.8))
    assert macro_f1(outcomes, CLASSES) == pytest.approx((2 / 3 + 0.8) / 2)


def test_unclear_and_no_answer_are_wrong_and_stay_in_the_denominator() -> None:
    outcomes = [
        outcome("1", "a", "a"),
        outcome("2", "a", UNCLEAR),
        outcome("3", "b", NO_ANSWER),
        outcome("4", "b", "b"),
    ]

    assert accuracy(outcomes) == 0.5
    # a: precision 1/1, recall 1/2 -> 2/3. b: precision 1/1, recall 1/2 -> 2/3.
    assert macro_f1(outcomes, CLASSES) == pytest.approx(2 / 3)


def test_a_class_that_is_never_predicted_scores_zero_instead_of_being_skipped() -> None:
    outcomes = [outcome("1", "a", "a"), outcome("2", "b", "a")]

    assert precision_recall_f1(outcomes, "b") == (0.0, 0.0, 0.0)
    # a: precision 1/2, recall 1/1 -> 2/3. b: 0. Macro = 1/3, not 2/3.
    assert macro_f1(outcomes, CLASSES) == pytest.approx(1 / 3)


def test_scoring_nothing_is_an_error_not_a_zero() -> None:
    with pytest.raises(ValueError, match="No outcomes"):
        accuracy([])
    with pytest.raises(ValueError, match="No outcomes"):
        macro_f1([], CLASSES)


def test_wilson_interval_values_and_limits() -> None:
    low, high = wilson_interval(45, 45)
    assert low == pytest.approx(45 / (45 + 1.96**2), abs=1e-9)
    assert high == pytest.approx(1.0, abs=1e-9)

    low, high = wilson_interval(44, 45)
    assert (low, high) == pytest.approx((0.884, 0.996), abs=1e-3)

    low, high = wilson_interval(0, 10)
    assert low == 0.0
    assert 0.0 < high < 0.35

    with pytest.raises(ValueError):
        wilson_interval(5, 4)
    with pytest.raises(ValueError):
        wilson_interval(0, 0)


def test_confusion_counts_have_every_cell_and_count_each_way_of_not_choosing() -> None:
    outcomes = [
        outcome("1", "a", "a"),
        outcome("2", "a", "b"),
        outcome("3", "b", UNCLEAR),
        outcome("4", "b", NO_ANSWER),
        outcome("5", "b", "b"),
    ]

    counts = confusion_counts(outcomes, CLASSES)

    assert counts[("a", "a")] == 1
    assert counts[("a", "b")] == 1
    assert counts[("b", "b")] == 1
    assert counts[("b", UNCLEAR)] == 1
    assert counts[("b", NO_ANSWER)] == 1
    assert counts[("a", UNCLEAR)] == 0
    assert sum(counts.values()) == len(outcomes)
    assert len(counts) == 2 * 4


def test_confusion_counts_refuse_an_unknown_label() -> None:
    with pytest.raises(ValueError, match="unknown"):
        confusion_counts([outcome("1", "a", "c")], CLASSES)


def calibration_set() -> list[Outcome]:
    return [
        outcome("1", "a", "b", 0.55),  # wrong
        outcome("2", "a", "a", 0.65),
        outcome("3", "b", "b", 0.65),
        outcome("4", "a", "a", 0.95),
        outcome("5", "b", "b", 1.0),  # 1.0 belongs to the last bin
        outcome("6", "a", UNCLEAR, 0.9),  # not a class: left out of calibration
        outcome("7", "b", NO_ANSWER, None),
    ]


def test_reliability_bins_group_by_stated_confidence() -> None:
    bins = reliability_bins(calibration_set(), CLASSES)

    assert [b.count for b in bins] == [0, 0, 1, 2, 2]
    assert bins[0].mean_confidence is None and bins[0].accuracy is None
    assert bins[2].mean_confidence == pytest.approx(0.55)
    assert bins[2].accuracy == 0.0
    assert bins[3].accuracy == 1.0
    assert bins[4].mean_confidence == pytest.approx(0.975)
    assert (bins[4].low, bins[4].high) == (0.8, 1.0)


def test_brier_and_ece_match_hand_calculation() -> None:
    # Brier: (0.55^2 + 0.35^2 + 0.35^2 + 0.05^2 + 0^2) / 5 = 0.11
    assert brier_score(calibration_set(), CLASSES) == pytest.approx(0.11)
    # ECE: 1/5 * |0 - 0.55| + 2/5 * |1 - 0.65| + 2/5 * |1 - 0.975| = 0.26
    assert expected_calibration_error(calibration_set(), CLASSES) == pytest.approx(0.26)


def test_calibration_is_none_when_nothing_has_a_confidence() -> None:
    outcomes = [outcome("1", "a", UNCLEAR), outcome("2", "b", NO_ANSWER)]

    assert brier_score(outcomes, CLASSES) is None
    assert expected_calibration_error(outcomes, CLASSES) is None
    assert all(b.count == 0 for b in reliability_bins(outcomes, CLASSES))


def test_paired_counts_say_who_is_right_where() -> None:
    first = [outcome("1", "a", "a"), outcome("2", "a", "a"), outcome("3", "b", "a")]
    second = [outcome("1", "a", "a"), outcome("2", "a", "b"), outcome("3", "b", "a")]

    counts = paired_counts(first, second)

    assert (counts.both_correct, counts.first_only, counts.second_only, counts.neither) == (
        1,
        1,
        0,
        1,
    )


def test_paired_counts_refuse_different_documents_or_labels() -> None:
    with pytest.raises(ValueError, match="same documents"):
        paired_counts([outcome("1", "a", "a")], [outcome("2", "a", "a")])
    with pytest.raises(ValueError, match="different true labels"):
        paired_counts([outcome("1", "a", "a")], [outcome("1", "b", "a")])
    with pytest.raises(ValueError, match="twice"):
        paired_counts([outcome("1", "a", "a"), outcome("1", "a", "a")], [outcome("1", "a", "a")])
