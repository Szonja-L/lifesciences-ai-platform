"""Turn a measured run into KPI rows and into the comparison with the simulated baseline.

Every row says how its number was obtained: measured on the batch, modelled from
assumptions, recorded separately (processing time) or not measurable, with the reason.
"""

from collections import Counter
from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from lifesciences_platform.analytics.baseline.assumptions import Level, scenarios
from lifesciences_platform.analytics.baseline.model import (
    BaselineInputError,
    ScenarioResult,
    load_batch,
    simulate,
)
from lifesciences_platform.analytics.kpis.batch import EvaluationBatch, KpiInputError
from lifesciences_platform.analytics.kpis.human_time import LEVELS, HumanInputs, human_minutes
from lifesciences_platform.analytics.kpis.matching import FalsePositiveKind, Match
from lifesciences_platform.analytics.kpis.measure import FINAL_STATES, FileResult
from lifesciences_platform.analytics.synthetic_batch.models import (
    ExpectedCode,
    ExpectedSeverity,
    HiddenKind,
    Label,
)
from lifesciences_platform.common.schemas import SubmissionStatus

BASELINE_SCENARIOS = ("central", "all_low", "all_high")
ALL = "all"

REPORT_TIME_REASON = (
    "The batch holds intake submissions only: no analysis result and no draft report exists "
    "(later phases). The validation report is a different thing and its time is not "
    "substituted."
)
REWORK_REASON = (
    "The batch holds no corrected resubmissions, and the system does not link a new "
    "submission to the one it corrects."
)
REVIEWER_REASON = "No report, review step or approval exists yet, and nobody was timed."
TIMING_NOTE = "Measured through the API and database: processing_time.json."


class Measure(StrEnum):
    MEASURED = "measured"
    MODELLED = "modelled"
    RECORDED_SEPARATELY = "recorded separately"
    NOT_MEASURABLE = "not measurable"


class KpiUnit(StrEnum):
    SHARE = "share"
    SUBMISSIONS = "submissions"
    ISSUES = "issues"
    LABELS = "labels"
    MINUTES = "minutes"
    MINUTES_PER_SUBMISSION = "minutes per submission"
    HOURS = "hours"
    SECONDS = "seconds"


class KpiRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    kpi: str
    subset: str = ALL
    measure: Measure
    unit: KpiUnit
    value: float | None = None  # None when not measurable here, or the share has no base
    numerator: int | None = None
    denominator: int | None = None
    note: str = ""


class ComparisonRow(BaseModel):
    """One KPI next to the simulated baseline. Field names become the CSV header."""

    model_config = ConfigDict(frozen=True)

    kpi: str
    unit: KpiUnit
    automated_basis: str
    automated: float
    simulated_baseline_central: float
    simulated_baseline_all_low: float
    simulated_baseline_all_high: float
    note: str = ""


def _share(kpi: str, subset: str, part: int, whole: int, note: str = "") -> KpiRow:
    return KpiRow(
        kpi=kpi,
        subset=subset,
        measure=Measure.MEASURED,
        unit=KpiUnit.SHARE,
        value=part / whole if whole else None,
        numerator=part,
        denominator=whole,
        note=note,
    )


def _count(
    kpi: str, subset: str, number: int, unit: KpiUnit, whole: int | None = None, note: str = ""
) -> KpiRow:
    return KpiRow(
        kpi=kpi,
        subset=subset,
        measure=Measure.MEASURED,
        unit=unit,
        value=number,
        numerator=number,
        denominator=whole,
        note=note,
    )


def level_of(label: Label) -> str:
    """The two classes the simulated baseline gives separate miss rates (ADR 0020)."""
    return "file_header" if label.row is None else "cell_row"


def human_inputs(results: Sequence[FileResult]) -> HumanInputs:
    final = [r for r in results if r.status in FINAL_STATES]
    return HumanInputs(
        final_state=len(final),
        failed=sum(r.status is SubmissionStatus.VALIDATION_FAILED for r in final),
        validated_rows=sum(
            r.record.data_rows for r in final if r.status is SubmissionStatus.VALIDATED
        ),
        no_final_state=len(results) - len(final),
    )


# ------------------------------------------------------------------------------ KPI rows


def _pass_rate_rows(batch: EvaluationBatch, results: Sequence[FileResult]) -> list[KpiRow]:
    total = len(results)
    validated = {r.record.file for r in results if r.status is SubmissionStatus.VALIDATED}
    with_uncatchable = validated & {label.file for label in batch.uncatchable}
    with_error_label = validated & {
        label.file for label in batch.labels if label.severity is ExpectedSeverity.ERROR
    }
    agreeing = sum(str(r.status) == str(r.record.expected_status) for r in results)
    return [
        _share("validation_pass_rate", ALL, len(validated), total),
        _share(
            "validation_pass_rate",
            "validated_holding_an_uncatchable_mistake",
            len(with_uncatchable),
            len(validated),
            "share of VALIDATED submissions",
        ),
        _share(
            "validation_pass_rate",
            "validated_holding_a_planted_rule_error",
            len(with_error_label),
            len(validated),
            "share of VALIDATED submissions",
        ),
        _share(
            "status_agreement",
            ALL,
            agreeing,
            total,
            "final status equals expected_status in submissions.csv",
        ),
    ]


def _recall_rows(batch: EvaluationBatch, match: Match) -> list[KpiRow]:
    caught = Counter(item.label for item in match.matched)

    def recall(subset: str, labels: Sequence[Label]) -> KpiRow:
        # Counter, not a set: two equal labels (two unnamed columns) are two labels.
        found = sum((Counter(labels) & caught).values())
        return _share("rule_recall", subset, found, len(labels))

    labels = batch.labels
    rows = [
        recall(ALL, labels),
        recall("errors", [x for x in labels if x.severity is ExpectedSeverity.ERROR]),
        recall("warnings", [x for x in labels if x.severity is ExpectedSeverity.WARNING]),
    ]
    for level in ("file_header", "cell_row"):
        rows.append(recall(f"level={level}", [x for x in labels if level_of(x) == level]))
    for code in ExpectedCode:
        of_code = [x for x in labels if x.expected_code is code]
        if of_code:
            rows.append(recall(f"code={code}", of_code))

    hidden_caught = Counter(item.label for item in match.uncatchable_caught)

    def uncatchable(subset: str, kind: HiddenKind | None) -> KpiRow:
        chosen = [x for x in batch.uncatchable if kind is None or x.mutation is kind]
        found = sum((Counter(chosen) & hidden_caught).values())
        return _share("uncatchable_recall", subset, found, len(chosen))

    rows.append(uncatchable(ALL, None))
    rows += [uncatchable(f"mutation={kind}", kind) for kind in HiddenKind]
    return rows


def _issue_rows(match: Match) -> list[KpiRow]:
    false = match.false_positives
    rows = [
        _count("false_positives", ALL, len(false), KpiUnit.ISSUES, match.issues),
    ]
    rows += [
        _count(
            "false_positives",
            kind.value,
            sum(item.kind is kind for item in false),
            KpiUnit.ISSUES,
            match.issues,
        )
        for kind in FalsePositiveKind
    ]
    rows.append(
        _share(
            "precision",
            ALL,
            len(match.matched),
            len(match.matched) + len(false),
            "matched issues over matched plus false positives",
        )
    )
    rows.append(
        _count(
            "severity_mismatches",
            ALL,
            sum(str(m.issue.severity) != str(m.label.severity) for m in match.matched),
            KpiUnit.ISSUES,
            len(match.matched),
            "matched issues whose severity differs from the label",
        )
    )
    return rows


def _flow_rows(results: Sequence[FileResult]) -> list[KpiRow]:
    inputs = human_inputs(results)
    rows = [
        _count("exceptions", "validation_failed", inputs.failed, KpiUnit.SUBMISSIONS, len(results)),
        _share(
            "manual_intervention_rate",
            ALL,
            inputs.no_final_state,
            len(results),
            "no VALIDATED or VALIDATION_FAILED from the engine; see processing_time.json "
            "for the run through the API",
        ),
        KpiRow(
            kpi="processing_time_per_submission",
            measure=Measure.RECORDED_SEPARATELY,
            unit=KpiUnit.SECONDS,
            note=TIMING_NOTE,
        ),
    ]
    for kpi, unit, reason in (
        ("report_time_per_submission", KpiUnit.MINUTES, REPORT_TIME_REASON),
        ("rework_rate", KpiUnit.SHARE, REWORK_REASON),
        ("reviewer_time_per_report", KpiUnit.MINUTES, REVIEWER_REASON),
    ):
        rows.append(KpiRow(kpi=kpi, measure=Measure.NOT_MEASURABLE, unit=unit, note=reason))
    return rows


def _human_rows(results: Sequence[FileResult]) -> list[KpiRow]:
    rows: list[KpiRow] = []
    for level in LEVELS:
        minutes = human_minutes(human_inputs(results), level)
        parts = (
            ("total", minutes.total, KpiUnit.MINUTES),
            ("status_check", minutes.status_check, KpiUnit.MINUTES),
            ("exception", minutes.exception, KpiUnit.MINUTES),
            ("row_copy", minutes.row_copy, KpiUnit.MINUTES),
            ("needs_staff", minutes.needs_staff, KpiUnit.MINUTES),
            ("per_submission", minutes.per_submission, KpiUnit.MINUTES_PER_SUBMISSION),
        )
        rows += [
            KpiRow(
                kpi="human_minutes_automated_flow",
                subset=f"{level.value}:{part}",
                measure=Measure.MODELLED,
                unit=unit,
                value=value,
                note=f"{level.value} human-time assumptions (all assumed)",
            )
            for part, value, unit in parts
        ]
    return rows


def kpi_rows(batch: EvaluationBatch, results: Sequence[FileResult], match: Match) -> list[KpiRow]:
    return [
        *_pass_rate_rows(batch, results),
        *_recall_rows(batch, match),
        *_issue_rows(match),
        *_flow_rows(results),
        *_human_rows(results),
    ]


def find(rows: Sequence[KpiRow], kpi: str, subset: str = ALL) -> KpiRow:
    for row in rows:
        if row.kpi == kpi and row.subset == subset:
            return row
    raise KeyError(f"no KPI row {kpi!r} / {subset!r}")


# ------------------------------------------------------------------------------ comparison


def simulated_baseline(batch_dir: Path) -> dict[str, ScenarioResult]:
    """The task 5.2 model for the same batch, at the three scenarios every comparison shows."""
    try:
        submissions = load_batch(batch_dir)
    except BaselineInputError as error:
        raise KpiInputError(f"simulated baseline: {error}") from None
    return {s.name: simulate(submissions, s) for s in scenarios() if s.name in BASELINE_SCENARIOS}


def comparison_rows(
    results: Sequence[FileResult], match: Match, baseline: dict[str, ScenarioResult]
) -> list[ComparisonRow]:
    """Only the pairs listed in baseline.md, "How task 5.3 compares against it"."""
    labels = len(match.matched) + len(match.missed)
    hidden = len(match.uncatchable_caught) + len(match.uncatchable_missed)
    inputs = human_inputs(results)
    central, low, high = (baseline[name] for name in BASELINE_SCENARIOS)

    def row(
        kpi: str,
        unit: KpiUnit,
        basis: str,
        automated: float,
        values: tuple[float, float, float],
        note: str,
    ) -> ComparisonRow:
        return ComparisonRow(
            kpi=kpi,
            unit=unit,
            automated_basis=basis,
            automated=automated,
            simulated_baseline_central=values[0],
            simulated_baseline_all_low=values[1],
            simulated_baseline_all_high=values[2],
            note=note,
        )

    rows = [
        row(
            "rule_recall",
            KpiUnit.SHARE,
            "measured",
            len(match.matched) / labels,
            (central.rule_recall, low.rule_recall, high.rule_recall),
            "labels.csv, warnings included; not a blind first result (compared once in 5.1)",
        ),
        row(
            "uncatchable_recall",
            KpiUnit.SHARE,
            "measured",
            len(match.uncatchable_caught) / hidden,
            (central.uncatchable_recall, low.uncatchable_recall, high.uncatchable_recall),
            "uncatchable_labels.csv; rule set v1 has no rule for these",
        ),
        row(
            "exceptions",
            KpiUnit.SUBMISSIONS,
            "measured",
            inputs.failed,
            (central.expected_rejections, low.expected_rejections, high.expected_rejections),
            "VALIDATION_FAILED against expected rejections, which include uncatchable mistakes",
        ),
        row(
            "manual_intervention_rate",
            KpiUnit.SHARE,
            "measured",
            inputs.no_final_state / inputs.submissions,
            (1.0, 1.0, 1.0),
            "simulated baseline is 100% by definition, not a result",
        ),
    ]
    for level in (Level.LOW, Level.HIGH):
        minutes = human_minutes(inputs, level)
        basis = f"modelled, {level.value} human-time assumptions"
        rows.append(
            row(
                "human_hours_total",
                KpiUnit.HOURS,
                basis,
                minutes.total / 60,
                (central.total_minutes / 60, low.total_minutes / 60, high.total_minutes / 60),
                "both sides modelled; a modelled difference, not an observed saving",
            )
        )
        rows.append(
            row(
                "human_minutes_per_submission",
                KpiUnit.MINUTES_PER_SUBMISSION,
                basis,
                minutes.per_submission,
                (
                    central.minutes_per_submission,
                    low.minutes_per_submission,
                    high.minutes_per_submission,
                ),
                "both sides modelled; a modelled difference, not an observed saving",
            )
        )
    return rows
