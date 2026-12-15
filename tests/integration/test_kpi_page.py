"""The KPI page, run headless with Streamlit's `AppTest` on the committed results.

The page reads files only: no API client is stubbed because none exists on this page, and no
database is needed. Damaged copies of the committed files are put in `tmp_path` and the page
is pointed at them, to see what a reader gets when a file is missing or unreadable.
"""

import re
import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import kpi_data
from kpi_data import (
    BASELINE_ASSUMPTIONS_URL,
    COMPARISON_FILE,
    MISMATCHES_FILE,
    NOT_MEASURABLE,
    PROCESSING_FILE,
    RESULTS_FILE,
    SCENARIOS,
    load_kpi_data,
)

PAGE = Path(__file__).parents[2] / "apps" / "streamlit_app" / "pages" / "KPI_dashboard.py"
TIMEOUT_SECONDS = 60  # the first run imports pandas, pyarrow and plotly, which is slow on Windows
CLAIMS = re.compile(r"\b(sav\w*|roi|return on investment|payback)\b", re.IGNORECASE)


def run() -> AppTest:
    app = AppTest.from_file(str(PAGE), default_timeout=TIMEOUT_SECONDS)
    app.run()
    assert not app.exception
    return app


def page_text(app: AppTest) -> str:
    """Every piece of text and every table cell on the page, plus the text inside the charts."""
    groups = (
        app.title,
        app.header,
        app.subheader,
        app.markdown,
        app.caption,
        app.text,
        app.warning,
        app.error,
    )
    parts = [str(element.value) for group in groups for element in group]
    parts += [table.value.to_string() for table in (*app.table, *app.dataframe)]
    parts += [f"{chart.proto.spec} {chart.proto.alt}" for chart in app.get("plotly_chart")]
    return "\n".join(parts)


@pytest.fixture
def damaged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of the committed files, which the page is pointed at."""
    for name in (RESULTS_FILE, COMPARISON_FILE, MISMATCHES_FILE, PROCESSING_FILE):
        shutil.copy(kpi_data.DEFAULT_DIR / name, tmp_path / name)
    monkeypatch.setattr(kpi_data, "DEFAULT_DIR", tmp_path)
    return tmp_path


# ------------------------------------------------------------------ the committed results


def test_page_draws_every_chart_and_table_without_error() -> None:
    app = run()

    assert app.title[0].value == "Intake KPIs on a synthetic batch"
    assert len(app.get("plotly_chart")) == 4
    assert len(app.table) == 9
    assert not app.error


def test_page_says_the_batch_is_synthetic_and_the_baseline_simulated() -> None:
    text = page_text(run())

    assert "Synthetic data" in text
    assert "simulated baseline" in text.lower()
    assert "not observed" in text
    assert "Nobody was timed" in text


def test_page_says_rule_recall_is_not_blind_and_time_is_one_run_on_one_machine() -> None:
    text = page_text(run())
    recorded_on = load_kpi_data().processing.recorded_on.isoformat()

    assert "Rule recall is not a blind first result" in text
    assert "conformance test" in text
    assert f"one recorded run on one machine**, recorded on {recorded_on}" in text.replace("\n", "")


def test_page_links_the_assumptions() -> None:
    app = run()
    markdown = " ".join(str(element.value) for element in app.markdown)

    assert f"({BASELINE_ASSUMPTIONS_URL})" in markdown
    assert "docs/evaluation/baseline.md" in markdown
    assert "docs/evaluation/kpis.md" in markdown


def test_page_shows_all_three_scenarios_and_both_levels_in_the_human_time_table() -> None:
    app = run()

    human = next(t.value for t in app.table if "Automated, low assumptions (modelled)" in t.value)
    assert [row.split(" ")[0] for row in human["Simulated baseline scenario"]] == list(SCENARIOS)
    assert "Automated, high assumptions (modelled)" in human.columns
    chart = next(c for c in app.get("plotly_chart") if "Automated, high" in c.proto.spec)
    assert "Automated, low assumptions (modelled)" in chart.proto.spec


def test_rule_recall_and_uncatchable_recall_are_in_one_chart_side_by_side() -> None:
    app = run()

    chart = next(c for c in app.get("plotly_chart") if "Mistakes no rule covers" in c.proto.spec)
    assert "Rule mistakes (" in chart.proto.spec


def test_every_chart_has_a_text_description_for_screen_readers() -> None:
    charts = run().get("plotly_chart")

    assert len(charts) == 4
    for chart in charts[:3]:
        assert all(scenario in chart.proto.alt for scenario in SCENARIOS)
    assert "logarithmic axis" in charts[3].proto.alt


def test_the_three_not_measurable_kpis_are_shown_with_their_reasons() -> None:
    app = run()
    data = load_kpi_data()

    table = next(
        t.value for t in app.table if "Not measurable from this batch" in t.value.to_string()
    )
    assert list(table["Reason"]) == [data.result(kpi).note for kpi in NOT_MEASURABLE]
    assert set(table["Value"]) == {"none"}
    assert "Report time per submission" in list(table["KPI"])


def test_page_says_the_slow_uploads_are_unexplained_and_shows_the_skew() -> None:
    app = run()
    text = page_text(app)
    run_data = load_kpi_data().processing

    assert "has not been investigated" in text
    assert f"{run_data.over_one_second} of {len(run_data.uploads)}" in text
    assert "95th percentile" in text and "Slowest" in text and "Median" in text
    assert "logarithmic" in text


def test_page_claims_no_gain_anywhere() -> None:
    assert CLAIMS.search(page_text(run())) is None


def test_the_page_is_not_a_clinical_tool() -> None:
    assert "Not clinical decision support" in page_text(run())


# ------------------------------------------------------------------ damaged files


def test_a_missing_file_stops_the_page_and_names_the_file(damaged: Path) -> None:
    (damaged / COMPARISON_FILE).unlink()

    app = AppTest.from_file(str(PAGE), default_timeout=TIMEOUT_SECONDS).run()

    assert not app.exception
    assert "cannot be shown" in app.error[0].value
    assert "Nothing is estimated" in app.error[0].value
    assert any("comparison.csv: the file is missing" in text.value for text in app.text)
    assert not app.get("plotly_chart")
    assert not app.table


def test_a_missing_column_is_named_on_the_page(damaged: Path) -> None:
    path = damaged / RESULTS_FILE
    lines = path.read_text(encoding="utf-8").splitlines()
    header = lines[0].split(",")
    index = header.index("denominator")
    rewritten = [",".join(c for i, c in enumerate(line.split(",")) if i != index) for line in lines]
    path.write_text("\n".join(rewritten) + "\n", encoding="utf-8")

    app = AppTest.from_file(str(PAGE), default_timeout=TIMEOUT_SECONDS).run()

    assert any("results.csv: the column(s) denominator are missing" in t.value for t in app.text)
    assert not app.get("plotly_chart")


def test_an_unreadable_value_is_named_on_the_page(damaged: Path) -> None:
    path = damaged / COMPARISON_FILE
    path.write_text(path.read_text("utf-8").replace("0.9147", "ninety", 1), encoding="utf-8")

    app = AppTest.from_file(str(PAGE), default_timeout=TIMEOUT_SECONDS).run()

    assert any("'ninety' is not a number" in text.value for text in app.text)
    assert not app.get("plotly_chart")


def test_differences_between_check_and_labels_are_listed_and_guarded(damaged: Path) -> None:
    (damaged / MISMATCHES_FILE).write_text(
        "kind,file,row,column,code,severity,detail\n"
        "false_positive,sub-001.csv,3,assay,MISSING_VALUE,error,=1+1\n",
        encoding="utf-8",
    )

    app = AppTest.from_file(str(PAGE), default_timeout=TIMEOUT_SECONDS).run()

    assert not app.exception
    shown = app.dataframe[-1].value
    assert shown.iloc[0]["detail"] == "'=1+1"  # guarded, because the table can be exported
