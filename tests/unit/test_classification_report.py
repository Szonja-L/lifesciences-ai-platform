"""Prediction files in, results out: the report on small hand-made predictions (ADR 0024).

Documents here are made up. Every expected number is worked out by hand in the comments.
"""

import csv
import io
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

import pytest

from lifesciences_platform.documents.classification.metrics import ReliabilityBin
from lifesciences_platform.documents.classification.predictions import (
    BASELINE_FIELDS,
    STATUS_ANSWERED,
    STATUS_REFUSED,
    STATUS_UNCLEAR,
    BaselinePrediction,
    LLMPrediction,
    PredictionFileError,
    baseline_csv,
    llm_csv,
    read_baseline_csv,
    read_llm_csv,
)
from lifesciences_platform.documents.classification.report import (
    BASELINE_FILE,
    build_report,
    calibration_svg,
    load_evaluation,
)

CLASSES = ["a", "b"]
TRUE = {f"PMC{n}": ("a" if n < 5 else "b") for n in range(10)}  # PMC0-4 are a, PMC5-9 are b
CONDITION = "as_selected"
MODEL = "model-1"


def baseline_rows(repeat: int, wrong: set[str]) -> list[BaselinePrediction]:
    rows = []
    for index, (pmcid, true) in enumerate(TRUE.items()):
        predicted = ("b" if true == "a" else "a") if pmcid in wrong else true
        confidence = 0.7 if predicted == "a" else 0.6
        probabilities = (
            (confidence, 1 - confidence) if predicted == "a" else (1 - confidence, confidence)
        )
        rows.append(
            BaselinePrediction(CONDITION, repeat, index % 5, pmcid, true, predicted, probabilities)
        )
    return rows


def llm_row(
    pmcid: str, status: str, label: str, confidence: float | None, **kw: object
) -> LLMPrediction:
    values: dict[str, object] = {
        "condition": CONDITION,
        "pmcid": pmcid,
        "true_label": TRUE[pmcid],
        "status": status,
        "predicted_label": label,
        "confidence": confidence,
        "model": MODEL,
        "prompt_ref": "doc_topic@v1",
        "prompt_sha256": "0" * 64,
        "cache_hit": False,
        "request_id": "req_1",
        "cost_eur": Decimal("0.0001"),
    }
    values.update(kw)
    return LLMPrediction(**values)  # type: ignore[arg-type]


def llm_rows() -> list[LLMPrediction]:
    rows = []
    for pmcid, true in TRUE.items():
        rows.append(llm_row(pmcid, STATUS_ANSWERED, true, 0.95))
    rows[0] = llm_row("PMC0", STATUS_ANSWERED, "b", 0.9)  # wrong
    rows[1] = llm_row("PMC1", STATUS_UNCLEAR, "unclear", 0.4)  # declined to choose
    rows[7] = llm_row(
        "PMC7", STATUS_REFUSED, "", None, request_id="", cost_eur=None
    )  # refused: no label
    return rows


def write_results(
    directory: Path, *, repeat_zero_wrong: set[str], llm: list[LLMPrediction] | None
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    rows = baseline_rows(0, repeat_zero_wrong) + baseline_rows(1, {"PMC0", "PMC1", "PMC5"})
    (directory / BASELINE_FILE).write_bytes(baseline_csv(rows, CLASSES))
    if llm is not None:
        (directory / f"llm_{MODEL}.csv").write_bytes(llm_csv(llm))


def read_csv(content: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(content.decode("utf-8"))))


def test_prediction_files_round_trip(tmp_path: Path) -> None:
    write_results(tmp_path, repeat_zero_wrong={"PMC2"}, llm=llm_rows())

    classes, baseline = read_baseline_csv(tmp_path / BASELINE_FILE)
    llm = read_llm_csv(tmp_path / f"llm_{MODEL}.csv")

    assert classes == CLASSES
    assert len(baseline) == 20
    expected = baseline_rows(0, {"PMC2"})
    assert [(p.pmcid, p.fold, p.predicted_label) for p in baseline[:10]] == [
        (p.pmcid, p.fold, p.predicted_label) for p in expected
    ]
    assert baseline[0].probabilities == pytest.approx(expected[0].probabilities, abs=1e-6)
    assert llm == llm_rows()


def test_the_headline_numbers_match_hand_calculation(tmp_path: Path) -> None:
    # Baseline repeat 0: PMC2 (true a) predicted b -> 9/10 correct.
    #   a: tp 4, predicted 4, actual 5 -> P 1, R .8, F1 8/9. b: tp 5, predicted 6, actual 5 ->
    #   P 5/6, R 1, F1 10/11. Macro F1 = (8/9 + 10/11) / 2 = 0.8990.
    # LLM: PMC0 wrong, PMC1 unclear, PMC7 no answer -> 7/10 correct, 1 unclear, 1 no answer.
    write_results(tmp_path, repeat_zero_wrong={"PMC2"}, llm=llm_rows())

    files = build_report(tmp_path)
    results = {(r["arm"], r["condition"]): r for r in read_csv(files["results.csv"])}

    baseline = results[("tfidf-logreg", CONDITION)]
    assert (baseline["n"], baseline["correct"], baseline["accuracy"]) == ("10", "9", "0.9000")
    assert baseline["macro_f1"] == "0.8990"
    assert baseline["scope"].startswith("repeat 0")
    llm = results[(MODEL, CONDITION)]
    assert (llm["n"], llm["correct"], llm["accuracy"]) == ("10", "7", "0.7000")
    assert (llm["unclear"], llm["no_answer"], llm["named_a_class"]) == ("1", "1", "8")
    assert llm["scope"] == "single run"
    assert float(llm["accuracy_ci95_low"]) < 0.7 < float(llm["accuracy_ci95_high"])


def test_the_spread_over_repeats_comes_from_every_repeat(tmp_path: Path) -> None:
    write_results(tmp_path, repeat_zero_wrong={"PMC2"}, llm=None)

    repeats = read_csv(build_report(tmp_path)["baseline_repeats.csv"])

    assert [(r["repeat"], r["correct"]) for r in repeats] == [("0", "9"), ("1", "7")]


def test_comparison_confusion_and_folds(tmp_path: Path) -> None:
    write_results(tmp_path, repeat_zero_wrong={"PMC2"}, llm=llm_rows())

    files = build_report(tmp_path)

    # Baseline right except PMC2; LLM right except PMC0, PMC1, PMC7.
    # Both: 10 - {0,1,2,7} = 6; baseline only: PMC0, PMC1, PMC7 = 3; LLM only: PMC2 = 1.
    [pair] = read_csv(files["comparison.csv"])
    assert (
        pair["both_correct"],
        pair["first_only_correct"],
        pair["second_only_correct"],
        pair["neither_correct"],
    ) == ("6", "3", "1", "0")
    confusion = {
        (r["arm"], r["true_label"], r["predicted_label"]): int(r["count"])
        for r in read_csv(files["confusion.csv"])
    }
    assert confusion[(MODEL, "a", "unclear")] == 1
    assert confusion[(MODEL, "b", "no answer")] == 1
    assert confusion[("tfidf-logreg", "a", "b")] == 1
    folds = [r for r in read_csv(files["per_fold.csv"]) if r["arm"] == "tfidf-logreg"]
    assert [r["n"] for r in folds] == ["2"] * 5
    assert sum(int(r["correct"]) for r in folds) == 9


def test_llm_runs_file_sums_only_the_costs_it_knows(tmp_path: Path) -> None:
    write_results(tmp_path, repeat_zero_wrong=set(), llm=llm_rows())

    [run] = read_csv(build_report(tmp_path)["runs_llm.csv"])

    assert run["documents"] == "10" and run["answered"] == "8" and run["unclear"] == "1"
    assert run["no_answer"] == "1"
    assert Decimal(run["cost_eur_of_answers_in_file"]) == Decimal("0.0009")  # 9 known costs


def test_the_report_is_the_same_bytes_every_time(tmp_path: Path) -> None:
    write_results(tmp_path, repeat_zero_wrong={"PMC2"}, llm=llm_rows())

    assert build_report(tmp_path) == build_report(tmp_path)


def test_the_reports_own_files_are_not_read_back_as_predictions(tmp_path: Path) -> None:
    write_results(tmp_path, repeat_zero_wrong={"PMC2"}, llm=llm_rows())
    first = build_report(tmp_path)
    for name, content in first.items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    assert build_report(tmp_path) == first


def test_without_llm_files_only_the_baseline_is_reported(tmp_path: Path) -> None:
    write_results(tmp_path, repeat_zero_wrong=set(), llm=None)

    files = build_report(tmp_path)

    assert "runs_llm.csv" not in files
    assert read_csv(files["comparison.csv"]) == []
    assert "figures/calibration_tfidf-logreg_as_selected.svg" in files


def test_a_calibration_figure_is_well_formed_svg_with_a_text_description() -> None:
    bins = [
        ReliabilityBin(0.0, 0.2, 0, None, None),
        ReliabilityBin(0.2, 0.4, 0, None, None),
        ReliabilityBin(0.4, 0.6, 3, 0.55, 0.667),
        ReliabilityBin(0.6, 0.8, 0, None, None),
        ReliabilityBin(0.8, 1.0, 12, 0.95, 0.9),
    ]

    svg = calibration_svg("Calibration: <arm> & more", bins)

    root = ET.fromstring(svg)  # raises if it is not well-formed XML
    ns = "{http://www.w3.org/2000/svg}"
    assert root.find(f"{ns}title") is not None
    assert "12 answers" in (root.findtext(f"{ns}desc") or "")
    circles = root.findall(f"{ns}circle")
    assert [c.get("fill") for c in circles] == ["white", "#1f5fa8"]  # 3 answers is hollow


def test_missing_or_bad_files_are_clear_errors(tmp_path: Path) -> None:
    with pytest.raises(PredictionFileError, match="Cannot read"):
        build_report(tmp_path)

    (tmp_path / BASELINE_FILE).write_text("condition,repeat\n", encoding="utf-8")
    with pytest.raises(PredictionFileError, match="lacks the column"):
        build_report(tmp_path)

    header = ",".join([*BASELINE_FIELDS, "p_a", "p_b"])
    (tmp_path / BASELINE_FILE).write_text(header + "\n", encoding="utf-8")
    with pytest.raises(PredictionFileError, match="no rows"):
        build_report(tmp_path)


def test_an_llm_file_that_does_not_match_the_baseline_documents_is_refused(
    tmp_path: Path,
) -> None:
    write_results(tmp_path, repeat_zero_wrong=set(), llm=llm_rows()[:-1])

    with pytest.raises(PredictionFileError, match="does not cover"):
        load_evaluation(tmp_path)


def test_an_llm_file_with_two_models_is_refused(tmp_path: Path) -> None:
    mixed = llm_rows()
    mixed[0] = llm_row("PMC0", STATUS_ANSWERED, "a", 0.9, model="model-2")
    write_results(tmp_path, repeat_zero_wrong=set(), llm=mixed)

    with pytest.raises(PredictionFileError, match="one model"):
        load_evaluation(tmp_path)


def test_repeats_that_disagree_about_the_documents_are_refused(tmp_path: Path) -> None:
    rows = baseline_rows(0, set()) + baseline_rows(1, set())[:-1]
    (tmp_path / BASELINE_FILE).write_bytes(baseline_csv(rows, CLASSES))

    with pytest.raises(PredictionFileError, match="exactly once"):
        load_evaluation(tmp_path)


def test_an_unknown_status_or_out_of_range_confidence_is_refused(tmp_path: Path) -> None:
    write_results(tmp_path, repeat_zero_wrong=set(), llm=llm_rows())
    path = tmp_path / f"llm_{MODEL}.csv"
    good = path.read_text(encoding="utf-8")

    path.write_text(good.replace(",answered,", ",maybe,", 1), encoding="utf-8")
    with pytest.raises(PredictionFileError, match="unknown status"):
        read_llm_csv(path)

    path.write_text(good.replace(",0.9500,", ",1.9500,", 1), encoding="utf-8")
    with pytest.raises(PredictionFileError, match="outside 0 to 1"):
        read_llm_csv(path)
