# ADR 0022: The KPI dashboard reads committed results and says how each figure was obtained

- Status: accepted
- Date: 2026-12-15
- Task: 5.4 (run ahead of its phase)

## Context

Task 5.3 committed the intake KPIs of synthetic batch `v1` (ADR 0021), and the simulated baseline they are compared with (ADR 0020). Both are easy to misread on a chart: a modelled bar looks as solid as a measured one, a baseline of 100% that is true by definition looks like a result, and a skewed processing time looks like one number. The page is also the part of the project a visitor sees first.

## Decisions

**The page reads the four committed files and nothing else.** `evaluation/kpis/v1/` (`results.csv`, `comparison.csv`, `mismatches.csv`, `processing_time.json`) is the only input. The page recomputes no KPI, calls no API and needs no database, so it shows exactly what the freshness test of task 5.3 checks and cannot drift from it. The one derived figure is the count of uploads over 1 s, taken from the recorded per-upload times (the summary in the file does not hold it); a test compares it with the figure quoted in `docs/evaluation/kpis.md`.

**Loading is a plain module that refuses what it cannot read.** `apps/streamlit_app/kpi_data.py` has no Streamlit import and is tested alone. It collects every problem (missing file, empty file, absent column, unreadable value, unknown measure, repeated row, missing scenario or human-time level, bad JSON) and the page then stops and lists them. All four files are required: a page without `comparison.csv` could show recall without its baseline. A row the page draws as "measured" that the file marks otherwise also stops the page, because chart texture is chosen from what the page expects. Nothing is estimated in place of a gap.

**Charts are built in a second plain module, the page only draws.** `kpi_charts.py` builds the Plotly figures, tables and text alternatives; `pages/KPI_dashboard.py` calls them. This follows ADR 0008 (`api_client.py` does the work, `Home.py` draws). Text that came from a file goes into a table or `st.text`, never a Markdown box.

**How a figure was obtained is shown by texture and by words, not by colour.** Solid fill: measured. Hatched fill: modelled from assumed values. Dots and diamonds: single recorded uploads. Not measurable: no chart and no value, a table row with its reason. Hue only says who (blue automated, orange simulated baseline; an Okabe-Ito pair, checked for separation under the common kinds of colour blindness). The orange fails a 3:1 contrast test on white, so bars have dark outlines and a text label with the value, a name in words (`Simulated baseline, central (modelled)`), a visible table under every chart and a description for screen readers (`alt`). Nothing depends on hover.

**Every comparison shows all three scenarios, and both human-time levels.** The recall and exception charts have the measured bar and the baseline at `all_low`, `central` and `all_high`. The human-time chart has three bars per scenario (baseline, automated at low assumptions, automated at high assumptions). There is no difference column, no percentage and no sentence about a gain: the figures are modelled and the page leaves the reading to the reader. A test fails if a word such as "saving", "saved" or "ROI" appears anywhere on the page, in a chart or in a text alternative; for that reason the page does not use the word even to deny a gain.

**Rule recall and mistakes no rule covers sit side by side** in one chart on one axis, so high rule recall cannot be read as recall over everything. The 100% manual-intervention baseline is a table, not a bar, because it is true by definition.

**Processing time is shown as skewed.** Median, mean, 95th percentile, fastest, slowest, first upload and the uploads over 1 s are listed. Every recorded upload is one point on a log axis, once by upload order and once by file size, with lines at the median, 95th percentile and 1 s. The page states that the cause of the slow uploads has not been investigated, and that this is one run on one machine on the recorded date.

**Plotly, in the `app` extra only.** Streamlit's own charts cannot do hatched fills, a log axis, reference lines or marker shapes. Plotly ships no type information, so `pyproject.toml` has one mypy override (`ignore_missing_imports` for `plotly.*`); strict mode stays on everywhere else.

**Links to the assumptions** point at `baseline.md` and `kpis.md` on the repository's GitHub site, with the plain path beside each link. They work once those files are on `main`.

## Trade-offs and known limitations

- The page shows what was committed. After a rule change the freshness test fails until the results are regenerated; the page is never ahead of the files.
- Strict loading means a harmless extra column is fine but a renamed KPI row stops the page. That is intended: a renamed row means the page would show something other than it says.
- Plotly figures are not keyboard accessible. The tables and `alt` texts are the accessible route; the charts are a second view of them.
- The hatched fills and the layout were not looked at in a browser in the session that built them (no browser was available); the tests check the figures' data, patterns and text, not how they render.
- A static sentence on the page that describes a result (for example, that the low assumptions give zero hours) is true for this batch; a regenerated batch needs the sentence read again.
- The link base URL is a constant in `kpi_data.py`.

## Dependencies added

`plotly>=6.0` in the `app` extra, for the charts. Installed: 7.2.0.

## Not decided here

A Power BI export (optional in the task block, not built), page-level data selection (a second batch or rule set), deployment of the page.
