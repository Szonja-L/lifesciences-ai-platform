"""The dashboard's loader: reads the committed results, and says plainly what is wrong.

The damaged copies are made from the committed files in a temporary folder, one change at a
time. No test asserts a KPI value: the figures belong to the committed files and the freshness
test of task 5.3; these tests check that the loader reads them and refuses what it cannot read.
"""

import csv
import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import kpi_data
from kpi_data import (
    COMPARISON_FILE,
    HUMAN_COMPARISONS,
    LEVELS,
    MISMATCHES_FILE,
    NOT_MEASURABLE,
    PROCESSING_FILE,
    RESULTS_FILE,
    SCENARIOS,
    KpiDataError,
    load_kpi_data,
)

KPIS_PAGE = Path(__file__).parents[2] / "docs" / "evaluation" / "kpis.md"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """A copy of the committed KPI files that a test may damage."""
    for name in (RESULTS_FILE, COMPARISON_FILE, MISMATCHES_FILE, PROCESSING_FILE):
        shutil.copy(kpi_data.DEFAULT_DIR / name, tmp_path / name)
    return tmp_path


def edit_csv(
    path: Path,
    change: Callable[[list[dict[str, str]]], list[dict[str, str]]],
    drop_column: str | None = None,
) -> None:
    with path.open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        fields = [name for name in reader.fieldnames or [] if name != drop_column]
        rows = change(list(reader))
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def edit_json(path: Path, change: Callable[[dict[str, Any]], None]) -> None:
    raw = json.loads(path.read_text(encoding="utf-8"))
    change(raw)
    path.write_text(json.dumps(raw), encoding="utf-8")


def problems_of(folder: Path) -> list[str]:
    with pytest.raises(KpiDataError) as raised:
        load_kpi_data(folder)
    return raised.value.problems


def set_value(kpi: str, subset: str, column: str, text: str) -> Callable[..., Any]:
    def change(rows: list[dict[str, str]]) -> list[dict[str, str]]:
        for row in rows:
            if (row["kpi"], row["subset"]) == (kpi, subset):
                row[column] = text
        return rows

    return change


# ------------------------------------------------------------------ the committed files


def test_committed_files_load_with_every_scenario_and_level() -> None:
    data = load_kpi_data()

    for scenario in SCENARIOS:
        assert data.compared("rule_recall", scenario).simulated_baseline > 0
        for kpi in HUMAN_COMPARISONS:
            for level in LEVELS:
                assert data.compared(kpi, scenario, level).kpi == kpi
    assert [r.kpi for r in map(data.result, NOT_MEASURABLE)] == list(NOT_MEASURABLE)
    assert len(data.processing.uploads) == data.processing.reached_final_state


def test_count_of_slow_uploads_agrees_with_the_written_report() -> None:
    """The page counts uploads over 1 s itself; the report written by hand quotes the same."""
    quoted = re.search(r"\| Uploads that took over 1 s \| (\d+) \|", KPIS_PAGE.read_text("utf-8"))
    assert quoted is not None

    assert load_kpi_data().processing.over_one_second == int(quoted.group(1))


# ------------------------------------------------------------------ a file is missing or empty


@pytest.mark.parametrize("name", [RESULTS_FILE, COMPARISON_FILE, MISMATCHES_FILE, PROCESSING_FILE])
def test_a_missing_file_is_named(folder: Path, name: str) -> None:
    (folder / name).unlink()

    problems = problems_of(folder)

    assert any(problem.startswith(f"{name}: the file is missing") for problem in problems)


def test_all_problems_are_reported_together(folder: Path) -> None:
    (folder / RESULTS_FILE).unlink()
    (folder / PROCESSING_FILE).write_text("{not json", encoding="utf-8")

    problems = problems_of(folder)

    assert len(problems) == 2
    assert "results.csv" in problems[0]
    assert "processing_time.json: the file cannot be read as JSON" in problems[1]


def test_an_empty_file_is_reported(folder: Path) -> None:
    (folder / COMPARISON_FILE).write_text("", encoding="utf-8")

    assert problems_of(folder) == ["comparison.csv: the file is empty."]


# ------------------------------------------------------------------ a column is absent


@pytest.mark.parametrize(
    ("name", "column"),
    [(RESULTS_FILE, "value"), (COMPARISON_FILE, "automated_basis"), (MISMATCHES_FILE, "code")],
)
def test_a_missing_column_is_named(folder: Path, name: str, column: str) -> None:
    edit_csv(folder / name, lambda rows: rows, drop_column=column)

    assert problems_of(folder) == [f"{name}: the column(s) {column} are missing."]


# ------------------------------------------------------------------ a value is unreadable


def test_a_value_that_is_not_a_number_names_file_line_and_column(folder: Path) -> None:
    edit_csv(folder / RESULTS_FILE, set_value("rule_recall", "all", "value", "abc"))

    problems = problems_of(folder)

    line = next(
        n
        for n, text in enumerate((folder / RESULTS_FILE).read_text("utf-8").splitlines(), 1)
        if text.startswith("rule_recall,all,")
    )
    assert f"results.csv line {line}, column value: 'abc' is not a number." in problems


def test_a_share_outside_zero_to_one_is_refused(folder: Path) -> None:
    edit_csv(folder / RESULTS_FILE, set_value("rule_recall", "all", "value", "1.5"))

    assert any("is not between 0 and 1" in problem for problem in problems_of(folder))


def test_a_count_that_is_not_whole_is_refused(folder: Path) -> None:
    edit_csv(folder / RESULTS_FILE, set_value("rule_recall", "all", "numerator", "2.5"))

    assert any("column numerator: '2.5' is not a whole number" in p for p in problems_of(folder))


def test_a_comparison_figure_that_is_not_a_number_is_refused(folder: Path) -> None:
    def change(rows: list[dict[str, str]]) -> list[dict[str, str]]:
        rows[0]["simulated_baseline"] = "n/a"
        return rows

    edit_csv(folder / COMPARISON_FILE, change)

    assert any("column simulated_baseline: 'n/a' is not a number" in p for p in problems_of(folder))


def test_an_unknown_measure_is_refused(folder: Path) -> None:
    edit_csv(folder / RESULTS_FILE, set_value("rule_recall", "all", "measure", "guessed"))

    assert any("the measure 'guessed' is not known" in problem for problem in problems_of(folder))


def test_a_figure_marked_with_the_wrong_measure_is_refused(folder: Path) -> None:
    """The chart texture follows what the page expects, so a relabelled row must stop it."""
    edit_csv(folder / RESULTS_FILE, set_value("rule_recall", "all", "measure", "modelled"))

    assert any("marked 'modelled'; the page expects 'measured'" in p for p in problems_of(folder))


def test_a_not_measurable_kpi_with_a_value_is_refused(folder: Path) -> None:
    edit_csv(folder / RESULTS_FILE, set_value("rework_rate", "all", "value", "0.1"))

    assert any("rework_rate must have a reason and no value" in p for p in problems_of(folder))


def test_a_not_measurable_kpi_without_a_reason_is_refused(folder: Path) -> None:
    edit_csv(folder / RESULTS_FILE, set_value("rework_rate", "all", "note", ""))

    assert any("rework_rate must have a reason and no value" in p for p in problems_of(folder))


def test_a_measured_figure_without_a_value_is_refused(folder: Path) -> None:
    edit_csv(folder / RESULTS_FILE, set_value("rule_recall", "all", "value", ""))

    assert any("rule_recall / all has no value" in problem for problem in problems_of(folder))


# ------------------------------------------------------------------ a row the page needs is missing


def test_a_missing_result_row_is_named(folder: Path) -> None:
    def drop(rows: list[dict[str, str]]) -> list[dict[str, str]]:
        return [r for r in rows if not r["subset"].startswith("central:high:")]

    edit_csv(folder / RESULTS_FILE, drop)

    problems = problems_of(folder)

    assert "results.csv: no row for human_minutes_automated_flow / central:high:total." in problems


@pytest.mark.parametrize(("scenario", "level"), [("central", "high"), ("all_low", "low")])
def test_a_missing_scenario_or_level_stops_the_page(
    folder: Path, scenario: str, level: str
) -> None:
    def drop(rows: list[dict[str, str]]) -> list[dict[str, str]]:
        return [
            r
            for r in rows
            if not (
                r["kpi"] == "human_hours_total"
                and r["simulated_baseline_scenario"] == scenario
                and level in r["automated_basis"]
            )
        ]

    edit_csv(folder / COMPARISON_FILE, drop)

    assert problems_of(folder) == [
        f"comparison.csv: no row for human_hours_total in scenario {scenario}, "
        f"{level} human-time assumptions."
    ]


def test_an_unknown_scenario_is_refused(folder: Path) -> None:
    def change(rows: list[dict[str, str]]) -> list[dict[str, str]]:
        rows[0]["simulated_baseline_scenario"] = "optimistic"
        return rows

    edit_csv(folder / COMPARISON_FILE, change)

    assert any("the scenario 'optimistic' is not known" in p for p in problems_of(folder))


def test_a_repeated_result_row_is_refused(folder: Path) -> None:
    edit_csv(folder / RESULTS_FILE, lambda rows: [*rows, rows[0]])

    assert any("a second row for" in problem for problem in problems_of(folder))


# ------------------------------------------------------------------ processing_time.json


def test_json_that_is_not_an_object_is_refused(folder: Path) -> None:
    (folder / PROCESSING_FILE).write_text("[1, 2]", encoding="utf-8")

    assert problems_of(folder) == ["processing_time.json: the file does not hold a JSON object."]


def test_a_missing_summary_figure_is_named(folder: Path) -> None:
    edit_json(folder / PROCESSING_FILE, lambda raw: raw["summary"].pop("p95_seconds"))

    assert problems_of(folder) == [
        "processing_time.json summary: 'p95_seconds' is missing or is not a number."
    ]


@pytest.mark.parametrize("bad", ["fast", None, True, -1, 0])
def test_an_unreadable_upload_time_is_named(folder: Path, bad: object) -> None:
    def change(raw: dict[str, Any]) -> None:
        raw["uploads"][2]["seconds"] = bad

    edit_json(folder / PROCESSING_FILE, change)

    assert any(
        p.startswith("processing_time.json upload 3: 'seconds'") for p in problems_of(folder)
    )


def test_a_date_that_is_not_a_date_is_refused(folder: Path) -> None:
    edit_json(folder / PROCESSING_FILE, lambda raw: raw.update(recorded_on="December"))

    assert any("'recorded_on' is missing or is not a date" in p for p in problems_of(folder))


def test_an_empty_upload_list_is_refused(folder: Path) -> None:
    edit_json(folder / PROCESSING_FILE, lambda raw: raw.update(uploads=[]))

    assert any("'uploads' is missing or is empty" in problem for problem in problems_of(folder))


def test_a_summary_that_disagrees_with_the_upload_list_is_refused(folder: Path) -> None:
    edit_json(folder / PROCESSING_FILE, lambda raw: raw["uploads"].pop())

    assert any("the summary says 200 uploads, the list has 199" in p for p in problems_of(folder))


def test_mismatch_rows_are_passed_on(folder: Path) -> None:
    (folder / MISMATCHES_FILE).write_text(
        "kind,file,row,column,code,severity,detail\n"
        "false_positive,sub-001.csv,3,assay,MISSING_VALUE,error,=1+1\n",
        encoding="utf-8",
    )

    data = load_kpi_data(folder)

    assert data.mismatches[0]["detail"] == "=1+1"  # guarded later, where it is drawn
