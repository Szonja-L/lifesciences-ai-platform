"""The dashboard's figures and tables, built from the committed results.

They check what the page promises: every scenario and both human-time levels are drawn, solid
means measured and hatched means modelled, every bar carries its value as text, and nothing
reads as a gain. Hover is not relied on for anything.
"""

import re
from typing import Any

import pytest

import kpi_charts as charts
from kpi_data import HUMAN_COMPARISONS, LEVELS, NOT_MEASURABLE, SCENARIOS, KpiData, load_kpi_data

# Words that would turn a modelled difference into a claimed gain. None may appear anywhere.
CLAIMS = re.compile(r"\b(sav\w*|roi|return on investment|payback)\b", re.IGNORECASE)


@pytest.fixture(scope="module")
def data() -> KpiData:
    return load_kpi_data()


def hatched(trace: Any) -> bool:
    return bool(trace.marker.pattern.shape)


def all_table_text(data: KpiData) -> str:
    tables = [
        charts.quality_rows(data),
        charts.recall_rows(data),
        charts.recall_detail_rows(data),
        charts.exceptions_rows(data),
        charts.intervention_rows(data),
        charts.human_time_rows(data),
        charts.human_breakdown_rows(data),
        charts.processing_facts(data),
        charts.not_measurable_rows(data),
    ]
    return " ".join(
        f"{key} {value}" for rows in tables for row in rows for key, value in row.items()
    )


# ------------------------------------------------------------------ recall: both kinds side by side


def test_recall_figure_has_rule_and_uncatchable_recall_side_by_side(data: KpiData) -> None:
    fig = charts.recall_figure(data)

    titles = [annotation.text for annotation in fig.layout.annotations]
    assert titles == [
        f"Rule mistakes ({data.result('rule_recall').denominator:,} planted)",
        f"Mistakes no rule covers ({data.result('uncatchable_recall').denominator:,} planted)",
    ]
    assert len(fig.data) == 4  # an automated bar and three baseline bars in each panel


def test_recall_bars_are_solid_when_measured_and_hatched_when_modelled(data: KpiData) -> None:
    fig = charts.recall_figure(data)

    automated = [t for t in fig.data if t.name == charts.AUTOMATED_MEASURED]
    baseline = [t for t in fig.data if t.name == charts.BASELINE_MODELLED]
    assert len(automated) == len(baseline) == 2
    assert not any(hatched(t) for t in automated)
    assert all(hatched(t) for t in baseline)


def test_recall_shows_all_three_baseline_scenarios_with_their_values(data: KpiData) -> None:
    fig = charts.recall_figure(data)

    for index, kpi in ((1, "rule_recall"), (3, "uncatchable_recall")):
        trace = fig.data[index]
        assert [str(x).split("<br>")[1] for x in trace.x] == list(SCENARIOS)
        assert list(trace.y) == [data.compared(kpi, s).simulated_baseline for s in SCENARIOS]
        assert list(trace.text) == [
            charts.fmt_share(data.compared(kpi, s).simulated_baseline) for s in SCENARIOS
        ]


def test_every_bar_carries_its_value_as_text(data: KpiData) -> None:
    figures = [
        charts.recall_figure(data),
        charts.exceptions_figure(data),
        charts.human_time_figure(data),
    ]

    for fig in figures:
        for trace in fig.data:
            assert len(trace.text) == len(trace.y) > 0
            assert all(text.strip() for text in trace.text)


def test_the_measured_bar_shows_the_file_value(data: KpiData) -> None:
    fig = charts.recall_figure(data)

    assert fig.data[0].y[0] == data.result("rule_recall").value
    assert fig.data[2].y[0] == data.result("uncatchable_recall").value


def test_exceptions_chart_has_the_automated_count_and_three_scenarios(data: KpiData) -> None:
    fig = charts.exceptions_figure(data)

    assert list(fig.data[0].y) == [data.result("exceptions", "validation_failed").value]
    assert list(fig.data[1].y) == [
        data.compared("exceptions", s).simulated_baseline for s in SCENARIOS
    ]


# ------------------------------------------------------------------ human time: all scenarios


def test_human_time_chart_shows_every_scenario_and_both_levels(data: KpiData) -> None:
    fig = charts.human_time_figure(data)

    names = [trace.name for trace in fig.data]
    assert names == [
        charts.BASELINE_MODELLED,
        "Automated, low assumptions (modelled)",
        "Automated, high assumptions (modelled)",
    ]
    for trace in fig.data:
        assert list(trace.x) == list(SCENARIOS)
    for level, trace in zip(LEVELS, fig.data[1:], strict=True):
        assert list(trace.y) == [
            data.compared("human_hours_total", s, level).automated for s in SCENARIOS
        ]
    assert list(fig.data[0].y) == [
        data.compared("human_hours_total", s, "low").simulated_baseline for s in SCENARIOS
    ]


def test_every_human_time_bar_is_hatched_because_every_one_is_modelled(data: KpiData) -> None:
    fig = charts.human_time_figure(data)

    assert all(hatched(trace) for trace in fig.data)
    shapes = {trace.marker.pattern.shape for trace in fig.data}
    assert len(shapes) == 3  # the three series differ by pattern as well as by colour


def test_human_time_table_has_nine_cells_labelled_modelled(data: KpiData) -> None:
    rows = charts.human_time_rows(data)

    assert [row["Simulated baseline scenario"].split(" ")[0] for row in rows] == list(SCENARIOS)
    for row in rows:
        assert len(row) == 4
        assert all("modelled" in key for key in list(row)[1:])
        for value in list(row.values())[1:]:
            assert re.fullmatch(r"\d+\.\d\d h \(\d+\.\d\d min per submission\)", value)


def test_breakdown_lists_every_scenario_and_level(data: KpiData) -> None:
    rows = charts.human_breakdown_rows(data)

    assert [(r["Simulated baseline scenario"], r["Automated assumptions"]) for r in rows] == [
        (scenario, level) for scenario in SCENARIOS for level in LEVELS
    ]


# ------------------------------------------------------------------ processing time


def test_processing_chart_is_log_scaled_and_marks_slow_uploads_by_shape(data: KpiData) -> None:
    fig = charts.processing_figure(data)

    assert fig.layout.yaxis.type == "log"
    count = len(data.processing.uploads)
    slow = [t for t in fig.data if t.marker.symbol == "diamond"]
    fast = [t for t in fig.data if t.marker.symbol == "circle"]
    assert len(slow) == len(fast) == 2  # one of each in both panels
    assert all(len(a.y) + len(b.y) == count for a, b in ((fast[0], slow[0]), (fast[1], slow[1])))
    assert all(len(t.y) == data.processing.over_one_second for t in slow)


def test_processing_chart_draws_median_95th_percentile_and_one_second(data: KpiData) -> None:
    fig = charts.processing_figure(data)

    drawn = sorted({round(shape.y0, 4) for shape in fig.layout.shapes})
    expected = sorted(
        {
            round(data.processing.median_seconds, 4),
            round(data.processing.p95_seconds, 4),
            1.0,
        }
    )
    assert drawn == expected


def test_processing_facts_show_the_skew_and_the_unexplained_count(data: KpiData) -> None:
    facts = {
        row["Processing time, recorded run"]: row["Value"] for row in charts.processing_facts(data)
    }

    for label in ("Median", "Mean", "95th percentile", "Fastest", "Slowest"):
        assert facts[label].endswith(" ms")
    over = next(v for k, v in facts.items() if k.startswith("Uploads that took over 1 s"))
    assert over == f"{data.processing.over_one_second} of {len(data.processing.uploads)}"


def test_every_upload_is_in_the_table(data: KpiData) -> None:
    assert len(charts.upload_rows(data)) == len(data.processing.uploads)


# ------------------------------------------------------------------ the rest of the tables


def test_recall_table_has_the_automated_check_and_all_scenarios_for_both_kinds(
    data: KpiData,
) -> None:
    rows = charts.recall_rows(data)

    for title in ("Rule mistakes", "No-rule mistakes"):
        who = [row["Who"] for row in rows if row["Mistakes"] == title]
        assert who == ["Automated check", *(f"Simulated baseline, {s}" for s in SCENARIOS)]
    assert {row["Basis"] for row in rows} == {"measured", "modelled (assumed)"}


def test_not_measurable_rows_keep_their_reason_and_have_no_value(data: KpiData) -> None:
    rows = charts.not_measurable_rows(data)

    assert len(rows) == len(NOT_MEASURABLE) == 3
    for row, kpi in zip(rows, NOT_MEASURABLE, strict=True):
        assert row["Value"] == "none"
        assert row["Status"] == "Not measurable from this batch"
        assert row["Reason"] == data.result(kpi).note != ""


def test_intervention_table_shows_every_scenario(data: KpiData) -> None:
    rows = charts.intervention_rows(data)

    assert [row["Simulated baseline scenario"] for row in rows] == list(SCENARIOS)


def test_no_table_or_chart_text_claims_a_gain(data: KpiData) -> None:
    figures = [
        charts.recall_figure(data),
        charts.exceptions_figure(data),
        charts.human_time_figure(data),
        charts.processing_figure(data),
    ]
    text = all_table_text(data)
    for fig in figures:
        text += " " + " ".join(str(trace.name) for trace in fig.data)
        text += " " + " ".join(a.text or "" for a in fig.layout.annotations)

    assert CLAIMS.search(text) is None


def test_compared_kpis_are_all_covered(data: KpiData) -> None:
    for kpi in HUMAN_COMPARISONS:
        assert all(data.compared(kpi, s, level) for s in SCENARIOS for level in LEVELS)


# ------------------------------------------------------------------ text alternatives


def test_text_alternatives_state_every_scenario_and_figure(data: KpiData) -> None:
    for alt in (charts.alt_recall(data), charts.alt_exceptions(data), charts.alt_human_time(data)):
        assert all(scenario in alt for scenario in SCENARIOS)
    recall = charts.alt_recall(data)
    for kpi in ("rule_recall", "uncatchable_recall"):
        for scenario in SCENARIOS:
            assert charts.fmt_share(data.compared(kpi, scenario).simulated_baseline) in recall
    hours = charts.alt_human_time(data)
    for level in LEVELS:
        for scenario in SCENARIOS:
            assert (
                charts.fmt_hours(data.compared("human_hours_total", scenario, level).automated)
                in hours
            )
    assert "Automated, low assumptions" in hours
    assert "Automated, high assumptions" in hours


def test_processing_text_alternative_gives_the_skew(data: KpiData) -> None:
    alt = charts.alt_processing(data)

    assert charts.fmt_ms(data.processing.median_seconds) in alt
    assert charts.fmt_ms(data.processing.max_seconds) in alt
    assert f"{data.processing.over_one_second} uploads took over 1 s" in alt


def test_text_alternatives_claim_no_gain(data: KpiData) -> None:
    alts = " ".join(
        f(data)
        for f in (
            charts.alt_recall,
            charts.alt_exceptions,
            charts.alt_human_time,
            charts.alt_processing,
        )
    )

    assert CLAIMS.search(alts) is None


# ------------------------------------------------------------------ formatting


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(0.0879, "88 ms"), (3.2721, "3,272 ms"), (14.5862, "14,586 ms"), (0.0457, "46 ms")],
)
def test_milliseconds_are_written_as_in_the_report(seconds: float, text: str) -> None:
    assert charts.fmt_ms(seconds) == text


@pytest.mark.parametrize(
    ("value", "text"), [(0.9147, "91.5%"), (1.0, "100.0%"), (0.0, "0.0%"), (0.7367, "73.7%")]
)
def test_shares_are_written_with_one_decimal(value: float, text: str) -> None:
    assert charts.fmt_share(value) == text


@pytest.mark.parametrize(
    ("value", "text"), [(98.0, "98"), (105.95, "105.95"), (93.82, "93.82"), (112.1, "112.1")]
)
def test_expected_counts_keep_the_figures_of_the_file(value: float, text: str) -> None:
    assert charts.fmt_expected(value) == text
