"""The simulated manual baseline: expected minutes and expected misses per submission.

Deterministic expected values, no random sampling (ADR 0020). For one submission:

    rows_read = data_rows, except in a file whose file-level fault shows on opening:
                data_rows x [(1 - miss_file_header) x faulty_file_rows_read + miss_file_header]
                (noticed: read only as far as assumed; missed: read in full)
    P(reject) = 1 - product of the miss rates of its error labels (rule and uncatchable)
    minutes   = fixed_check + per_row x rows_read
              + P(reject) x rejection_email
              + (1 - P(reject)) x transcribe_per_row x data_rows

Misses are assumed independent of each other. Warnings (UNKNOWN_COLUMN) count towards recall
but never cause a rejection, as in rule set v1.

Inputs are the batch's `submissions.csv`, `labels.csv` and `uncatchable_labels.csv` only.
"""

import csv
import io
import math
from collections.abc import Iterable, Sequence
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from lifesciences_platform.analytics.baseline.assumptions import (
    ASSUMPTIONS,
    SOURCES,
    Parameters,
    Scenario,
    Unit,
    Value,
)
from lifesciences_platform.analytics.synthetic_batch.models import ExpectedCode

# File-level faults a person sees on opening the file: no rows, or the row or column count.
# MALFORMED_CSV is left out on purpose: broken quoting, a NUL byte, a stray byte or a repeated
# column name shows only when the checker reaches it, so such a file is read like any other.
VISIBLE_ON_OPENING_CODES = frozenset(
    {
        ExpectedCode.EMPTY_FILE,
        ExpectedCode.NO_DATA_ROWS,
        ExpectedCode.TOO_MANY_ROWS,
        ExpectedCode.TOO_MANY_COLUMNS,
    }
)

SUBMISSIONS_FILE = "submissions.csv"
LABELS_FILE = "labels.csv"
UNCATCHABLE_FILE = "uncatchable_labels.csv"


class BaselineInputError(ValueError):
    """The batch folder is missing a file, a column or a readable value."""


class LabelClass(StrEnum):
    FILE_HEADER = "file_header"  # no row: a file- or header-level rule mistake
    CELL_ROW = "cell_row"  # a rule mistake on a data row
    UNCATCHABLE = "uncatchable"  # a mistake rule set v1 has no rule for


class Label(BaseModel):
    model_config = ConfigDict(frozen=True)

    label_class: LabelClass
    blocking: bool  # False for a warning: it never causes a rejection


class Submission(BaseModel):
    model_config = ConfigDict(frozen=True)

    file: str
    data_rows: int
    fault_visible_on_opening: bool
    labels: tuple[Label, ...]


# ------------------------------------------------------------------------------ loading


def _read_table(path: Path, required: Sequence[str]) -> list[dict[str, str]]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise BaselineInputError(f"{path} does not exist") from None
    except (OSError, UnicodeDecodeError) as error:
        raise BaselineInputError(f"could not read {path}: {error}") from None
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in required if c not in (reader.fieldnames or [])]
    if missing:
        raise BaselineInputError(f"{path.name} has no column(s) {missing}")
    return list(reader)


def load_batch(batch_dir: Path) -> list[Submission]:
    """Read one batch folder into per-submission inputs, refusing anything inconsistent."""
    rows = _read_table(batch_dir / SUBMISSIONS_FILE, ("file", "data_rows"))
    labels = _read_table(batch_dir / LABELS_FILE, ("file", "row", "expected_code", "severity"))
    hidden = _read_table(batch_dir / UNCATCHABLE_FILE, ("file",))
    if not rows:
        raise BaselineInputError(f"{SUBMISSIONS_FILE} lists no submissions")

    data_rows: dict[str, int] = {}
    for line, row in enumerate(rows, start=2):
        name = row["file"]
        if not name or name in data_rows:
            raise BaselineInputError(f"{SUBMISSIONS_FILE} line {line}: empty or repeated file")
        try:
            count = int(row["data_rows"])
        except ValueError:
            count = -1
        if count < 0:
            raise BaselineInputError(
                f"{SUBMISSIONS_FILE} line {line}: data_rows {row['data_rows']!r} "
                "is not a whole number of 0 or more"
            )
        data_rows[name] = count

    by_file: dict[str, list[Label]] = {name: [] for name in data_rows}
    faulty: set[str] = set()
    for line, row in enumerate(labels, start=2):
        name = _known_file(row["file"], by_file, LABELS_FILE, line)
        try:
            code = ExpectedCode(row["expected_code"])
        except ValueError:
            raise BaselineInputError(
                f"{LABELS_FILE} line {line}: unknown code {row['expected_code']!r}"
            ) from None
        if row["severity"] not in ("error", "warning"):
            raise BaselineInputError(
                f"{LABELS_FILE} line {line}: severity {row['severity']!r} "
                "is not 'error' or 'warning'"
            )
        if code in VISIBLE_ON_OPENING_CODES:
            faulty.add(name)
        label_class = LabelClass.FILE_HEADER if row["row"] == "" else LabelClass.CELL_ROW
        by_file[name].append(Label(label_class=label_class, blocking=row["severity"] == "error"))
    for line, row in enumerate(hidden, start=2):
        name = _known_file(row["file"], by_file, UNCATCHABLE_FILE, line)
        by_file[name].append(Label(label_class=LabelClass.UNCATCHABLE, blocking=True))

    return [
        Submission(
            file=name,
            data_rows=data_rows[name],
            fault_visible_on_opening=name in faulty,
            labels=tuple(by_file[name]),
        )
        for name in data_rows
    ]


def _known_file(name: str, known: dict[str, list[Label]], table: str, line: int) -> str:
    if name not in known:
        raise BaselineInputError(f"{table} line {line}: {name!r} is not in {SUBMISSIONS_FILE}")
    return name


# ------------------------------------------------------------------------------ the model


class SubmissionCost(BaseModel):
    model_config = ConfigDict(frozen=True)

    rows_read: float
    p_reject: float
    check_minutes: float
    rejection_minutes: float
    transcription_minutes: float

    @property
    def total_minutes(self) -> float:
        return self.check_minutes + self.rejection_minutes + self.transcription_minutes


def miss_rate(label_class: LabelClass, p: Parameters) -> float:
    return {
        LabelClass.FILE_HEADER: p.miss_file_header,
        LabelClass.CELL_ROW: p.miss_cell_row,
        LabelClass.UNCATCHABLE: p.miss_uncatchable,
    }[label_class]


def _share_of_rows_read(submission: Submission, p: Parameters) -> float:
    """All rows, unless a fault visible on opening is noticed: then only the assumed share."""
    if not submission.fault_visible_on_opening:
        return 1.0
    noticed = 1 - p.miss_file_header
    return noticed * p.faulty_file_rows_read + (1 - noticed)


def submission_cost(submission: Submission, p: Parameters) -> SubmissionCost:
    rows_read = submission.data_rows * _share_of_rows_read(submission, p)
    p_all_missed = math.prod(
        miss_rate(lb.label_class, p) for lb in submission.labels if lb.blocking
    )
    has_blocking = any(lb.blocking for lb in submission.labels)
    p_reject = 1 - p_all_missed if has_blocking else 0.0
    return SubmissionCost(
        rows_read=rows_read,
        p_reject=p_reject,
        check_minutes=p.fixed_check_minutes + p.per_row_minutes * rows_read,
        rejection_minutes=p_reject * p.rejection_email_minutes,
        transcription_minutes=(1 - p_reject) * p.transcribe_per_row_minutes * submission.data_rows,
    )


class ScenarioResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    scenario: str
    parameters: Parameters
    submissions: int
    data_rows: int
    rows_read: float
    check_minutes: float
    rejection_minutes: float
    transcription_minutes: float
    total_minutes: float
    expected_rejections: float
    rule_labels: int
    expected_rule_caught: float
    uncatchable_labels: int
    expected_uncatchable_caught: float

    @property
    def minutes_per_submission(self) -> float:
        return self.total_minutes / self.submissions

    @property
    def rule_recall(self) -> float:
        return self.expected_rule_caught / self.rule_labels if self.rule_labels else math.nan

    @property
    def uncatchable_recall(self) -> float:
        if not self.uncatchable_labels:
            return math.nan
        return self.expected_uncatchable_caught / self.uncatchable_labels


def simulate(submissions: Sequence[Submission], scenario: Scenario) -> ScenarioResult:
    if not submissions:
        raise BaselineInputError("no submissions to simulate")
    p = scenario.parameters
    costs = [submission_cost(s, p) for s in submissions]
    labels = [lb for s in submissions for lb in s.labels]
    rule = [lb for lb in labels if lb.label_class is not LabelClass.UNCATCHABLE]
    hidden = [lb for lb in labels if lb.label_class is LabelClass.UNCATCHABLE]
    return ScenarioResult(
        scenario=scenario.name,
        parameters=p,
        submissions=len(submissions),
        data_rows=sum(s.data_rows for s in submissions),
        rows_read=sum(c.rows_read for c in costs),
        check_minutes=sum(c.check_minutes for c in costs),
        rejection_minutes=sum(c.rejection_minutes for c in costs),
        transcription_minutes=sum(c.transcription_minutes for c in costs),
        total_minutes=sum(c.total_minutes for c in costs),
        expected_rejections=sum(c.p_reject for c in costs),
        rule_labels=len(rule),
        expected_rule_caught=sum(1 - miss_rate(lb.label_class, p) for lb in rule),
        uncatchable_labels=len(hidden),
        expected_uncatchable_caught=sum(1 - miss_rate(lb.label_class, p) for lb in hidden),
    )


# ------------------------------------------------------------------------------ output

RESULT_COLUMNS = (
    "scenario",
    *(a.key for a in ASSUMPTIONS),
    "submissions",
    "data_rows",
    "rows_read",
    "check_minutes",
    "rejection_minutes",
    "transcription_minutes",
    "total_minutes",
    "minutes_per_submission",
    "expected_rejections",
    "rule_labels",
    "expected_rule_caught",
    "rule_recall",
    "uncatchable_labels",
    "expected_uncatchable_caught",
    "uncatchable_recall",
)


def _fixed(value: float, places: int) -> str:
    text = f"{value:.{places}f}"
    return "0." + "0" * places if text == "-0." + "0" * places else text


def results_csv(results: Iterable[ScenarioResult]) -> bytes:
    """One row per scenario, numbers rounded to fixed places so the bytes are stable."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(RESULT_COLUMNS)
    for r in results:
        p = r.parameters
        writer.writerow(
            [
                r.scenario,
                *(_fixed(getattr(p, a.key), 3) for a in ASSUMPTIONS),
                r.submissions,
                r.data_rows,
                _fixed(r.rows_read, 1),
                _fixed(r.check_minutes, 1),
                _fixed(r.rejection_minutes, 1),
                _fixed(r.transcription_minutes, 1),
                _fixed(r.total_minutes, 1),
                _fixed(r.minutes_per_submission, 2),
                _fixed(r.expected_rejections, 2),
                r.rule_labels,
                _fixed(r.expected_rule_caught, 2),
                _fixed(r.rule_recall, 4),
                r.uncatchable_labels,
                _fixed(r.expected_uncatchable_caught, 2),
                _fixed(r.uncatchable_recall, 4),
            ]
        )
    return buffer.getvalue().encode("utf-8")


def _show(value: Value, unit: Unit) -> str:
    amount = f"{value.amount:.0%}" if unit is Unit.SHARE else f"{value.amount:g}"
    note = f"; {value.note}" if value.note else ""
    return f"{amount} ({value.basis}{note})"


def assumptions_table() -> str:
    """The assumptions as a markdown table: `docs/evaluation/baseline.md` embeds it verbatim."""
    lines = [
        "| Key | Assumption | Unit | Low | Central | High |",
        "|---|---|---|---|---|---|",
    ]
    for a in ASSUMPTIONS:
        lines.append(
            f"| `{a.key}` | {a.description} | {a.unit} | {_show(a.low, a.unit)} | "
            f"{_show(a.central, a.unit)} | {_show(a.high, a.unit)} |"
        )
    lines.append("")
    for source in SOURCES.values():
        lines.append(
            f"- **{source.key}**: {source.citation}. Read at <{source.url}>. "
            f"Measured: {source.measured} Why only related: {source.transfer}"
        )
    return "\n".join(lines) + "\n"


def inputs_table(submissions: Sequence[Submission]) -> str:
    """What the model takes from the batch, as a markdown table."""
    faulty = [s for s in submissions if s.fault_visible_on_opening]
    labels = [lb for s in submissions for lb in s.labels]

    def count(cls: LabelClass) -> int:
        return sum(1 for lb in labels if lb.label_class is cls)

    rows = [
        ("Submissions", len(submissions)),
        ("Data rows", sum(s.data_rows for s in submissions)),
        ("Submissions with a file-level fault visible on opening", len(faulty)),
        ("Data rows in those submissions", sum(s.data_rows for s in faulty)),
        ("Rule labels, file and header level", count(LabelClass.FILE_HEADER)),
        ("of which warnings (never cause a rejection)", sum(1 for lb in labels if not lb.blocking)),
        ("Rule labels, cell and row level", count(LabelClass.CELL_ROW)),
        ("Uncatchable labels", count(LabelClass.UNCATCHABLE)),
        ("Submissions with no label at all", sum(1 for s in submissions if not s.labels)),
    ]
    lines = ["| From the batch | Count |", "|---|---|"]
    lines += [f"| {name} | {value:,} |" for name, value in rows]
    return "\n".join(lines) + "\n"


def results_table(results: Iterable[ScenarioResult]) -> str:
    """The scenario results as a markdown table: `docs/evaluation/baseline.md` embeds it."""
    lines = [
        "| Scenario | Total hours | Minutes per submission | Expected rejections "
        "| Expected rule recall | Expected uncatchable recall |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| `{r.scenario}` | {r.total_minutes / 60:.1f} | {r.minutes_per_submission:.1f} | "
            f"{r.expected_rejections:.1f} | {r.rule_recall:.1%} | {r.uncatchable_recall:.1%} |"
        )
    return "\n".join(lines) + "\n"
