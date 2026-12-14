"""KPIs on the synthetic batch (task 5.3): matching, counting and the committed results.

The tests on hand-made inputs state the rules of ADR 0021. The tests on the committed files
check only that they are current and consistent: none of them asserts a score, so a changed
validator shows up as stale results to regenerate and review, not as a number to force.
"""

import csv
import io
import shutil
from datetime import date
from pathlib import Path

import pytest

from lifesciences_platform.analytics.baseline.assumptions import BY_KEY, Level, Unit, Value
from lifesciences_platform.analytics.baseline.model import Label as BaselineLabel
from lifesciences_platform.analytics.baseline.model import LabelClass
from lifesciences_platform.analytics.baseline.model import Submission as BaselineSubmission
from lifesciences_platform.analytics.kpis.__main__ import main
from lifesciences_platform.analytics.kpis.baseline_link import (
    BASELINE_SCENARIOS,
    BaselineModel,
    baseline_model,
    simulated_baseline,
)
from lifesciences_platform.analytics.kpis.batch import (
    BatchInfo,
    EvaluationBatch,
    KpiInputError,
    load_evaluation_batch,
)
from lifesciences_platform.analytics.kpis.human_time import (
    HUMAN_ASSUMPTIONS,
    HumanAssumption,
    HumanInputs,
    human_minutes,
)
from lifesciences_platform.analytics.kpis.matching import FalsePositiveKind, Match, match_file
from lifesciences_platform.analytics.kpis.measure import FileResult, match_batch, validate_batch
from lifesciences_platform.analytics.kpis.output import (
    COMPARISON_FILE,
    MISMATCHES_FILE,
    RESULTS_FILE,
    markdown_tables,
    mismatches_csv,
    results_csv,
)
from lifesciences_platform.analytics.kpis.report import (
    ComparisonRow,
    Measure,
    comparison_rows,
    find,
    kpi_rows,
)
from lifesciences_platform.analytics.kpis.timing_record import (
    TIMING_FILE,
    load_record,
    record_bytes,
)
from lifesciences_platform.analytics.synthetic_batch.models import (
    Category,
    ExpectedCode,
    ExpectedSeverity,
    ExpectedStatus,
    HiddenKind,
    Label,
    SubmissionRecord,
    UncatchableLabel,
)
from lifesciences_platform.common.schemas import SubmissionStatus
from lifesciences_platform.common.validation import IssueCode, Severity, ValidationIssue

ROOT = Path(__file__).resolve().parents[2]
BATCH = ROOT / "evaluation" / "batches" / "v1"
COMMITTED = ROOT / "evaluation" / "kpis" / "v1"
DOC = ROOT / "docs" / "evaluation" / "kpis.md"
FILE = "sub-001.csv"


def issue(
    code: IssueCode, row: int | None = None, column: str | None = None, *, warning: bool = False
) -> ValidationIssue:
    severity = Severity.WARNING if warning else Severity.ERROR
    return ValidationIssue(severity=severity, code=code, message="x", row=row, column=column)


def label(
    code: ExpectedCode,
    row: int | None = None,
    column: str | None = None,
    *,
    file: str = FILE,
    warning: bool = False,
) -> Label:
    severity = ExpectedSeverity.WARNING if warning else ExpectedSeverity.ERROR
    return Label(
        file=file, row=row, column=column, expected_code=code, severity=severity, mutation="m"
    )


def hidden(row: int, column: str, *, file: str = FILE) -> UncatchableLabel:
    return UncatchableLabel(
        file=file,
        row=row,
        column=column,
        mutation=HiddenKind.DUPLICATE_VARIANT_FILE,
        related_row=2,
    )


def kinds(match: Match) -> list[FalsePositiveKind]:
    return [item.kind for item in match.false_positives]


# ------------------------------------------------------------------------------ matching


def test_exact_match_on_row_column_and_code() -> None:
    match = match_file(
        FILE,
        [issue(IssueCode.MISSING_VALUE, 3, "assay"), issue(IssueCode.EMPTY_FILE)],
        [label(ExpectedCode.MISSING_VALUE, 3, "assay"), label(ExpectedCode.EMPTY_FILE)],
        [],
    )
    assert len(match.matched) == 2
    assert not match.missed
    assert not match.false_positives


def test_wrong_row_is_a_miss_and_an_unlabelled_false_positive() -> None:
    match = match_file(
        FILE,
        [issue(IssueCode.MISSING_VALUE, 4, "assay")],
        [label(ExpectedCode.MISSING_VALUE, 3, "assay")],
        [],
    )
    assert len(match.missed) == 1
    assert kinds(match) == [FalsePositiveKind.UNLABELLED_LOCATION]


def test_second_issue_on_a_matched_cell_is_a_false_positive() -> None:
    match = match_file(
        FILE,
        [
            issue(IssueCode.MISSING_VALUE, 3, "assay"),
            issue(IssueCode.MISSING_VALUE, 3, "assay"),
            issue(IssueCode.INVALID_VALUE, 3, "assay"),
        ],
        [label(ExpectedCode.MISSING_VALUE, 3, "assay")],
        [],
    )
    assert len(match.matched) == 1
    assert kinds(match) == [FalsePositiveKind.EXTRA_ON_LABELLED] * 2


def test_wrong_code_counts_as_a_miss_and_a_false_positive() -> None:
    match = match_file(
        FILE,
        [issue(IssueCode.INVALID_VALUE, 3, "assay")],
        [label(ExpectedCode.MISSING_VALUE, 3, "assay")],
        [],
    )
    assert not match.matched
    assert len(match.missed) == 1
    assert kinds(match) == [FalsePositiveKind.WRONG_CODE]


def test_exact_match_wins_whatever_the_order_of_issues() -> None:
    right = issue(IssueCode.MISSING_VALUE, 3, "assay")
    wrong = issue(IssueCode.INVALID_VALUE, 3, "assay")
    labels = [label(ExpectedCode.MISSING_VALUE, 3, "assay")]
    for issues in ([right, wrong], [wrong, right]):
        match = match_file(FILE, issues, labels, [])
        assert len(match.matched) == 1
        assert kinds(match) == [FalsePositiveKind.EXTRA_ON_LABELLED]


def test_equal_labels_are_matched_one_to_one() -> None:
    unnamed = label(ExpectedCode.UNKNOWN_COLUMN, warning=True)
    found = issue(IssueCode.UNKNOWN_COLUMN, warning=True)
    match = match_file(FILE, [found], [unnamed, unnamed], [])
    assert (len(match.matched), len(match.missed)) == (1, 1)


def test_any_code_on_an_uncatchable_cell_catches_it_once() -> None:
    match = match_file(
        FILE,
        [
            issue(IssueCode.INVALID_VALUE, 5, "variant_file"),
            issue(IssueCode.OUT_OF_RANGE, 5, "variant_file"),
        ],
        [],
        [hidden(5, "variant_file")],
    )
    assert len(match.uncatchable_caught) == 1
    assert not match.uncatchable_missed
    assert kinds(match) == [FalsePositiveKind.EXTRA_ON_LABELLED]
    assert match.issues == 2


def test_issue_on_the_related_row_does_not_catch_an_uncatchable_mistake() -> None:
    match = match_file(
        FILE, [issue(IssueCode.INVALID_VALUE, 2, "variant_file")], [], [hidden(5, "variant_file")]
    )
    assert len(match.uncatchable_missed) == 1
    assert kinds(match) == [FalsePositiveKind.UNLABELLED_LOCATION]


def test_labels_of_another_file_are_refused() -> None:
    with pytest.raises(ValueError, match="another file"):
        match_file(FILE, [], [label(ExpectedCode.EMPTY_FILE, file="sub-002.csv")], [])


# ------------------------------------------------------------------------------ measuring


def record(file: str, rows: int, status: ExpectedStatus) -> SubmissionRecord:
    return SubmissionRecord(
        file=file,
        client_id="C-001",
        project_name="Synthetic project",
        requested_analysis="variant_annotation",
        contact_email="lab-contact@example.org",
        category=Category.CLEAN,
        features="",
        data_rows=rows,
        expected_status=status,
        size_bytes=1,
        sha256="0" * 64,
    )


def small_batch() -> EvaluationBatch:
    return EvaluationBatch(
        info=BatchInfo(
            generator_version="1",
            seed=1,
            reference_date=date(2026, 11, 30),
            max_data_rows=1000,
            max_header_columns=50,
        ),
        submissions=(
            record("a.csv", 10, ExpectedStatus.VALIDATED),
            record("b.csv", 20, ExpectedStatus.VALIDATION_FAILED),
            record("c.csv", 40, ExpectedStatus.VALIDATED),
        ),
        labels=(
            label(ExpectedCode.UNKNOWN_COLUMN, column="notes", file="a.csv", warning=True),
            label(ExpectedCode.MISSING_VALUE, 3, "assay", file="b.csv"),
        ),
        uncatchable=(hidden(5, "variant_file", file="a.csv"),),
        manifests={"a.csv": b"a", "b.csv": b"b", "c.csv": b"c"},
    )


def fake_validator(path: Path) -> list[ValidationIssue]:
    if path.name == "a.csv":
        return [issue(IssueCode.UNKNOWN_COLUMN, column="notes", warning=True)]
    if path.name == "b.csv":
        return [issue(IssueCode.MISSING_VALUE, 3, "assay")]
    raise RuntimeError("boom")


def small_baseline() -> BaselineModel:
    """The simulated baseline's view of the three hand-made files."""
    return baseline_model(
        [
            BaselineSubmission(
                file="a.csv",
                data_rows=10,
                fault_visible_on_opening=False,
                labels=(
                    BaselineLabel(label_class=LabelClass.FILE_HEADER, blocking=False),
                    BaselineLabel(label_class=LabelClass.UNCATCHABLE, blocking=True),
                ),
            ),
            BaselineSubmission(
                file="b.csv",
                data_rows=20,
                fault_visible_on_opening=False,
                labels=(BaselineLabel(label_class=LabelClass.CELL_ROW, blocking=True),),
            ),
            BaselineSubmission(
                file="c.csv",
                data_rows=40,
                fault_visible_on_opening=False,
                labels=(),
            ),
        ]
    )


def small_run() -> tuple[EvaluationBatch, list[FileResult], Match]:
    batch = small_batch()
    results = validate_batch(batch, fake_validator)
    return batch, results, match_batch(batch, results)


def test_warning_validates_error_fails_and_a_crash_stays_submitted() -> None:
    _, results, _ = small_run()
    assert [r.status for r in results] == [
        SubmissionStatus.VALIDATED,
        SubmissionStatus.VALIDATION_FAILED,
        SubmissionStatus.SUBMITTED,
    ]
    assert results[2].failure == "RuntimeError"


def test_kpi_rows_of_a_small_run() -> None:
    rows = kpi_rows(*small_run(), small_baseline())
    assert find(rows, "validation_pass_rate").value == pytest.approx(1 / 3)
    assert find(rows, "validation_pass_rate", "validated_holding_an_uncatchable_mistake").value == 1
    assert find(rows, "manual_intervention_rate").value == pytest.approx(1 / 3)
    assert find(rows, "rule_recall").value == 1
    assert find(rows, "rule_recall", "warnings").denominator == 1
    assert find(rows, "uncatchable_recall").value == 0
    assert find(rows, "false_positives").value == 0
    for kpi in ("report_time_per_submission", "rework_rate", "reviewer_time_per_report"):
        row = find(rows, kpi)
        assert row.measure is Measure.NOT_MEASURABLE
        assert row.value is None
        assert row.note


def test_share_without_a_base_has_no_value() -> None:
    batch = small_batch().model_copy(update={"uncatchable": ()})
    results = validate_batch(batch, fake_validator)
    rows = kpi_rows(batch, results, match_batch(batch, results), small_baseline())
    assert find(rows, "uncatchable_recall").value is None
    assert b"uncatchable_recall,all,measured,share,,0,0," in results_csv(rows)


def test_mismatches_list_crashes_and_status_differences() -> None:
    _, results, match = small_run()
    lines = list(csv.DictReader(io.StringIO(mismatches_csv(results, match).decode())))
    assert [(x["kind"], x["file"]) for x in lines] == [
        ("engine_failure", "c.csv"),
        ("status_differs_from_index", "c.csv"),
    ]


# ------------------------------------------------------------------------------ human time


def test_failed_submissions_and_rows_cost_what_the_compared_scenario_charges() -> None:
    """High level: email and copy minutes follow the simulated baseline scenario compared."""
    inputs = HumanInputs(
        final_state=10,
        failed=4,
        validated_rows=100,
        warning_only=3,
        no_final_state_files=("c.csv",),  # 40 rows, no labels: charged by the baseline model
    )
    baseline = small_baseline()
    # (email minutes, minutes per copied row, baseline cost of checking c.csv by hand)
    scenarios = {
        "central": (10, 0.3, 5 + 0.5 * 40 + 0.3 * 40),
        "all_low": (5, 0.1, 2 + 0.1 * 40 + 0.1 * 40),
        "all_high": (20, 0.6, 15 + 1.0 * 40 + 0.6 * 40),
    }
    for name, (email, per_row, by_hand) in scenarios.items():
        high = human_minutes(inputs, Level.HIGH, baseline, name)
        assert high.status_check == pytest.approx(2 * 10)
        assert high.exception == pytest.approx(email * 4)
        assert high.row_copy == pytest.approx(per_row * 100)
        assert high.warning_decision == pytest.approx(5 * 3)
        assert high.needs_staff == pytest.approx(by_hand)
        assert high.submissions == 11
        assert high.per_submission == pytest.approx(high.total / 11)
        # Low: the client reads the report and the stored file is the record. Only the file
        # that reached no final state costs anything, and it costs the same at both levels.
        low = human_minutes(inputs, Level.LOW, baseline, name)
        assert low.total == pytest.approx(by_hand)
        assert low.needs_staff == high.needs_staff


def test_a_file_the_baseline_does_not_know_is_refused_not_charged_nothing() -> None:
    inputs = HumanInputs(
        final_state=1, failed=0, validated_rows=1, warning_only=0, no_final_state_files=("x.csv",)
    )
    with pytest.raises(ValueError, match=r"x\.csv"):
        human_minutes(inputs, Level.HIGH, small_baseline(), "central")


def test_human_time_has_only_low_and_high() -> None:
    inputs = HumanInputs(final_state=1, failed=0, validated_rows=1, warning_only=0)
    with pytest.raises(ValueError, match="only a low and a high"):
        human_minutes(inputs, Level.CENTRAL, small_baseline(), "central")


def test_every_human_assumption_has_a_basis_and_a_valid_high() -> None:
    for assumption in HUMAN_ASSUMPTIONS:
        assert assumption.low.basis == "assumed"
        if assumption.high is not None:
            assert assumption.low.amount <= assumption.high.amount
            assert assumption.high.basis == "assumed"
        else:
            assert assumption.high_follows in BY_KEY
    follows = {a.key: a.high_follows for a in HUMAN_ASSUMPTIONS if a.high_follows}
    assert follows == {
        "exception_minutes": "rejection_email_minutes",
        "accepted_row_copy_minutes": "transcribe_per_row_minutes",
    }


def test_a_human_assumption_needs_exactly_one_high() -> None:
    low = Value(amount=0)
    with pytest.raises(ValueError, match="either a high value or a baseline key"):
        HumanAssumption(key="x", description="x", unit=Unit.MINUTES, low=low)
    with pytest.raises(ValueError, match="either a high value or a baseline key"):
        HumanAssumption(
            key="x",
            description="x",
            unit=Unit.MINUTES,
            low=low,
            high=Value(amount=1),
            high_follows="rejection_email_minutes",
        )
    with pytest.raises(ValueError, match="unknown baseline assumption"):
        HumanAssumption(
            key="x", description="x", unit=Unit.MINUTES, low=low, high_follows="nothing"
        )
    with pytest.raises(ValueError, match="unit differs"):
        HumanAssumption(
            key="x",
            description="x",
            unit=Unit.MINUTES,
            low=low,
            high_follows="transcribe_per_row_minutes",
        )
    with pytest.raises(ValueError, match="low <= high"):
        HumanAssumption(
            key="x", description="x", unit=Unit.MINUTES, low=Value(amount=2), high=Value(amount=1)
        )


# ------------------------------------------------------------------------------ loading


@pytest.fixture
def batch_copy(tmp_path: Path) -> Path:
    target = tmp_path / "batch"
    target.mkdir()
    for name in ("batch.json", "submissions.csv", "labels.csv", "uncatchable_labels.csv"):
        shutil.copyfile(BATCH / name, target / name)
    return target


def test_batch_v1_loads_with_all_manifests() -> None:
    batch = load_evaluation_batch(BATCH)
    assert len(batch.submissions) == 200
    assert set(batch.manifests) == {r.file for r in batch.submissions}


def replace_in(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_bytes(text.replace(old, new, 1).encode("utf-8"))


@pytest.mark.parametrize(
    ("file", "old", "new", "message"),
    [
        ("submissions.csv", ",7ba861", ",000000", "does not match the checksum"),
        ("labels.csv", "sub-003.csv", "sub-999.csv", "not in submissions.csv"),
        ("labels.csv", "NO_DATA_ROWS", "NOT_A_CODE", "labels.csv line 2"),
        ("labels.csv", "expected_code", "code", "has no column"),
        ("batch.json", '"generator_version": "1"', '"generator_version": "0"', "generator"),
        ("batch.json", '"seed"', '"sead"', "not a readable batch summary"),
    ],
)
def test_inconsistent_batch_is_refused(
    batch_copy: Path, file: str, old: str, new: str, message: str
) -> None:
    replace_in(batch_copy / file, old, new)
    with pytest.raises(KpiInputError, match=message):
        load_evaluation_batch(batch_copy)


def test_command_line_reports_a_missing_batch(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["measure", "--batch", str(tmp_path / "none"), "--out", str(tmp_path / "out")])
    assert code == 1
    assert "does not exist" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


# ------------------------------------------------------------------------------ committed


@pytest.fixture(scope="module")
def v1() -> tuple[EvaluationBatch, list[FileResult], Match]:
    batch = load_evaluation_batch(BATCH)
    results = validate_batch(batch)
    return batch, results, match_batch(batch, results)


def v1_comparison(results: list[FileResult], match: Match) -> list[ComparisonRow]:
    return comparison_rows(results, match, simulated_baseline(BATCH))


def test_committed_results_match_a_fresh_run(tmp_path: Path) -> None:
    assert main(["measure", "--batch", str(BATCH), "--out", str(tmp_path)]) == 0
    for name in (RESULTS_FILE, COMPARISON_FILE, MISMATCHES_FILE):
        assert (tmp_path / name).read_bytes() == (COMMITTED / name).read_bytes(), name


def test_every_label_and_issue_is_accounted_for(
    v1: tuple[EvaluationBatch, list[FileResult], Match],
) -> None:
    batch, results, match = v1
    assert len(match.matched) + len(match.missed) == len(batch.labels)
    assert len(match.uncatchable_caught) + len(match.uncatchable_missed) == len(batch.uncatchable)
    assert match.issues == sum(len(r.issues) for r in results)


def test_comparison_shows_every_scenario_of_the_simulated_baseline_and_both_levels(
    v1: tuple[EvaluationBatch, list[FileResult], Match],
) -> None:
    _, results, match = v1
    rows = v1_comparison(results, match)
    baseline = simulated_baseline(BATCH)
    recall = {r.simulated_baseline_scenario: r for r in rows if r.kpi == "rule_recall"}
    assert set(recall) == set(BASELINE_SCENARIOS)
    for name in BASELINE_SCENARIOS:
        assert recall[name].simulated_baseline == baseline.scenarios[name].rule_recall
        # A measured figure does not depend on the scenario it is shown against.
        assert recall[name].automated == recall["central"].automated
    hours = {
        (r.automated_basis, r.simulated_baseline_scenario): r
        for r in rows
        if r.kpi == "human_hours_total"
    }
    for level in ("low", "high"):
        for name in BASELINE_SCENARIOS:
            assert (f"modelled, {level} human-time assumptions", name) in hours
    # The high level follows the scenario's own email and copy rates, so it moves with it.
    high = "modelled, high human-time assumptions"
    assert (
        hours[high, "all_low"].automated
        < hours[high, "central"].automated
        < hours[high, "all_high"].automated
    )
    header = (COMMITTED / COMPARISON_FILE).read_text(encoding="utf-8").splitlines()[0]
    assert header.split(",") == [
        "kpi",
        "unit",
        "automated_basis",
        "simulated_baseline_scenario",
        "automated",
        "simulated_baseline",
        "note",
    ]


def test_results_hold_modelled_human_minutes_for_each_scenario_and_level() -> None:
    lines = (COMMITTED / RESULTS_FILE).read_text(encoding="utf-8").splitlines()
    subsets = {line.split(",")[1] for line in lines if line.startswith("human_minutes_")}
    for name in BASELINE_SCENARIOS:
        for level in ("low", "high"):
            assert f"{name}:{level}:total" in subsets
    assert all(",modelled," in line for line in lines if line.startswith("human_minutes_"))


def test_committed_timing_record_is_consistent(
    v1: tuple[EvaluationBatch, list[FileResult], Match],
) -> None:
    batch, results, _ = v1
    path = COMMITTED / TIMING_FILE
    timing = load_record(path)
    assert record_bytes(timing) == path.read_bytes()  # the stored summary is the computed one
    assert [u.file for u in timing.uploads] == [r.file for r in batch.submissions]
    assert (timing.batch_seed, timing.generator_version) == (
        batch.info.seed,
        batch.info.generator_version,
    )
    final = {r.record.file: str(r.status) for r in results}
    for upload in timing.uploads:
        if upload.http_status == 201 and not timing.disagreements:
            assert str(upload.outcome) == final[upload.file]


def test_doc_embeds_the_generated_tables(
    v1: tuple[EvaluationBatch, list[FileResult], Match],
) -> None:
    """kpis.md shows exactly what the code computes and what the timing record holds."""
    batch, results, match = v1
    baseline = simulated_baseline(BATCH)
    rows = kpi_rows(batch, results, match, baseline)
    timing = load_record(COMMITTED / TIMING_FILE)
    doc = DOC.read_text(encoding="utf-8")
    comparison = v1_comparison(results, match)
    for table in markdown_tables(rows, comparison, results, baseline, timing):
        assert table in doc
    assert results_csv(rows) == (COMMITTED / RESULTS_FILE).read_bytes()


@pytest.mark.parametrize("content", ["not json", "[]", '{"uploads": []}'])
def test_unreadable_timing_record_is_refused(tmp_path: Path, content: str) -> None:
    path = tmp_path / TIMING_FILE
    path.write_text(content, encoding="utf-8")
    with pytest.raises(KpiInputError, match="timing record"):
        load_record(path)
