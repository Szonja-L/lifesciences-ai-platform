"""Reads the committed KPI results for the dashboard page. No Streamlit import.

The dashboard shows what is in `evaluation/kpis/v1/` and nothing else: it computes no KPI,
calls no API and needs no database (ADR 0022). This module reads the four files, checks
that everything the page will draw is there and readable, and returns typed values.
Every problem found is collected, so one message says everything that is wrong.

The checks are strict on purpose. If a figure the page needs is missing, the page stops
and says so; it never fills a gap with an estimate. If a row carries another `measure`
than the page assumes (for example a modelled figure marked "measured"), the page also
stops, because the chart texture (solid or hatched) is chosen from what the page expects.
"""

import csv
import io
import json
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

DEFAULT_DIR = Path(__file__).resolve().parents[2] / "evaluation" / "kpis" / "v1"

# Where the assumptions are written down. The plain paths are shown next to the links.
BASELINE_PATH = "docs/evaluation/baseline.md"
KPIS_PATH = "docs/evaluation/kpis.md"
DOCS_URL = "https://github.com/Szonja-L/lifesciences-ai-platform/blob/main/"
BASELINE_ASSUMPTIONS_URL = f"{DOCS_URL}{BASELINE_PATH}#assumptions"
AUTOMATED_ASSUMPTIONS_URL = f"{DOCS_URL}{KPIS_PATH}#human-minutes-left-in-the-automated-flow"

RESULTS_FILE = "results.csv"
COMPARISON_FILE = "comparison.csv"
MISMATCHES_FILE = "mismatches.csv"
PROCESSING_FILE = "processing_time.json"

# Simulated baseline scenarios, from the one most favourable to manual checking to the least.
SCENARIOS = ("all_low", "central", "all_high")
LEVELS = ("low", "high")  # assumptions about the human minutes left in the automated flow
HUMAN_PARTS = (
    "status_check",
    "exception",
    "row_copy",
    "warning_decision",
    "needs_staff",
    "total",
    "per_submission",
)
MEASURES = ("measured", "modelled", "recorded separately", "not measurable")
NOT_MEASURABLE = ("report_time_per_submission", "rework_rate", "reviewer_time_per_report")

# `automated_basis` of the comparison rows that depend on the human-time level.
_LEVEL_OF_BASIS = {
    "modelled, low human-time assumptions": "low",
    "modelled, high human-time assumptions": "high",
}
MEASURED_COMPARISONS = (
    "rule_recall",
    "uncatchable_recall",
    "exceptions",
    "manual_intervention_rate",
)
HUMAN_COMPARISONS = ("human_hours_total", "human_minutes_per_submission")

_FALSE_POSITIVE_KINDS = ("unlabelled_location", "wrong_code", "extra_on_labelled")

# (kpi, subset) -> the `measure` the page expects, for every row the page draws.
_EXPECTED_RESULTS: dict[tuple[str, str], str] = {
    ("validation_pass_rate", "all"): "measured",
    ("validation_pass_rate", "validated_holding_an_uncatchable_mistake"): "measured",
    ("validation_pass_rate", "validated_holding_a_planted_rule_error"): "measured",
    ("status_agreement", "all"): "measured",
    ("rule_recall", "all"): "measured",
    ("uncatchable_recall", "all"): "measured",
    ("false_positives", "all"): "measured",
    ("precision", "all"): "measured",
    ("exceptions", "validation_failed"): "measured",
    ("manual_intervention_rate", "all"): "measured",
    ("processing_time_per_submission", "all"): "recorded separately",
    **{(kpi, "all"): "not measurable" for kpi in NOT_MEASURABLE},
    **{("false_positives", kind): "measured" for kind in _FALSE_POSITIVE_KINDS},
    **{
        ("human_minutes_automated_flow", f"{scenario}:{level}:{part}"): "modelled"
        for scenario in SCENARIOS
        for level in LEVELS
        for part in HUMAN_PARTS
    },
}

_RESULTS_COLUMNS = (
    "kpi",
    "subset",
    "measure",
    "unit",
    "value",
    "numerator",
    "denominator",
    "note",
)
_COMPARISON_COLUMNS = (
    "kpi",
    "unit",
    "automated_basis",
    "simulated_baseline_scenario",
    "automated",
    "simulated_baseline",
    "note",
)
_MISMATCH_COLUMNS = ("kind", "file", "row", "column", "code", "severity", "detail")

_SHOWN_LENGTH = 40  # longest piece of a bad value quoted in a message


class KpiDataError(Exception):
    """The committed results cannot be shown. `problems` has one plain sentence each."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class KpiResult:
    kpi: str
    subset: str
    measure: str
    unit: str
    value: float | None
    numerator: int | None
    denominator: int | None
    note: str


@dataclass(frozen=True)
class ComparisonRow:
    kpi: str
    unit: str
    basis: str
    level: str  # "low" or "high" for the human-time KPIs, empty for measured ones
    scenario: str
    automated: float
    simulated_baseline: float
    note: str


@dataclass(frozen=True)
class Upload:
    file: str
    data_rows: int
    seconds: float
    outcome: str
    http_status: int


@dataclass(frozen=True)
class ProcessingTime:
    """One recorded run through the API (`processing_time.json`). A measurement, not a result."""

    recorded_on: date
    setup: str
    python_version: str
    platform: str
    api_version: str
    rule_set_version: str
    definition: str
    uploads: tuple[Upload, ...]
    reached_final_state: int
    total_seconds: float
    mean_seconds: float
    median_seconds: float
    p95_seconds: float
    min_seconds: float
    max_seconds: float
    first_upload_seconds: float
    compared_with_engine: int
    disagreements: int

    @property
    def over_one_second(self) -> int:
        """Count of recorded uploads that took more than 1 s (the one derived figure)."""
        return sum(upload.seconds > 1.0 for upload in self.uploads)


@dataclass(frozen=True)
class KpiData:
    directory: Path
    results: dict[tuple[str, str], KpiResult]
    comparison: dict[tuple[str, str, str], ComparisonRow]  # (kpi, level, scenario)
    mismatches: tuple[dict[str, str], ...]
    processing: ProcessingTime

    def result(self, kpi: str, subset: str = "all") -> KpiResult:
        return self.results[(kpi, subset)]

    def results_with_prefix(self, kpi: str, prefix: str) -> list[KpiResult]:
        """Rows of one KPI whose subset starts with `prefix`, in file order."""
        return [r for (k, s), r in self.results.items() if k == kpi and s.startswith(prefix)]

    def compared(self, kpi: str, scenario: str, level: str = "") -> ComparisonRow:
        return self.comparison[(kpi, level, scenario)]

    def human_minutes(self, scenario: str, level: str, part: str) -> float:
        value = self.result("human_minutes_automated_flow", f"{scenario}:{level}:{part}").value
        assert value is not None  # checked when loading
        return value


def load_kpi_data(directory: Path = DEFAULT_DIR) -> KpiData:
    """Read and check the four files. Raises `KpiDataError` listing every problem."""
    problems: list[str] = []
    results = _load_results(directory / RESULTS_FILE, problems)
    comparison = _load_comparison(directory / COMPARISON_FILE, problems)
    mismatches = _load_mismatches(directory / MISMATCHES_FILE, problems)
    processing = _load_processing(directory / PROCESSING_FILE, problems)
    if problems or results is None or comparison is None or mismatches is None or not processing:
        raise KpiDataError(problems)
    return KpiData(directory, results, comparison, tuple(mismatches), processing)


# ------------------------------------------------------------------ small readers


def _shown(text: object) -> str:
    cut = str(text)
    return cut if len(cut) <= _SHOWN_LENGTH else cut[:_SHOWN_LENGTH] + "..."


def _number(text: str, where: str, problems: list[str]) -> float | None:
    try:
        number = float(text)
    except ValueError:
        problems.append(f"{where}: '{_shown(text)}' is not a number.")
        return None
    if not math.isfinite(number):
        problems.append(f"{where}: '{_shown(text)}' is not a finite number.")
        return None
    return number


def _whole_number(text: str, where: str, problems: list[str]) -> int | None:
    try:
        return int(text)
    except ValueError:
        problems.append(f"{where}: '{_shown(text)}' is not a whole number.")
        return None


def _read_csv(
    path: Path, columns: tuple[str, ...], problems: list[str]
) -> list[tuple[int, dict[str, str]]] | None:
    """The rows of a CSV with their line numbers, or None after noting why not."""
    if not path.is_file():
        problems.append(f"{path.name}: the file is missing (looked in {path.parent}).")
        return None
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        problems.append(f"{path.name}: the file cannot be read ({type(error).__name__}).")
        return None
    reader = csv.DictReader(io.StringIO(text, newline=""))
    try:
        header = reader.fieldnames
        if not header:
            problems.append(f"{path.name}: the file is empty.")
            return None
        missing = [column for column in columns if column not in header]
        if missing:
            problems.append(f"{path.name}: the column(s) {', '.join(missing)} are missing.")
            return None
        rows: list[tuple[int, dict[str, str]]] = []
        for row in reader:
            if None in row or None in row.values():
                problems.append(f"{path.name} line {reader.line_num}: wrong number of fields.")
                continue
            rows.append((reader.line_num, {str(key): str(value) for key, value in row.items()}))
    except csv.Error as error:
        problems.append(f"{path.name}: the file is not readable as CSV ({error}).")
        return None
    return rows


# ------------------------------------------------------------------ results.csv


def _load_results(path: Path, problems: list[str]) -> dict[tuple[str, str], KpiResult] | None:
    rows = _read_csv(path, _RESULTS_COLUMNS, problems)
    if rows is None:
        return None
    results: dict[tuple[str, str], KpiResult] = {}
    for line, row in rows:
        where = f"{path.name} line {line}"
        if row["measure"] not in MEASURES:
            problems.append(f"{where}: the measure '{_shown(row['measure'])}' is not known.")
            continue
        value = _optional_number(row["value"], f"{where}, column value", problems)
        numerator = _optional_whole(row["numerator"], f"{where}, column numerator", problems)
        denominator = _optional_whole(row["denominator"], f"{where}, column denominator", problems)
        if value is not None and row["unit"] == "share" and not 0 <= value <= 1:
            problems.append(f"{where}: the share '{_shown(row['value'])}' is not between 0 and 1.")
            continue
        key = (row["kpi"], row["subset"])
        if key in results:
            problems.append(f"{where}: a second row for {key[0]} / {key[1]}.")
            continue
        results[key] = KpiResult(
            row["kpi"],
            row["subset"],
            row["measure"],
            row["unit"],
            value,
            numerator,
            denominator,
            row["note"],
        )
    _check_expected_results(path.name, results, problems)
    return results


def _optional_number(text: str, where: str, problems: list[str]) -> float | None:
    return _number(text, where, problems) if text.strip() else None


def _optional_whole(text: str, where: str, problems: list[str]) -> int | None:
    return _whole_number(text, where, problems) if text.strip() else None


def _check_expected_results(
    name: str, results: dict[tuple[str, str], KpiResult], problems: list[str]
) -> None:
    for (kpi, subset), measure in _EXPECTED_RESULTS.items():
        row = results.get((kpi, subset))
        if row is None:
            problems.append(f"{name}: no row for {kpi} / {subset}.")
        elif row.measure != measure:
            problems.append(
                f"{name}: {kpi} / {subset} is marked '{row.measure}'; the page expects '{measure}'."
            )
        elif measure in ("measured", "modelled") and row.value is None:
            problems.append(f"{name}: {kpi} / {subset} has no value.")
        elif measure == "not measurable" and (row.value is not None or not row.note.strip()):
            problems.append(f"{name}: {kpi} must have a reason and no value (not measurable).")


# ------------------------------------------------------------------ comparison.csv


def _load_comparison(
    path: Path, problems: list[str]
) -> dict[tuple[str, str, str], ComparisonRow] | None:
    rows = _read_csv(path, _COMPARISON_COLUMNS, problems)
    if rows is None:
        return None
    comparison: dict[tuple[str, str, str], ComparisonRow] = {}
    for line, row in rows:
        where = f"{path.name} line {line}"
        scenario = row["simulated_baseline_scenario"]
        if scenario not in SCENARIOS:
            problems.append(f"{where}: the scenario '{_shown(scenario)}' is not known.")
            continue
        if row["kpi"] in HUMAN_COMPARISONS:
            level = _LEVEL_OF_BASIS.get(row["automated_basis"])
            if level is None:
                problems.append(
                    f"{where}: the basis '{_shown(row['automated_basis'])}' is not known."
                )
                continue
        else:
            level = ""
        automated = _number(row["automated"], f"{where}, column automated", problems)
        baseline = _number(
            row["simulated_baseline"], f"{where}, column simulated_baseline", problems
        )
        if automated is None or baseline is None:
            continue
        key = (row["kpi"], level, scenario)
        if key in comparison:
            problems.append(f"{where}: a second row for {row['kpi']} / {scenario} / {level}.")
            continue
        comparison[key] = ComparisonRow(
            row["kpi"],
            row["unit"],
            row["automated_basis"],
            level,
            scenario,
            automated,
            baseline,
            row["note"],
        )
    wanted = [(kpi, "", s) for kpi in MEASURED_COMPARISONS for s in SCENARIOS] + [
        (kpi, level, s) for kpi in HUMAN_COMPARISONS for level in LEVELS for s in SCENARIOS
    ]
    for kpi, level, scenario in wanted:
        if (kpi, level, scenario) not in comparison:
            detail = f", {level} human-time assumptions" if level else ""
            problems.append(f"{path.name}: no row for {kpi} in scenario {scenario}{detail}.")
    return comparison


# ------------------------------------------------------------------ mismatches.csv


def _load_mismatches(path: Path, problems: list[str]) -> list[dict[str, str]] | None:
    rows = _read_csv(path, _MISMATCH_COLUMNS, problems)
    return None if rows is None else [row for _, row in rows]


# ------------------------------------------------------------------ processing_time.json


def _load_processing(path: Path, problems: list[str]) -> ProcessingTime | None:
    name = path.name
    if not path.is_file():
        problems.append(f"{name}: the file is missing (looked in {path.parent}).")
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        problems.append(f"{name}: the file cannot be read as JSON ({type(error).__name__}).")
        return None
    if not isinstance(raw, dict):
        problems.append(f"{name}: the file does not hold a JSON object.")
        return None

    before = len(problems)
    summary = _json_object(raw, "summary", name, problems)
    texts = {key: _json_text(raw, key, name, problems) for key in _PROCESSING_TEXTS}
    recorded_on = _json_date(raw, name, problems)
    uploads = _json_uploads(raw, name, problems)
    figures = {key: _json_seconds(summary, key, f"{name} summary", problems) for key in _SUMMARY}
    counts = {
        "reached_final_state": _json_count(summary, "reached_final_state", name, problems),
        "submissions": _json_count(summary, "submissions", name, problems),
        "compared_with_engine": _json_count(raw, "compared_with_engine", name, problems),
    }
    disagreements = raw.get("disagreements")
    if not isinstance(disagreements, list):
        problems.append(f"{name}: 'disagreements' is missing or is not a list.")
    if len(problems) > before or recorded_on is None or not uploads:
        return None
    if counts["submissions"] != len(uploads):
        problems.append(
            f"{name}: the summary says {counts['submissions']} uploads, "
            f"the list has {len(uploads)}."
        )
        return None
    return ProcessingTime(
        recorded_on=recorded_on,
        setup=texts["setup"],
        python_version=texts["python_version"],
        platform=texts["platform"],
        api_version=texts["api_version"],
        rule_set_version=texts["rule_set_version"],
        definition=texts["definition"],
        uploads=tuple(uploads),
        reached_final_state=counts["reached_final_state"] or 0,
        total_seconds=figures["total_seconds"],
        mean_seconds=figures["mean_seconds"],
        median_seconds=figures["median_seconds"],
        p95_seconds=figures["p95_seconds"],
        min_seconds=figures["min_seconds"],
        max_seconds=figures["max_seconds"],
        first_upload_seconds=figures["first_upload_seconds"],
        compared_with_engine=counts["compared_with_engine"] or 0,
        disagreements=len(disagreements) if isinstance(disagreements, list) else 0,
    )


_PROCESSING_TEXTS = (
    "setup",
    "python_version",
    "platform",
    "api_version",
    "rule_set_version",
    "definition",
)
_SUMMARY = (
    "total_seconds",
    "mean_seconds",
    "median_seconds",
    "p95_seconds",
    "min_seconds",
    "max_seconds",
    "first_upload_seconds",
)


def _json_object(raw: dict[str, Any], key: str, name: str, problems: list[str]) -> dict[str, Any]:
    value = raw.get(key)
    if isinstance(value, dict):
        return value
    problems.append(f"{name}: '{key}' is missing or is not an object.")
    return {}


def _json_text(raw: dict[str, Any], key: str, name: str, problems: list[str]) -> str:
    value = raw.get(key)
    if isinstance(value, str) and value.strip():
        return value
    problems.append(f"{name}: '{key}' is missing or is not text.")
    return ""


def _json_date(raw: dict[str, Any], name: str, problems: list[str]) -> date | None:
    value = raw.get("recorded_on")
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    problems.append(f"{name}: 'recorded_on' is missing or is not a date (YYYY-MM-DD).")
    return None


def _json_seconds(raw: dict[str, Any], key: str, where: str, problems: list[str]) -> float:
    value = raw.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        problems.append(f"{where}: '{key}' is missing or is not a number.")
        return 0.0
    if value <= 0:
        problems.append(f"{where}: '{key}' is {value}; a time must be above zero.")
    return float(value)


def _json_count(raw: dict[str, Any], key: str, name: str, problems: list[str]) -> int | None:
    value = raw.get(key)
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    problems.append(f"{name}: '{key}' is missing or is not a whole number.")
    return None


def _json_uploads(raw: dict[str, Any], name: str, problems: list[str]) -> list[Upload]:
    items = raw.get("uploads")
    if not isinstance(items, list) or not items:
        problems.append(f"{name}: 'uploads' is missing or is empty.")
        return []
    uploads: list[Upload] = []
    for index, item in enumerate(items, start=1):
        where = f"{name} upload {index}"
        if not isinstance(item, dict):
            problems.append(f"{where}: is not an object.")
            continue
        before = len(problems)
        file = _json_text(item, "file", where, problems)
        outcome = _json_text(item, "outcome", where, problems)
        seconds = _json_seconds(item, "seconds", where, problems)
        rows = _json_count(item, "data_rows", where, problems)
        status = _json_count(item, "http_status", where, problems)
        if len(problems) == before and rows is not None and status is not None:
            uploads.append(Upload(file, rows, seconds, outcome, status))
    return uploads
