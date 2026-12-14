"""The committed CSV files and the markdown tables docs/evaluation/kpis.md embeds.

Numbers are rounded to fixed places so that a rerun gives the same bytes.
"""

import csv
import io
from collections.abc import Iterable, Sequence

from lifesciences_platform.analytics.kpis.human_time import (
    HUMAN_ASSUMPTIONS,
    LEVELS,
    human_minutes,
)
from lifesciences_platform.analytics.kpis.matching import FalsePositiveKind, Match
from lifesciences_platform.analytics.kpis.measure import FileResult
from lifesciences_platform.analytics.kpis.report import (
    ComparisonRow,
    KpiRow,
    KpiUnit,
    find,
    human_inputs,
)
from lifesciences_platform.analytics.kpis.timing_record import FINAL_OUTCOMES, TimingRecord

RESULTS_FILE = "results.csv"
COMPARISON_FILE = "comparison.csv"
MISMATCHES_FILE = "mismatches.csv"

RESULT_COLUMNS = (
    "kpi",
    "subset",
    "measure",
    "unit",
    "value",
    "numerator",
    "denominator",
    "note",
)
MISMATCH_COLUMNS = ("kind", "file", "row", "column", "code", "severity", "detail")

COUNT_UNITS = frozenset({KpiUnit.SUBMISSIONS, KpiUnit.ISSUES, KpiUnit.LABELS})
CSV_PLACES = {
    KpiUnit.SHARE: 4,
    KpiUnit.MINUTES: 1,
    KpiUnit.MINUTES_PER_SUBMISSION: 2,
    KpiUnit.HOURS: 2,
    KpiUnit.SECONDS: 4,
}


def _number(value: float | None, unit: KpiUnit) -> str:
    """A value as written to CSV; empty when there is none."""
    if value is None:
        return ""
    if unit in COUNT_UNITS:
        # Whole for a measured count; an expected count of the simulated baseline is not.
        return str(int(value)) if value == int(value) else f"{value:.2f}"
    return f"{value:.{CSV_PLACES[unit]}f}"


def _shown(value: float | None, unit: KpiUnit) -> str:
    """A value as shown in a markdown table."""
    if value is None:
        return "none"
    if unit is KpiUnit.SHARE:
        return f"{value:.1%}"
    if unit in COUNT_UNITS:
        return str(int(value)) if value == int(value) else f"{value:.1f}"
    if unit is KpiUnit.MINUTES_PER_SUBMISSION:
        return f"{value:.2f}"
    return f"{value:,.1f}"


def _csv(header: Sequence[str], rows: Iterable[Sequence[object]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def results_csv(rows: Sequence[KpiRow]) -> bytes:
    return _csv(
        RESULT_COLUMNS,
        (
            (
                r.kpi,
                r.subset,
                r.measure,
                r.unit,
                _number(r.value, r.unit),
                "" if r.numerator is None else r.numerator,
                "" if r.denominator is None else r.denominator,
                r.note,
            )
            for r in rows
        ),
    )


def comparison_csv(rows: Sequence[ComparisonRow]) -> bytes:
    return _csv(
        tuple(ComparisonRow.model_fields),
        (
            (
                r.kpi,
                r.unit,
                r.automated_basis,
                _number(r.automated, r.unit),
                _number(r.simulated_baseline_central, r.unit),
                _number(r.simulated_baseline_all_low, r.unit),
                _number(r.simulated_baseline_all_high, r.unit),
                r.note,
            )
            for r in rows
        ),
    )


def mismatches_csv(results: Sequence[FileResult], match: Match) -> bytes:
    """Everything that is not a clean match, one line each; only the header if nothing is.

    Uncatchable mistakes that were not caught are not listed: rule set v1 has no rule for them.
    """
    lines: list[tuple[str, str, int | None, str | None, str, str, str]] = []
    lines += [
        (
            "missed_rule_label",
            x.file,
            x.row,
            x.column,
            str(x.expected_code),
            str(x.severity),
            x.mutation,
        )
        for x in match.missed
    ]
    lines += [
        (
            f"false_positive:{x.kind}",
            x.file,
            x.issue.row,
            x.issue.column,
            str(x.issue.code),
            str(x.issue.severity),
            "",
        )
        for x in match.false_positives
    ]
    lines += [
        (
            "uncatchable_caught",
            x.label.file,
            x.issue.row,
            x.issue.column,
            str(x.issue.code),
            str(x.issue.severity),
            str(x.label.mutation),
        )
        for x in match.uncatchable_caught
    ]
    lines += [
        (
            "severity_differs",
            x.label.file,
            x.issue.row,
            x.issue.column,
            str(x.issue.code),
            str(x.issue.severity),
            f"label says {x.label.severity}",
        )
        for x in match.matched
        if str(x.issue.severity) != str(x.label.severity)
    ]
    for result in results:
        record = result.record
        if result.failure is not None:
            lines.append(("engine_failure", record.file, None, None, "", "", result.failure))
        if str(result.status) != str(record.expected_status):
            detail = f"{result.status}, index says {record.expected_status}"
            lines.append(("status_differs_from_index", record.file, None, None, "", "", detail))
    lines.sort(key=lambda x: (x[1], x[2] or 0, x[3] or "", x[0], x[4]))
    return _csv(
        MISMATCH_COLUMNS,
        (tuple("" if value is None else value for value in line) for line in lines),
    )


# ------------------------------------------------------------------------------ markdown


def _table(header: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


def _of(row: KpiRow) -> str:
    return f"{row.numerator} of {row.denominator}"


def _processing_time(timing: TimingRecord | None) -> tuple[str, str]:
    if timing is None:
        return "not recorded", "not measured"
    s = timing.summary
    if s.median_seconds is None or s.p95_seconds is None:
        return f"no upload of {s.submissions} reached a final state", "recorded measurement"
    result = (
        f"median {s.median_seconds * 1000:.0f} ms, 95th percentile "
        f"{s.p95_seconds * 1000:.0f} ms ({s.reached_final_state} of {s.submissions} uploads "
        "reached a final state)"
    )
    return result, f"recorded measurement, {timing.recorded_on.isoformat()}, one machine"


def kpi_table(rows: Sequence[KpiRow], timing: TimingRecord | None) -> str:
    """Every KPI of spec section 11 with its definition and result."""
    pass_rate = find(rows, "validation_pass_rate")
    recall = find(rows, "rule_recall")
    hidden = find(rows, "uncatchable_recall")
    false = find(rows, "false_positives")
    precision = find(rows, "precision")
    intervention = find(rows, "manual_intervention_rate")
    kinds = ", ".join(
        f"{find(rows, 'false_positives', kind.value).numerator} `{kind}`"
        for kind in FalsePositiveKind
    )
    through_api = ""
    if timing is not None:
        s = timing.summary
        through_api = (
            f"; through the API {s.submissions - s.reached_final_state} of {s.submissions}"
        )
    time_result, time_basis = _processing_time(timing)

    def unmeasurable(kpi: str) -> tuple[str, str]:
        return f"**not measurable from this batch.** {find(rows, kpi).note}", "not measurable"

    entries = [
        (
            "Validation pass rate",
            "Submissions ending `VALIDATED` (no error issue; warnings allowed) over all "
            "submissions",
            f"{_shown(pass_rate.value, pass_rate.unit)} ({_of(pass_rate)})",
            "measured",
        ),
        (
            "Planted errors caught",
            "Labels in `labels.csv` matched by an issue with the same file, row, column and "
            "code, over all those labels (warnings included)",
            f"rule recall {_shown(recall.value, recall.unit)} ({_of(recall)})",
            "measured",
        ),
        (
            "Mistakes rule set v1 cannot catch",
            "Labels in `uncatchable_labels.csv` whose cell got any issue, over all those "
            "labels; reported apart",
            f"uncatchable recall {_shown(hidden.value, hidden.unit)} ({_of(hidden)})",
            "measured",
        ),
        (
            "False positives",
            "Issues left after one-to-one matching, other than the first issue on a cell "
            "that holds only an uncatchable label",
            f"{false.numerator} of {false.denominator} issues ({kinds}); precision "
            f"{_shown(precision.value, precision.unit)}",
            "measured",
        ),
        (
            "Processing time per submission",
            "Wall-clock time from sending `POST /submissions` to receiving `VALIDATED` or "
            "`VALIDATION_FAILED`",
            time_result,
            time_basis,
        ),
        (
            "Report time per submission",
            "Time to produce the analysis report of a submission",
            *unmeasurable("report_time_per_submission"),
        ),
        (
            "Manual intervention rate",
            "Submissions the automated flow did not bring to `VALIDATED` or "
            "`VALIDATION_FAILED`, over all submissions",
            f"{_shown(intervention.value, intervention.unit)} ({_of(intervention)} from the "
            f"engine{through_api})",
            "measured",
        ),
        (
            "Rework rate",
            "Submissions resubmitted at least once, over all submissions",
            *unmeasurable("rework_rate"),
        ),
        (
            "Reviewer time per report",
            "Time a reviewer spends approving or rejecting one report",
            *unmeasurable("reviewer_time_per_report"),
        ),
    ]
    return _table(("KPI (spec section 11)", "Definition used", "Result", "Basis"), entries)


def detail_table(rows: Sequence[KpiRow], kpi: str) -> str:
    """Every subset of one measured KPI."""
    chosen = [r for r in rows if r.kpi == kpi]
    return _table(
        (f"`{kpi}`", "Result", "Count"),
        (
            (
                f"`{r.subset}`",
                _shown(r.value, r.unit),
                "none" if r.denominator is None else _of(r),
            )
            for r in chosen
        ),
    )


def human_assumptions_table() -> str:
    def cell(amount: float, basis: str, note: str) -> str:
        return f"{amount:g} ({basis}{'; ' + note if note else ''})"

    return _table(
        ("Key", "Assumption", "Unit", "Low", "High"),
        (
            (
                f"`{a.key}`",
                a.description,
                a.unit.value,
                cell(a.low.amount, a.low.basis, a.low.note),
                cell(a.high.amount, a.high.basis, a.high.note),
            )
            for a in HUMAN_ASSUMPTIONS
        ),
    )


def human_minutes_table(results: Sequence[FileResult]) -> str:
    inputs = human_inputs(results)
    low, high = (human_minutes(inputs, level) for level in LEVELS)
    counts = _table(
        ("Counted in the automated run", "Count"),
        (
            ("Submissions that reached a final state", f"{inputs.final_state:,}"),
            ("of which `VALIDATION_FAILED`", f"{inputs.failed:,}"),
            ("Data rows in `VALIDATED` submissions", f"{inputs.validated_rows:,}"),
            ("Submissions with no final state", f"{inputs.no_final_state:,}"),
        ),
    )
    minutes = _table(
        ("Modelled human minutes, automated flow", "Low assumptions", "High assumptions"),
        (
            ("Looking at statuses", f"{low.status_check:,.1f}", f"{high.status_check:,.1f}"),
            ("Handling failed submissions", f"{low.exception:,.1f}", f"{high.exception:,.1f}"),
            ("Copying accepted rows", f"{low.row_copy:,.1f}", f"{high.row_copy:,.1f}"),
            ("No final state", f"{low.needs_staff:,.1f}", f"{high.needs_staff:,.1f}"),
            ("**Total minutes**", f"{low.total:,.1f}", f"{high.total:,.1f}"),
            ("Total hours", f"{low.total / 60:.1f}", f"{high.total / 60:.1f}"),
            ("Minutes per submission", f"{low.per_submission:.2f}", f"{high.per_submission:.2f}"),
        ),
    )
    return counts + "\n" + minutes


def comparison_table(rows: Sequence[ComparisonRow]) -> str:
    return _table(
        (
            "KPI",
            "Automated",
            "How the automated figure was obtained",
            "Simulated baseline `central`",
            "Simulated baseline `all_low`",
            "Simulated baseline `all_high`",
        ),
        (
            (
                f"`{r.kpi}` ({r.unit})",
                _shown(r.automated, r.unit),
                r.automated_basis,
                _shown(r.simulated_baseline_central, r.unit),
                _shown(r.simulated_baseline_all_low, r.unit),
                _shown(r.simulated_baseline_all_high, r.unit),
            )
            for r in rows
        ),
    )


def timing_table(record: TimingRecord) -> str:
    s = record.summary

    def ms(seconds: float | None) -> str:
        return "none" if seconds is None else f"{seconds * 1000:,.0f} ms"

    return _table(
        ("Processing time, recorded run", "Value"),
        (
            ("Recorded on", record.recorded_on.isoformat()),
            ("Python and system", f"{record.python_version}, {record.platform}"),
            ("API version, rule set", f"{record.api_version}, {record.rule_set_version}"),
            ("Setup", record.setup),
            ("Uploads that reached a final state", f"{s.reached_final_state} of {s.submissions}"),
            ("Median", ms(s.median_seconds)),
            ("Mean", ms(s.mean_seconds)),
            ("95th percentile (nearest rank)", ms(s.p95_seconds)),
            ("Fastest", ms(s.min_seconds)),
            ("Slowest", ms(s.max_seconds)),
            ("First upload", ms(s.first_upload_seconds)),
            (
                "Uploads that took over 1 s",
                str(sum(u.seconds > 1 for u in record.uploads if u.outcome in FINAL_OUTCOMES)),
            ),
            (
                "All uploads, one after another",
                "none" if s.total_seconds is None else f"{s.total_seconds:.1f} s",
            ),
            ("Stored results compared with the engine", str(record.compared_with_engine)),
            ("Differences found", str(len(record.disagreements))),
        ),
    )


def markdown_tables(
    rows: Sequence[KpiRow],
    comparison: Sequence[ComparisonRow],
    results: Sequence[FileResult],
    timing: TimingRecord | None,
) -> list[str]:
    """Every generated block of docs/evaluation/kpis.md, in the order the page shows them."""
    tables = [
        kpi_table(rows, timing),
        comparison_table(comparison),
        human_assumptions_table(),
        human_minutes_table(results),
        detail_table(rows, "validation_pass_rate"),
        detail_table(rows, "rule_recall"),
        detail_table(rows, "uncatchable_recall"),
        detail_table(rows, "false_positives"),
    ]
    if timing is not None:
        tables.append(timing_table(timing))
    return tables
