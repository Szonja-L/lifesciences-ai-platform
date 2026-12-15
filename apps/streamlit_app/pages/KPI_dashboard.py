"""The KPI page (Streamlit multipage; opens from the sidebar of Home.py).

Draws what `kpi_data` read from the committed files in `evaluation/kpis/v1/`. It recomputes
no KPI, calls no API and needs no database (ADR 0022). Text that came from a file goes
through a table or `st.text`, never into a Markdown box (the rule of ADR 0008); the Markdown
below is fixed wording, or has only counts and a date that the loader has checked.

Wording rule: no sentence here claims a gain in money or time. Differences are "modelled".
"""

import plotly.graph_objects as go
import streamlit as st

import kpi_charts as charts
import kpi_data
from kpi_data import KpiData, KpiDataError
from lifesciences_platform.reporting.validation_report import neutralise_formula

CHART_CONFIG = {"displayModeBar": False}


def show_table(rows: charts.Rows) -> None:
    """Small tables use `st.table` (real HTML), which assistive technology can read."""
    st.table(rows)


def show_chart(figure: go.Figure, alt: str) -> None:
    """A chart with its text description for screen readers; its table follows on the page."""
    st.plotly_chart(figure, width="stretch", config=CHART_CONFIG, alt=alt)


def show_problems(error: KpiDataError) -> None:
    st.error(
        "The KPI results cannot be shown. Nothing is estimated or filled in to replace "
        "what is missing."
    )
    for problem in error.problems:
        st.text(f"- {problem}")
    st.text(f"Expected folder: {kpi_data.DEFAULT_DIR}")
    st.text(
        "Restore the committed files (git checkout -- evaluation/kpis/v1) or regenerate them: "
        f"see {kpi_data.KPIS_PATH}, section Reproduce."
    )


def read_first(data: KpiData) -> None:
    st.warning(
        "**Read this first**\n\n"
        "- **Synthetic data.** The 200 submissions of batch `v1` were generated, and the mix "
        "of planted mistakes is assumed. Every figure describes this batch only.\n"
        "- **Simulated baseline.** Every comparison is with a *simulated baseline*: a model "
        "of manual checking built from assumed values. Nobody was timed and nobody checked "
        "these files by hand. A difference between it and the automated check is modelled, "
        "not observed.\n"
        "- **Rule recall is not a blind first result.** Task 5.1 compared the validator with "
        "the labels once before these KPIs were computed, and the validator and the batch "
        "generator were written from the same specification. High recall on planted rule "
        "mistakes is close to a conformance test.\n"
        f"- **Processing time is one recorded run on one machine**, recorded on "
        f"{data.processing.recorded_on.isoformat()}. Another run gives other numbers.\n"
        "- Not clinical decision support."
    )
    st.markdown(
        "Assumptions behind the comparisons: "
        f"[simulated baseline]({kpi_data.BASELINE_ASSUMPTIONS_URL}) "
        f"(`{kpi_data.BASELINE_PATH}`, section Assumptions) and "
        f"[human minutes left in the automated flow]({kpi_data.AUTOMATED_ASSUMPTIONS_URL}) "
        f"(`{kpi_data.KPIS_PATH}`). Both sets are assumed and open to change."
    )


def key_to_the_page() -> None:
    st.markdown(
        "**How to read the charts**\n\n"
        "- **Solid fill: measured** on the batch. **Hatched fill: modelled** from assumed "
        "values. **Dots and diamonds: single recorded uploads.** **Not measurable: no figure "
        "at all** (last section).\n"
        "- Blue is the automated check and orange is the simulated baseline, but colour is "
        "only a second cue: every bar has its value and a name in words, and a table sits "
        "under every chart."
    )


def quality_section(data: KpiData) -> None:
    st.header("Quality of the check")
    st.caption("Basis: measured on the synthetic batch by running the rule set on every file.")
    show_table(charts.quality_rows(data))
    st.markdown(
        "A submission that passes can still hold a mistake no rule covers. See the next section."
    )


def recall_section(data: KpiData) -> None:
    st.header("Mistakes caught: rule mistakes and mistakes no rule covers")
    st.caption(
        "Basis: the automated check is measured; the simulated baseline is modelled from "
        "assumed miss rates, shown at all three scenarios."
    )
    show_chart(charts.recall_figure(data), charts.alt_recall(data))
    show_table(charts.recall_rows(data))
    st.markdown(
        "The right-hand panel is zero for the automated check by construction: rule set v1 "
        "has no rule for these mistakes. It is shown beside rule recall so that rule recall "
        "cannot be read as recall over all mistakes."
    )
    with st.expander("Recall by level, error code and kind of mistake"):
        show_table(charts.recall_detail_rows(data))


def exceptions_section(data: KpiData) -> None:
    st.header("Exceptions and manual intervention")
    st.subheader("Submissions failing validation")
    st.caption(
        "Basis: the automated count is measured; the simulated baseline's expected rejections "
        "are modelled, and include rejections for mistakes a person might notice that no rule "
        "covers."
    )
    show_chart(charts.exceptions_figure(data), charts.alt_exceptions(data))
    show_table(charts.exceptions_rows(data))
    st.subheader("Manual intervention rate")
    st.markdown(
        "Here a submission needs a person only if the automated flow leaves it without a "
        "final state. Failed submissions go back to the client with a report, so they are "
        "exceptions, not interventions. The simulated baseline's 100% is true by definition "
        "(a person opens every file), so it is a table and not a chart."
    )
    show_table(charts.intervention_rows(data))
    st.text(data.compared("manual_intervention_rate", "central").note)


def human_time_section(data: KpiData) -> None:
    st.header("Human time per batch (modelled)")
    st.caption(
        "Basis: every bar is modelled. Both sides rest on assumed minutes: the simulated "
        "baseline on its own assumptions, the automated flow on the low and high assumptions "
        "for the steps staff still do."
    )
    show_chart(charts.human_time_figure(data), charts.alt_human_time(data))
    show_table(charts.human_time_rows(data))
    st.markdown(
        "- The low assumptions give 0 hours because they say nobody looks at a status, the "
        "client reads the report and nothing is copied. That is an assumption, not something "
        "observed.\n"
        "- The high level costs an email and a copied row at the rates of the baseline "
        "scenario shown beside it.\n"
        "- The figures are modelled. The page shows both sides and draws no conclusion from "
        "the gap between them."
    )
    with st.expander("What the automated flow still contains, in minutes"):
        show_table(charts.human_breakdown_rows(data))


def processing_section(data: KpiData) -> None:
    run = data.processing
    st.header("Processing time (one recorded run)")
    st.caption(
        "Basis: recorded, not reproduced. Time from sending an upload to receiving its final "
        "status, with validation inside that request. One run, one machine, no concurrency, "
        "not compared with human minutes."
    )
    show_table(charts.processing_facts(data))
    show_chart(charts.processing_figure(data), charts.alt_processing(data))
    st.markdown(
        "The vertical axis is logarithmic, so the fastest and the slowest uploads fit in one "
        "chart. The lines mark the median, the 95th percentile and 1 second as recorded in "
        "the file. The right-hand panel plots the same uploads against file size so that "
        "the two can be compared. **The cause of the slow uploads has not been investigated.**"
    )
    st.text(f"Setup: {run.setup}")
    st.text(
        f"Python {run.python_version}, {run.platform}; API {run.api_version}; "
        f"rules {run.rule_set_version}"
    )
    st.text(f"Measured: {run.definition}")
    st.markdown("The times leave out a real network, the client preparing the file and any person.")
    with st.expander("All recorded uploads"):
        st.dataframe(
            [
                {key: neutralise_formula(value) for key, value in row.items()}
                for row in charts.upload_rows(data)
            ],
            hide_index=True,
            width="stretch",
        )


def not_measurable_section(data: KpiData) -> None:
    st.header("Not measurable from this batch")
    st.markdown(
        "These KPIs of the intake specification have no figure, because the batch cannot "
        "supply one. Nothing is estimated in their place, and none has a simulated baseline."
    )
    show_table(charts.not_measurable_rows(data))


def mismatches_section(data: KpiData) -> None:
    st.header("Differences between the check and the labels")
    if not data.mismatches:
        st.markdown("`mismatches.csv` lists no difference for this batch.")
        return
    st.markdown("Every difference listed in `mismatches.csv`:")
    st.dataframe(
        [{key: neutralise_formula(value) for key, value in row.items()} for row in data.mismatches],
        hide_index=True,
        width="stretch",
    )


def main() -> None:
    st.set_page_config(page_title="KPI dashboard", layout="wide")
    st.title("Intake KPIs on a synthetic batch")
    try:
        data = kpi_data.load_kpi_data(kpi_data.DEFAULT_DIR)
    except KpiDataError as error:
        show_problems(error)
        st.stop()

    read_first(data)
    key_to_the_page()
    quality_section(data)
    recall_section(data)
    exceptions_section(data)
    human_time_section(data)
    processing_section(data)
    not_measurable_section(data)
    mismatches_section(data)


main()
