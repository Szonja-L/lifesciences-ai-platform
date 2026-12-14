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

from lifesciences_platform.analytics.baseline.assumptions import Level
from lifesciences_platform.analytics.kpis.__main__ import main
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
    simulated_baseline,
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
    rows = kpi_rows(*small_run())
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
    rows = kpi_rows(batch, results, match_batch(batch, results))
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


def test_human_minutes_multiply_counts_by_assumptions() -> None:
    inputs = HumanInputs(final_state=10, failed=4, validated_rows=100, no_final_state=2)
    low = human_minutes(inputs, Level.LOW)
    high = human_minutes(inputs, Level.HIGH)
    assert low.total == pytest.approx(2 * 5)
    assert high.status_check == pytest.approx(10)
    assert high.exception == pytest.approx(40)
    assert high.row_copy == pytest.approx(30)
    assert high.needs_staff == pytest.approx(30)
    assert high.per_submission == pytest.approx(110 / 12)


def test_human_time_has_only_low_and_high() -> None:
    inputs = HumanInputs(final_state=1, failed=0, validated_rows=1, no_final_state=0)
    with pytest.raises(ValueError, match="only a low and a high"):
        human_minutes(inputs, Level.CENTRAL)


def test_every_human_assumption_is_ordered_and_has_a_basis() -> None:
    for assumption in HUMAN_ASSUMPTIONS:
        assert assumption.low.amount <= assumption.high.amount
        assert assumption.low.basis == assumption.high.basis == "assumed"
    first = HUMAN_ASSUMPTIONS[0]
    with pytest.raises(ValueError, match="low <= high"):
        HumanAssumption(key="x", description="x", unit=first.unit, low=first.high, high=first.low)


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


def test_comparison_shows_the_simulated_baseline_low_and_high(
    v1: tuple[EvaluationBatch, list[FileResult], Match],
) -> None:
    _, results, match = v1
    rows = v1_comparison(results, match)
    baseline = simulated_baseline(BATCH)
    by_kpi = {(r.kpi, r.automated_basis): r for r in rows}
    recall = by_kpi["rule_recall", "measured"]
    assert recall.simulated_baseline_all_low == baseline["all_low"].rule_recall
    assert recall.simulated_baseline_all_high == baseline["all_high"].rule_recall
    for level in ("low", "high"):
        assert ("human_hours_total", f"modelled, {level} human-time assumptions") in by_kpi
    header = (COMMITTED / COMPARISON_FILE).read_text(encoding="utf-8").splitlines()[0]
    for name in ("central", "all_low", "all_high"):
        assert f"simulated_baseline_{name}" in header.split(",")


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
    rows = kpi_rows(batch, results, match)
    timing = load_record(COMMITTED / TIMING_FILE)
    doc = DOC.read_text(encoding="utf-8")
    for table in markdown_tables(rows, v1_comparison(results, match), results, timing):
        assert table in doc
    assert results_csv(rows) == (COMMITTED / RESULTS_FILE).read_bytes()


@pytest.mark.parametrize("content", ["not json", "[]", '{"uploads": []}'])
def test_unreadable_timing_record_is_refused(tmp_path: Path, content: str) -> None:
    path = tmp_path / TIMING_FILE
    path.write_text(content, encoding="utf-8")
    with pytest.raises(KpiInputError, match="timing record"):
        load_record(path)
