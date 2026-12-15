"""Plotly figures and table rows for the KPI dashboard. No Streamlit import.

Visual grammar, stated once on the page and kept in every chart:

* Hue says who: blue is the automated check, orange is the simulated baseline. The pair
  keeps its separation under the common kinds of colour blindness, and the orange fails the
  3:1 contrast test on white, so every bar also has a dark outline, a text label with its
  value and a name in words, and every chart has a table under it on the page.
* Texture says how the figure was obtained: solid means measured on the batch, hatched means
  modelled from assumed values. Dots and diamonds are single recorded uploads.

Every number comes from `KpiData`; nothing here computes a KPI. The formatting rounds only.
"""

import math
from collections.abc import Callable

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from kpi_data import (
    HUMAN_PARTS,
    LEVELS,
    NOT_MEASURABLE,
    SCENARIOS,
    KpiData,
    KpiResult,
)

Rows = list[dict[str, str]]

BLUE = "#0072B2"  # Okabe-Ito blue: the automated check
LIGHT_BLUE = "#8FC1E3"
ORANGE = "#E69F00"  # Okabe-Ito orange: the simulated baseline
INK = "#222222"
DARK_BLUE = "#00334F"
DARK_ORANGE = "#6B4A00"

KPI_LABELS = {
    "report_time_per_submission": "Report time per submission",
    "rework_rate": "Rework rate",
    "reviewer_time_per_report": "Reviewer time per report",
}
SCENARIO_NOTES = {
    "all_low": "all_low (most favourable to manual checking)",
    "central": "central",
    "all_high": "all_high (least favourable to manual checking)",
}
SEGMENTS = {
    "status_check": "Looking at statuses",
    "exception": "Answering failed submissions",
    "row_copy": "Copying accepted rows",
    "warning_decision": "Deciding on warnings",
    "needs_staff": "No final state",
}
AUTOMATED_MEASURED = "Automated check (measured)"
BASELINE_MODELLED = "Simulated baseline (modelled, assumed)"
LOG_TICKS = (0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20)

# ------------------------------------------------------------------ number formatting


def fmt_share(value: float) -> str:
    return f"{value * 100:.1f}%"


def fmt_expected(value: float) -> str:
    """A count or expected count as written in the file (two decimals at most)."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def fmt_ms(seconds: float) -> str:
    return f"{round(seconds * 1000):,} ms"


def fmt_hours(value: float) -> str:
    return f"{value:.2f} h"


def fmt_count(result: KpiResult) -> str:
    if result.numerator is None or result.denominator is None:
        return ""
    return f"{result.numerator:,} of {result.denominator:,}"


def _fmt_share_result(result: KpiResult) -> str:
    assert result.value is not None  # checked when loading
    return fmt_share(result.value)


# ------------------------------------------------------------------ marker styles


def _solid(color: str) -> dict[str, object]:
    return {"color": color, "line": {"color": INK, "width": 1.5}}


def _hatched(background: str, lines: str, shape: str) -> dict[str, object]:
    return {
        "color": background,
        "line": {"color": INK, "width": 1.5},
        "pattern": {
            "shape": shape,
            "bgcolor": background,
            "fgcolor": lines,
            "size": 8,
            "solidity": 0.4,
        },
    }


_BASELINE_STYLE = _hatched(ORANGE, DARK_ORANGE, "/")
_AUTOMATED_LOW_STYLE = _hatched(LIGHT_BLUE, DARK_BLUE, ".")
_AUTOMATED_HIGH_STYLE = _hatched(BLUE, DARK_BLUE, "x")


def _layout(fig: go.Figure, height: int) -> go.Figure:
    fig.update_layout(
        template="plotly_white",
        height=height,
        font={"size": 14, "color": INK},
        margin={"t": 70, "b": 40, "l": 70, "r": 30},
        legend={"orientation": "h", "yanchor": "top", "y": -0.22, "x": 0},
        bargap=0.25,
    )
    return fig


# ------------------------------------------------------------------ bar charts


def _add_comparison_bars(
    fig: go.Figure,
    col: int,
    automated: float,
    baselines: list[float],
    format_value: Callable[[float], str],
    show_legend: bool,
) -> None:
    """One solid bar for the measured automated figure, three hatched ones for the baseline."""
    automated_x = "Automated check<br>(measured)"
    baseline_x = [f"Simulated baseline<br>{scenario}<br>(modelled)" for scenario in SCENARIOS]
    common = {"textposition": "outside", "cliponaxis": False, "textfont": {"size": 14}}
    fig.add_trace(
        go.Bar(
            x=[automated_x],
            y=[automated],
            text=[format_value(automated)],
            name=AUTOMATED_MEASURED,
            legendgroup="automated",
            showlegend=show_legend,
            marker=_solid(BLUE),
            **common,
        ),
        row=1,
        col=col,
    )
    fig.add_trace(
        go.Bar(
            x=baseline_x,
            y=baselines,
            text=[format_value(value) for value in baselines],
            name=BASELINE_MODELLED,
            legendgroup="baseline",
            showlegend=show_legend,
            marker=_BASELINE_STYLE,
            **common,
        ),
        row=1,
        col=col,
    )


def recall_figure(data: KpiData) -> go.Figure:
    """Rule recall and uncatchable recall side by side, on one 0 to 100% axis."""
    panels = (("rule_recall", "Rule mistakes"), ("uncatchable_recall", "Mistakes no rule covers"))
    titles = [f"{title} ({data.result(kpi).denominator:,} planted)" for kpi, title in panels]
    fig = make_subplots(
        rows=1, cols=2, shared_yaxes=True, subplot_titles=titles, horizontal_spacing=0.05
    )
    for col, (kpi, _) in enumerate(panels, start=1):
        value = data.result(kpi).value
        assert value is not None
        baselines = [data.compared(kpi, scenario).simulated_baseline for scenario in SCENARIOS]
        _add_comparison_bars(fig, col, value, baselines, fmt_share, show_legend=col == 1)
    fig.update_yaxes(
        range=[0, 1.2],
        tickvals=[0, 0.25, 0.5, 0.75, 1],
        tickformat=".0%",
        title_text="Share of planted mistakes caught",
        col=1,
    )
    fig.update_layout(barmode="overlay")
    return _layout(fig, 500)


def exceptions_figure(data: KpiData) -> go.Figure:
    """Failed submissions: the automated count and the baseline's expected rejections."""
    fig = make_subplots(rows=1, cols=1)
    measured = data.result("exceptions", "validation_failed").value
    assert measured is not None
    baselines = [data.compared("exceptions", scenario).simulated_baseline for scenario in SCENARIOS]
    _add_comparison_bars(fig, 1, measured, baselines, fmt_expected, show_legend=True)
    top = max([measured, *baselines])
    fig.update_yaxes(range=[0, top * 1.2], title_text="Submissions failing validation")
    fig.update_layout(barmode="overlay")
    return _layout(fig, 440)


def human_time_figure(data: KpiData) -> go.Figure:
    """Modelled hours, three scenarios, each with the baseline and both automated levels.

    Every bar is hatched because every bar is modelled. There is no difference column and no
    percentage: the page shows the figures and leaves the reading to the text beside them.
    """
    series = (
        (
            BASELINE_MODELLED,
            [data.compared("human_hours_total", s, "low").simulated_baseline for s in SCENARIOS],
            _BASELINE_STYLE,
        ),
        (
            "Automated, low assumptions (modelled)",
            [data.compared("human_hours_total", s, "low").automated for s in SCENARIOS],
            _AUTOMATED_LOW_STYLE,
        ),
        (
            "Automated, high assumptions (modelled)",
            [data.compared("human_hours_total", s, "high").automated for s in SCENARIOS],
            _AUTOMATED_HIGH_STYLE,
        ),
    )
    fig = go.Figure()
    for name, values, style in series:
        fig.add_trace(
            go.Bar(
                x=list(SCENARIOS),
                y=values,
                text=[fmt_hours(value) for value in values],
                name=name,
                marker=style,
                textposition="outside",
                cliponaxis=False,
                textfont={"size": 14},
            )
        )
    top = max(max(values) for _, values, _ in series)
    fig.update_yaxes(range=[0, top * 1.2], title_text="Modelled hours for the whole batch")
    fig.update_xaxes(title_text="Scenario of the simulated baseline")
    fig.update_layout(barmode="group", bargap=0.2, bargroupgap=0.08)
    return _layout(fig, 500)


# ------------------------------------------------------------------ processing time


def processing_figure(data: KpiData) -> go.Figure:
    """Every recorded upload as one point, on a log axis, with the summary lines from the file."""
    run = data.processing
    fig = make_subplots(
        rows=1,
        cols=2,
        shared_yaxes=True,
        subplot_titles=("Time by upload order", "Time by file size (data rows)"),
        horizontal_spacing=0.05,
    )
    for col in (1, 2):
        for over, name, symbol, size, color in (
            (False, "Up to 1 s (circle)", "circle", 8, BLUE),
            (True, "Over 1 s (dark diamond)", "diamond", 12, INK),
        ):
            points = [
                (i, u) for i, u in enumerate(run.uploads, start=1) if (u.seconds > 1.0) is over
            ]
            fig.add_trace(
                go.Scatter(
                    x=[i if col == 1 else u.data_rows for i, u in points],
                    y=[u.seconds for _, u in points],
                    mode="markers",
                    name=name,
                    legendgroup=name,
                    showlegend=col == 1,
                    text=[f"{u.file}, {u.data_rows:,} data rows" for _, u in points],
                    hovertemplate="%{text}<br>%{y:.3f} s<extra></extra>",
                    marker={
                        "symbol": symbol,
                        "size": size,
                        "color": color,
                        "opacity": 0.75 if not over else 1,
                        "line": {"color": "white", "width": 1},
                    },
                ),
                row=1,
                col=col,
            )
    lines = (
        (run.median_seconds, "dash", f"median {fmt_ms(run.median_seconds)}"),
        (run.p95_seconds, "dot", f"95th percentile {fmt_ms(run.p95_seconds)}"),
        (1.0, "solid", "1 s"),
    )
    for seconds, dash, label in lines:
        for col in (1, 2):
            fig.add_hline(
                y=seconds,
                line={"color": INK, "width": 1, "dash": dash},
                annotation_text=label if col == 2 else None,
                annotation_position="top right",
                annotation_bgcolor="rgba(255,255,255,0.85)",
                row=1,
                col=col,
            )
    low = math.log10(run.min_seconds / 1.3)
    high = math.log10(max(run.max_seconds, 1.0) * 1.6)
    fig.update_yaxes(
        type="log",
        range=[low, high],
        tickvals=list(LOG_TICKS),
        ticktext=[fmt_ms(tick) if tick < 1 else f"{tick:g} s" for tick in LOG_TICKS],
        title_text="Time per upload (log scale)",
        col=1,
    )
    fig.update_xaxes(title_text="Upload number (one after another)", col=1)
    fig.update_xaxes(title_text="Data rows in the file", col=2)
    return _layout(fig, 500)


# ------------------------------------------------------------------ text alternatives of the charts


def _scenarios(values: list[float], fmt: Callable[[float], str]) -> str:
    return ", ".join(
        f"{scenario} {fmt(value)}" for scenario, value in zip(SCENARIOS, values, strict=True)
    )


def alt_recall(data: KpiData) -> str:
    parts = []
    for kpi, title in (
        ("rule_recall", "Rule mistakes"),
        ("uncatchable_recall", "Mistakes no rule covers"),
    ):
        measured = data.result(kpi)
        baselines = [data.compared(kpi, s).simulated_baseline for s in SCENARIOS]
        parts.append(
            f"{title}: automated check, measured, {_fmt_share_result(measured)} "
            f"({fmt_count(measured)}); simulated baseline, modelled, "
            f"{_scenarios(baselines, fmt_share)}."
        )
    return "Bar chart in two panels, share of planted mistakes caught. " + " ".join(parts)


def alt_exceptions(data: KpiData) -> str:
    measured = data.result("exceptions", "validation_failed")
    assert measured.value is not None
    baselines = [data.compared("exceptions", s).simulated_baseline for s in SCENARIOS]
    return (
        "Bar chart, submissions failing validation: automated check, measured, "
        f"{fmt_expected(measured.value)}; simulated baseline, modelled expected rejections, "
        f"{_scenarios(baselines, fmt_expected)}."
    )


def alt_human_time(data: KpiData) -> str:
    def hours(level: str, baseline: bool) -> str:
        rows = [data.compared("human_hours_total", s, level) for s in SCENARIOS]
        return _scenarios(
            [r.simulated_baseline if baseline else r.automated for r in rows], fmt_hours
        )

    return (
        "Grouped bar chart of modelled hours for the whole batch in three scenarios of the "
        f"simulated baseline. Simulated baseline: {hours('low', baseline=True)}. "
        f"Automated, low assumptions: {hours('low', baseline=False)}. "
        f"Automated, high assumptions: {hours('high', baseline=False)}. All figures are modelled."
    )


def alt_processing(data: KpiData) -> str:
    run = data.processing
    return (
        f"Scatter plot of the time of each of {len(run.uploads)} recorded uploads on a "
        "logarithmic axis, by upload number and by file size. "
        f"Median {fmt_ms(run.median_seconds)}, "
        f"95th percentile {fmt_ms(run.p95_seconds)}, slowest {fmt_ms(run.max_seconds)}; "
        f"{run.over_one_second} uploads took over 1 s."
    )


# ------------------------------------------------------------------ tables shown under the charts


def quality_rows(data: KpiData) -> Rows:
    lines = (
        ("validation_pass_rate", "all", "Validation pass rate (VALIDATED over all submissions)"),
        (
            "validation_pass_rate",
            "validated_holding_an_uncatchable_mistake",
            "VALIDATED submissions that hold a mistake no rule covers",
        ),
        (
            "validation_pass_rate",
            "validated_holding_a_planted_rule_error",
            "VALIDATED submissions that hold a planted rule mistake",
        ),
        ("status_agreement", "all", "Final status equals the batch index's expected status"),
        ("precision", "all", "Precision (matched issues over matched plus false positives)"),
    )
    rows = [_quality_row(data.result(kpi, subset), label) for kpi, subset, label in lines]
    rows.append(_false_positive_row(data.result("false_positives"), "False positives, all kinds"))
    for subset in ("unlabelled_location", "wrong_code", "extra_on_labelled"):
        rows.append(_false_positive_row(data.result("false_positives", subset), f"   {subset}"))
    return rows


def _quality_row(result: KpiResult, label: str) -> dict[str, str]:
    return {
        "KPI": label,
        "Result": _fmt_share_result(result),
        "Count": fmt_count(result),
        "Basis": result.measure,
    }


def _false_positive_row(result: KpiResult, label: str) -> dict[str, str]:
    assert result.value is not None
    return {
        "KPI": label,
        "Result": f"{result.value:g} issues",
        "Count": f"out of {result.denominator:,} issues" if result.denominator else "",
        "Basis": result.measure,
    }


def recall_rows(data: KpiData) -> Rows:
    rows: Rows = []
    for kpi, title in (
        ("rule_recall", "Rule mistakes"),
        ("uncatchable_recall", "No-rule mistakes"),
    ):
        measured = data.result(kpi)
        rows.append(
            {
                "Mistakes": title,
                "Who": "Automated check",
                "Basis": measured.measure,
                "Recall": _fmt_share_result(measured),
                "Count": fmt_count(measured),
            }
        )
        for scenario in SCENARIOS:
            rows.append(
                {
                    "Mistakes": title,
                    "Who": f"Simulated baseline, {scenario}",
                    "Basis": "modelled (assumed)",
                    "Recall": fmt_share(data.compared(kpi, scenario).simulated_baseline),
                    "Count": "expected share",
                }
            )
    return rows


def recall_detail_rows(data: KpiData) -> Rows:
    """Rule recall by level and error code, uncatchable recall by mutation (all measured)."""
    rows: Rows = []
    for kpi, prefixes in (
        ("rule_recall", ("level=", "code=")),
        ("uncatchable_recall", ("mutation=",)),
    ):
        for prefix in prefixes:
            for result in data.results_with_prefix(kpi, prefix):
                rows.append(
                    {
                        "KPI": kpi,
                        "Subset": result.subset,
                        "Recall": _fmt_share_result(result),
                        "Count": fmt_count(result),
                    }
                )
    return rows


def exceptions_rows(data: KpiData) -> Rows:
    measured = data.result("exceptions", "validation_failed")
    assert measured.value is not None
    rows = [
        {
            "Who": "Automated check",
            "Basis": measured.measure,
            "Submissions failing validation": fmt_expected(measured.value),
        }
    ]
    for scenario in SCENARIOS:
        row = data.compared("exceptions", scenario)
        rows.append(
            {
                "Who": f"Simulated baseline, {scenario}",
                "Basis": "modelled (assumed)",
                "Submissions failing validation": (
                    f"{fmt_expected(row.simulated_baseline)} expected"
                ),
            }
        )
    return rows


def intervention_rows(data: KpiData) -> Rows:
    return [
        {
            "Simulated baseline scenario": scenario,
            "Automated check (measured)": fmt_share(
                data.compared("manual_intervention_rate", scenario).automated
            ),
            "Simulated baseline": fmt_share(
                data.compared("manual_intervention_rate", scenario).simulated_baseline
            ),
        }
        for scenario in SCENARIOS
    ]


def _hours_and_minutes(hours: float, minutes: float) -> str:
    return f"{fmt_hours(hours)} ({minutes:.2f} min per submission)"


def human_time_rows(data: KpiData) -> Rows:
    def cell(scenario: str, level: str, baseline: bool) -> str:
        hours = data.compared("human_hours_total", scenario, level)
        minutes = data.compared("human_minutes_per_submission", scenario, level)
        if baseline:
            return _hours_and_minutes(hours.simulated_baseline, minutes.simulated_baseline)
        return _hours_and_minutes(hours.automated, minutes.automated)

    return [
        {
            "Simulated baseline scenario": SCENARIO_NOTES[scenario],
            "Simulated baseline (modelled)": cell(scenario, "low", baseline=True),
            "Automated, low assumptions (modelled)": cell(scenario, "low", baseline=False),
            "Automated, high assumptions (modelled)": cell(scenario, "high", baseline=False),
        }
        for scenario in SCENARIOS
    ]


def human_breakdown_rows(data: KpiData) -> Rows:
    """Minutes by activity left in the automated flow, for every scenario and level."""
    rows: Rows = []
    for scenario in SCENARIOS:
        for level in LEVELS:
            row = {"Simulated baseline scenario": scenario, "Automated assumptions": level}
            for part in HUMAN_PARTS:
                if part in SEGMENTS:
                    row[f"{SEGMENTS[part]} (min)"] = (
                        f"{data.human_minutes(scenario, level, part):,.1f}"
                    )
            row["Total (min)"] = f"{data.human_minutes(scenario, level, 'total'):,.1f}"
            rows.append(row)
    return rows


def processing_facts(data: KpiData) -> Rows:
    run = data.processing
    facts = (
        ("Recorded on", run.recorded_on.isoformat()),
        (
            "Uploads that reached a final state",
            f"{run.reached_final_state:,} of {len(run.uploads):,}",
        ),
        ("Median", fmt_ms(run.median_seconds)),
        ("Mean", fmt_ms(run.mean_seconds)),
        ("95th percentile", fmt_ms(run.p95_seconds)),
        ("Fastest", fmt_ms(run.min_seconds)),
        ("Slowest", fmt_ms(run.max_seconds)),
        ("First upload", fmt_ms(run.first_upload_seconds)),
        (
            "Uploads that took over 1 s (counted from the recorded times)",
            f"{run.over_one_second:,} of {len(run.uploads):,}",
        ),
        ("All uploads, one after another", f"{run.total_seconds:.1f} s"),
        ("Stored results compared with the engine", f"{run.compared_with_engine:,}"),
        ("Differences found", f"{run.disagreements:,}"),
    )
    return [{"Processing time, recorded run": label, "Value": value} for label, value in facts]


def upload_rows(data: KpiData) -> Rows:
    return [
        {
            "Upload": str(number),
            "File": upload.file,
            "Data rows": f"{upload.data_rows:,}",
            "Seconds": f"{upload.seconds:.3f}",
            "Outcome": upload.outcome,
        }
        for number, upload in enumerate(data.processing.uploads, start=1)
    ]


def not_measurable_rows(data: KpiData) -> Rows:
    return [
        {
            "KPI": KPI_LABELS.get(kpi, kpi),
            "Status": "Not measurable from this batch",
            "Value": "none",
            "Reason": data.result(kpi).note,
        }
        for kpi in NOT_MEASURABLE
    ]
