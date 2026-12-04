"""Simulated manual baseline (task 5.2): assumptions, arithmetic, inputs and committed output."""

import csv
import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from lifesciences_platform.analytics.baseline.__main__ import RESULTS_FILE, main
from lifesciences_platform.analytics.baseline.assumptions import (
    ASSUMPTIONS,
    SOURCES,
    Assumption,
    Level,
    Parameters,
    Scenario,
    Unit,
    Value,
    parameters_at,
    scenarios,
)
from lifesciences_platform.analytics.baseline.model import (
    BaselineInputError,
    LabelClass,
    assumptions_table,
    inputs_table,
    load_batch,
    results_csv,
    results_table,
    simulate,
    submission_cost,
)

ROOT = Path(__file__).resolve().parents[2]
BATCH = ROOT / "evaluation" / "batches" / "v1"
COMMITTED_RESULTS = ROOT / "evaluation" / "baseline" / "v1" / RESULTS_FILE
DOC = ROOT / "docs" / "evaluation" / "baseline.md"

# Round numbers so the expected minutes below can be worked out by hand.
P = Parameters(
    fixed_check_minutes=5,
    per_row_minutes=0.5,
    faulty_file_rows_read=0,
    miss_file_header=0.1,
    miss_cell_row=0.2,
    miss_uncatchable=0.5,
    rejection_email_minutes=10,
    transcribe_per_row_minutes=0.25,
)

SUBMISSIONS_HEADER = "file,category,data_rows\n"
LABELS_HEADER = "file,row,column,expected_code,severity,mutation\n"
UNCATCHABLE_HEADER = "file,row,column,mutation,related_row\n"


def write_batch(
    folder: Path,
    submissions: str,
    labels: str = "",
    uncatchable: str = "",
) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "submissions.csv").write_text(SUBMISSIONS_HEADER + submissions, encoding="utf-8")
    (folder / "labels.csv").write_text(LABELS_HEADER + labels, encoding="utf-8")
    (folder / "uncatchable_labels.csv").write_text(
        UNCATCHABLE_HEADER + uncatchable, encoding="utf-8"
    )
    return folder


@pytest.fixture
def small_batch(tmp_path: Path) -> Path:
    return write_batch(
        tmp_path / "batch",
        submissions=(
            "a.csv,clean,10\n"
            "b.csv,cell_errors,10\n"
            "c.csv,cell_errors,10\n"
            "d.csv,warning_only,10\n"
            "e.csv,file_error,1200\n"
            "f.csv,clean,10\n"
            "g.csv,file_error,20\n"
        ),
        labels=(
            "b.csv,3,organism,INVALID_VALUE,error,x\n"
            "c.csv,3,organism,INVALID_VALUE,error,x\n"
            "c.csv,,assay,MISSING_COLUMN,error,x\n"
            "d.csv,,extra,UNKNOWN_COLUMN,warning,x\n"
            "e.csv,,,TOO_MANY_ROWS,error,x\n"
            "g.csv,,,MALFORMED_CSV,error,x\n"
        ),
        uncatchable="f.csv,5,variant_file,duplicate_variant_file,2\n",
    )


# ------------------------------------------------------------------------------ assumptions


def test_every_value_is_sourced_or_assumed() -> None:
    for a in ASSUMPTIONS:
        for value in (a.low, a.central, a.high):
            assert value.source is None or value.source in SOURCES
            assert value.basis == (value.source or "assumed")


def test_every_source_is_used_and_can_be_opened() -> None:
    used = {v.source for a in ASSUMPTIONS for v in (a.low, a.central, a.high)}
    assert set(SOURCES) <= used
    for source in SOURCES.values():
        assert source.url.startswith("https://")
        assert source.measured and source.transfer


def test_assumption_values_must_be_ordered() -> None:
    with pytest.raises(ValidationError, match="low <= central <= high"):
        Assumption(
            key="k",
            description="d",
            unit=Unit.MINUTES,
            low=Value(amount=3),
            central=Value(amount=2),
            high=Value(amount=4),
        )


def test_share_cannot_exceed_one() -> None:
    with pytest.raises(ValidationError, match="share"):
        Assumption(
            key="k",
            description="d",
            unit=Unit.SHARE,
            low=Value(amount=0),
            central=Value(amount=0.5),
            high=Value(amount=1.5),
        )


def test_unknown_source_is_refused() -> None:
    with pytest.raises(ValidationError, match="unknown source"):
        Assumption(
            key="k",
            description="d",
            unit=Unit.MINUTES,
            low=Value(amount=1, source="Nobody 2020"),
            central=Value(amount=2),
            high=Value(amount=3),
        )


def test_negative_value_is_refused() -> None:
    with pytest.raises(ValidationError):
        Value(amount=-1)


def test_parameters_at_refuses_unknown_assumption() -> None:
    with pytest.raises(KeyError, match="unknown"):
        parameters_at(Level.CENTRAL, {"not_an_assumption": Level.LOW})


def test_scenarios_move_one_assumption_at_a_time() -> None:
    all_scenarios = scenarios()
    names = [s.name for s in all_scenarios]
    assert names[:3] == ["central", "all_low", "all_high"]
    assert len(names) == 3 + 2 * len(ASSUMPTIONS) == len(set(names))
    central = parameters_at(Level.CENTRAL).model_dump()
    for scenario in all_scenarios[3:]:
        changed = {k for k, v in scenario.parameters.model_dump().items() if v != central[k]}
        key = scenario.name.split("=")[0]
        # Allowed to be empty where low equals central (faulty_file_rows_read).
        assert changed <= {key}


# ------------------------------------------------------------------------------ arithmetic


def test_costs_follow_the_formula(small_batch: Path) -> None:
    by_file = {s.file: s for s in load_batch(small_batch)}

    clean = submission_cost(by_file["a.csv"], P)
    assert clean.p_reject == 0
    assert clean.total_minutes == pytest.approx(5 + 0.5 * 10 + 0.25 * 10)

    one_error = submission_cost(by_file["b.csv"], P)
    assert one_error.p_reject == pytest.approx(0.8)
    assert one_error.total_minutes == pytest.approx(5 + 5 + 0.8 * 10 + 0.2 * 0.25 * 10)


def test_rejection_needs_every_mistake_missed(small_batch: Path) -> None:
    by_file = {s.file: s for s in load_batch(small_batch)}
    # One cell mistake (miss 0.2) and one missing column (miss 0.1).
    assert submission_cost(by_file["c.csv"], P).p_reject == pytest.approx(1 - 0.2 * 0.1)


def test_warning_never_rejects_but_counts_for_recall(small_batch: Path) -> None:
    submissions = load_batch(small_batch)
    warning_only = next(s for s in submissions if s.file == "d.csv")
    assert submission_cost(warning_only, P).p_reject == 0
    result = simulate([warning_only], Scenario(name="t", parameters=P))
    assert result.rule_labels == 1
    assert result.rule_recall == pytest.approx(0.9)


def test_visible_fault_rows_are_read_only_when_missed_or_assumed(small_batch: Path) -> None:
    faulty = next(s for s in load_batch(small_batch) if s.file == "e.csv")
    assert faulty.fault_visible_on_opening
    # Noticed (0.9): no rows read; missed (0.1): all 1,200 rows read.
    assert submission_cost(faulty, P).rows_read == pytest.approx(0.1 * 1200)
    never_missed = P.model_copy(update={"miss_file_header": 0.0})
    assert submission_cost(faulty, never_missed).rows_read == 0
    read_all = P.model_copy(update={"faulty_file_rows_read": 1.0})
    assert submission_cost(faulty, read_all).rows_read == pytest.approx(1200)
    assert submission_cost(faulty, read_all).check_minutes == pytest.approx(5 + 600)


def test_malformed_file_is_read_in_full(small_batch: Path) -> None:
    malformed = next(s for s in load_batch(small_batch) if s.file == "g.csv")
    assert not malformed.fault_visible_on_opening
    assert submission_cost(malformed, P).rows_read == 20


def test_uncatchable_mistakes_are_counted_apart(small_batch: Path) -> None:
    submissions = load_batch(small_batch)
    hidden = next(s for s in submissions if s.file == "f.csv")
    assert [lb.label_class for lb in hidden.labels] == [LabelClass.UNCATCHABLE]
    assert submission_cost(hidden, P).p_reject == pytest.approx(0.5)
    result = simulate(submissions, Scenario(name="t", parameters=P))
    assert (result.rule_labels, result.uncatchable_labels) == (6, 1)
    assert result.uncatchable_recall == pytest.approx(0.5)
    # Rule recall: 2 cell labels at 0.8, 4 file/header labels at 0.9.
    assert result.rule_recall == pytest.approx((2 * 0.8 + 4 * 0.9) / 6)


def test_totals_add_up(small_batch: Path) -> None:
    submissions = load_batch(small_batch)
    result = simulate(submissions, Scenario(name="t", parameters=P))
    parts = result.check_minutes + result.rejection_minutes + result.transcription_minutes
    assert result.total_minutes == pytest.approx(parts)
    expected = sum(submission_cost(s, P).total_minutes for s in submissions)
    assert result.total_minutes == pytest.approx(expected)
    assert result.minutes_per_submission == pytest.approx(expected / 7)


def test_recall_is_undefined_without_labels(tmp_path: Path) -> None:
    folder = write_batch(tmp_path / "b", "a.csv,clean,3\n")
    result = simulate(load_batch(folder), Scenario(name="t", parameters=P))
    assert math.isnan(result.rule_recall) and math.isnan(result.uncatchable_recall)


def test_simulate_refuses_an_empty_list() -> None:
    with pytest.raises(BaselineInputError):
        simulate([], Scenario(name="t", parameters=P))


# ------------------------------------------------------------------------------ bad input


@pytest.mark.parametrize(
    ("submissions", "labels", "uncatchable", "message"),
    [
        ("", "", "", "no submissions"),
        ("a.csv,clean,ten\n", "", "", "data_rows"),
        ("a.csv,clean,-1\n", "", "", "data_rows"),
        ("a.csv,clean,1\na.csv,clean,2\n", "", "", "repeated"),
        ("a.csv,clean,1\n", "z.csv,2,x,INVALID_VALUE,error,m\n", "", "not in submissions"),
        ("a.csv,clean,1\n", "a.csv,2,x,NOT_A_CODE,error,m\n", "", "unknown code"),
        ("a.csv,clean,1\n", "a.csv,2,x,INVALID_VALUE,fatal,m\n", "", "severity"),
        ("a.csv,clean,1\n", "", "z.csv,2,x,m,\n", "not in submissions"),
    ],
)
def test_bad_input_is_refused(
    tmp_path: Path, submissions: str, labels: str, uncatchable: str, message: str
) -> None:
    folder = write_batch(tmp_path / "b", submissions, labels, uncatchable)
    with pytest.raises(BaselineInputError, match=message):
        load_batch(folder)


def test_missing_file_is_refused(tmp_path: Path) -> None:
    folder = write_batch(tmp_path / "b", "a.csv,clean,1\n")
    (folder / "labels.csv").unlink()
    with pytest.raises(BaselineInputError, match="does not exist"):
        load_batch(folder)


def test_missing_column_is_refused(tmp_path: Path) -> None:
    folder = write_batch(tmp_path / "b", "a.csv,clean,1\n")
    (folder / "submissions.csv").write_text("file,rows\na.csv,1\n", encoding="utf-8")
    with pytest.raises(BaselineInputError, match="data_rows"):
        load_batch(folder)


def test_command_line_reports_bad_batch(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--batch", str(tmp_path / "nowhere"), "--out", str(tmp_path / "out")]) == 1
    assert "Could not read the batch" in capsys.readouterr().err


# ------------------------------------------------------------------------------ batch v1


def test_visible_faults_are_the_file_errors_other_than_malformed() -> None:
    with (BATCH / "submissions.csv").open(encoding="utf-8", newline="") as handle:
        file_errors = {r["file"] for r in csv.DictReader(handle) if r["category"] == "file_error"}
    with (BATCH / "labels.csv").open(encoding="utf-8", newline="") as handle:
        malformed = {
            r["file"] for r in csv.DictReader(handle) if r["expected_code"] == "MALFORMED_CSV"
        }
    assert malformed and malformed <= file_errors
    visible = {s.file for s in load_batch(BATCH) if s.fault_visible_on_opening}
    assert visible == file_errors - malformed


def test_scenario_orientation_on_v1() -> None:
    """All low is the cheapest and most accurate manual case, all high the opposite."""
    submissions = load_batch(BATCH)
    central, low, high = (simulate(submissions, s) for s in scenarios()[:3])
    assert (central.scenario, low.scenario, high.scenario) == ("central", "all_low", "all_high")
    assert low.total_minutes < central.total_minutes < high.total_minutes
    assert low.rule_recall > central.rule_recall > high.rule_recall
    assert low.uncatchable_recall > central.uncatchable_recall > high.uncatchable_recall


def test_committed_results_match_a_fresh_run(tmp_path: Path) -> None:
    assert main(["--batch", str(BATCH), "--out", str(tmp_path)]) == 0
    assert (tmp_path / RESULTS_FILE).read_bytes() == COMMITTED_RESULTS.read_bytes()


def test_doc_embeds_the_generated_tables() -> None:
    """baseline.md shows exactly what the code computes, so the two cannot drift."""
    submissions = load_batch(BATCH)
    results = [simulate(submissions, s) for s in scenarios()]
    doc = DOC.read_text(encoding="utf-8")
    for table in (assumptions_table(), inputs_table(submissions), results_table(results)):
        assert table in doc
    assert results_csv(results) == COMMITTED_RESULTS.read_bytes()
