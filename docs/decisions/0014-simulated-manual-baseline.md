# ADR 0014: Simulated manual baseline as an expected-value model

- Status: accepted
- Date: 2026-12-05
- Task: 5.2 (run ahead of its phase)

## Context

Plan section 8.5 and spec section 12 ask for the automated intake workflow to be compared with a **simulated** manual baseline: a model of manual checking built from stated assumptions, labelled as simulated wherever it appears, with results shown for a low and a high value of every assumption and no saving presented as observed. Spec section 12 gives five placeholder values with no ranges and no sources. ADR 0013 left the baseline to this task. Batch `v1` has 200 submissions, 7,464 data rows, 294 rule labels and 30 labels for mistakes rule set v1 cannot catch.

## Decisions

**Expected values, not Monte Carlo.** Each submission's minutes and probability of rejection are computed in closed form from the assumptions (formula in [baseline.md](../evaluation/baseline.md)). The result is exact and identical on every run, needs no seed, and its sensitivity is read straight from the scenarios. A random simulation would add sampling noise to numbers whose real uncertainty lies in the assumptions, not in chance.

**Every value carries its own basis.** Each assumption has a low, central and high value, and each value names a source that was opened and read, or none, meaning "assumed". A source is attached only to the value it supports. The assumptions live in code (`analytics/baseline/assumptions.py`); the markdown tables in `baseline.md` are generated from that code and a test checks the page holds them verbatim, so page and model cannot drift.

**One-at-a-time scenarios plus two bounds.** `central`, `all_low` (most favourable to manual checking), `all_high` (least), then each assumption alone at low and high. That answers "show results for a low and a high value of each assumption" literally and shows which assumption matters most.

**Rows in faulty files depend on whether the fault shows on opening.** The checker is modelled as applying the rule set v1 checklist by eye, file-level faults first. An empty file, a header with no rows, or a row or column count over the limit is visible at once; once noticed, the share of rows read is an assumption (0 at low and central, all at high), and a missed fault means every row is read. A `MALFORMED_CSV` fault shows only when the checker reaches it, so those files are read in full. Without this, the two `TOO_MANY_ROWS` files (2,201 of 7,464 rows) would dominate reading time.

**Three miss-rate classes.** File and header level, cell and row level, and mistakes rule set v1 cannot catch. They differ in visibility, and the third must be in the baseline because automated recall on it is zero by construction: without it the comparison would favour automation by design. A mistake a person notices causes a rejection whether or not a rule exists for it; warnings never do.

**Committed output, checked by regeneration.** `evaluation/baseline/v1/simulated_baseline.csv` is committed (the file name carries the label too) and a test reruns the command and compares bytes, as for the batch (ADR 0013).

## Trade-offs and known limitations

- Three miss rates and a rows-read share are more parameters than the spec's one, none backed by data on manifest checking. Wide low-to-high ranges are the price of saying so.
- Independence of misses, a single kind of checker and no fatigue or learning are simplifications the closed form needs.
- The baseline covers intake only (spec section 2, steps 2 to 4). Report and reviewer time, rework and manual false positives are not modelled, so 5.3 reports those KPIs without a baseline comparison.
- The only cited figure (See 2015) comes from visual inspection of manufactured parts and is transferred to data checking by assumption. A second paper considered (Barchard & Pace 2011, data entry checking) was left out: its abstract could not be read to confirm the figure that was to be quoted.

## Dependencies added

None.

## Not decided here

How task 5.3 measures the automated KPIs and matches labels, and which human minutes remain in the automated flow. Those minutes need their own stated assumptions in 5.3.
