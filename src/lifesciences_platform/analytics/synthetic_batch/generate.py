"""Decide what goes into the batch, build it and write it out.

Counts are exact, not drawn: the realised mix always equals the configured one, whatever
the seed. All of them are assumed for evaluation purposes and come from no source.

Reproducibility: one `random.Random(seed)`, no clock, no iteration over unordered sets and
all output built as bytes with explicit line endings.
"""

import csv
import hashlib
import io
import json
import random
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel

from lifesciences_platform.analytics.synthetic_batch.file_errors import FILE_FAULTS, FileFault
from lifesciences_platform.analytics.synthetic_batch.models import (
    Category,
    ExpectedCode,
    ExpectedSeverity,
    ExpectedStatus,
    HiddenKind,
    Label,
    SubmissionRecord,
    UncatchableLabel,
    severity_of,
)
from lifesciences_platform.analytics.synthetic_batch.planting import (
    Hidden,
    Planted,
    PlantingError,
    SheetPlanter,
)
from lifesciences_platform.analytics.synthetic_batch.sheet import (
    LABEL_COLUMN,
    MAX_DATA_ROWS,
    MAX_HEADER_COLUMNS,
    REFERENCE_DATE,
    Sheet,
    Style,
    clean_sheet,
    render,
)

GENERATOR_VERSION = "1"  # change it whenever the same seed would give different bytes
DEFAULT_SEED = 20261203
MANIFEST_DIR = "manifests"

CATEGORY_COUNTS = {
    Category.CLEAN: 90,
    Category.WARNING_ONLY: 12,
    Category.CELL_ERRORS: 70,
    Category.HEADER_ERRORS: 12,
    Category.FILE_ERROR: len(FILE_FAULTS),
}
CELL_ERROR_COUNTS = {
    ExpectedCode.INVALID_VALUE: 72,
    ExpectedCode.MISSING_VALUE: 60,
    ExpectedCode.INVALID_TYPE: 36,
    ExpectedCode.OUT_OF_RANGE: 36,
    ExpectedCode.DUPLICATE_SAMPLE_ID: 18,
    ExpectedCode.INCONSISTENT_REFERENCE: 18,
}
HIDDEN_COUNTS = {
    HiddenKind.DUPLICATE_VARIANT_FILE: 10,
    HiddenKind.DUPLICATE_CLIENT_SAMPLE_LABEL: 10,
    HiddenKind.IMPLAUSIBLE_COLLECTION_YEAR: 10,
}
# Valid but awkward files, so that false positives have something to come from.
FEATURE_COUNTS = {
    "bom": 20,
    "crlf": 40,
    "padded": 15,
    "blank_lines": 15,
    "reordered_columns": 40,
    "no_label_column": 20,
}
CELL_FILES_WITH_NOTES = 5  # an unknown column whose quoted values span lines
WARNING_FILES_WITH_UNNAMED_COLUMN = 3
MAX_PLANTED_PER_FILE = 8
MIN_ROWS_WITH_CELL_ERRORS = 8

UNKNOWN_NAMES = ("notes", "internal_ref", "volume_ul", "Comments", "priority", "storage_box")
NOTE_VALUES = ("", "ok", "stored at -80, box 3", "second aliquot")
MULTILINE_NOTE = "first line\nsecond line"


@dataclass(frozen=True)
class HeaderPlan:
    drop: tuple[str, ...] = ()
    rename: tuple[str, str] | None = None
    with_cell_errors: bool = False


HEADER_PLANS = (
    # With cell errors too: one column gone, and the others are still checked (spec 6).
    HeaderPlan(drop=("sample_type",), with_cell_errors=True),
    HeaderPlan(drop=("assay",), with_cell_errors=True),
    HeaderPlan(drop=("variant_file",), with_cell_errors=True),
    HeaderPlan(drop=("dna_conc_ng_per_ul",), with_cell_errors=True),
    HeaderPlan(drop=("collection_date",), with_cell_errors=True),
    HeaderPlan(drop=("assay",), with_cell_errors=True),
    # A renamed column is both a missing one and an unknown one.
    HeaderPlan(rename=("organism", "Organism")),
    HeaderPlan(rename=("dna_conc_ng_per_ul", "dna_concentration")),
    HeaderPlan(rename=("sample_id", "Sample ID")),
    HeaderPlan(drop=("sample_id",)),
    HeaderPlan(drop=("organism", "reference_genome")),
    HeaderPlan(drop=("assay", "dna_conc_ng_per_ul", "collection_date")),
)


@dataclass
class _Draft:
    """One submission while it is being put together."""

    name: str
    number: int
    category: Category
    features: list[str] = field(default_factory=list)
    sheet: Sheet | None = None  # None for a file-level fault
    fault: FileFault | None = None
    planter: SheetPlanter | None = None
    codes: list[ExpectedCode] = field(default_factory=list)  # cell errors still to plant
    header: list[Planted] = field(default_factory=list)
    cells: list[Planted] = field(default_factory=list)
    hidden: list[Hidden] = field(default_factory=list)


@dataclass(frozen=True)
class Batch:
    seed: int
    manifests: dict[str, bytes]  # file name -> content
    submissions: tuple[SubmissionRecord, ...]
    labels: tuple[Label, ...]
    uncatchable: tuple[UncatchableLabel, ...]


def build_batch(seed: int = DEFAULT_SEED) -> Batch:
    """Build the whole batch in memory. The same seed gives the same bytes."""
    rng = random.Random(seed)
    drafts = _drafts(rng)
    header_plans = _fill_sheets(drafts, rng)
    _add_header_mistakes(drafts, header_plans, rng)
    _add_cell_errors(drafts, header_plans, rng)
    _add_hidden_mistakes(drafts, rng)
    return _assemble(seed, drafts, rng)


# ------------------------------------------------------------------ building


def _drafts(rng: random.Random) -> list[_Draft]:
    categories = [c for c, count in CATEGORY_COUNTS.items() for _ in range(count)]
    rng.shuffle(categories)  # so that a file's number says nothing about it
    drafts = [
        _Draft(name=f"sub-{number:03d}.csv", number=number, category=category)
        for number, category in enumerate(categories, start=1)
    ]
    faults = list(FILE_FAULTS)
    rng.shuffle(faults)
    for draft, fault in zip(_of(drafts, Category.FILE_ERROR), faults, strict=True):
        draft.fault = fault
    return drafts


def _fill_sheets(drafts: list[_Draft], rng: random.Random) -> dict[int, HeaderPlan]:
    """Give every other draft a valid sheet and choose its awkward features."""
    plans = list(HEADER_PLANS)
    rng.shuffle(plans)
    header_drafts = _of(drafts, Category.HEADER_ERRORS)
    header_plans = {draft.number: plan for draft, plan in zip(header_drafts, plans, strict=True)}

    with_sheets = [draft for draft in drafts if draft.fault is None]
    for draft in with_sheets:
        row_count = _row_count(rng)
        plan = header_plans.get(draft.number)
        if draft.category is Category.CELL_ERRORS or (plan and plan.with_cell_errors):
            row_count = max(row_count, MIN_ROWS_WITH_CELL_ERRORS)
        draft.sheet = clean_sheet(rng, draft.number, row_count)

    for feature, count in FEATURE_COUNTS.items():
        for draft in rng.sample(with_sheets, count):
            draft.features.append(feature)
    for draft in with_sheets:
        if "no_label_column" in draft.features:
            _sheet_of(draft).drop_column(LABEL_COLUMN)
    return header_plans


def _row_count(rng: random.Random) -> int:
    """Assumed batch sizes: mostly small, some up to a 96-well plate."""
    share = rng.random()
    if share < 0.35:
        return rng.randint(4, 12)
    if share < 0.80:
        return rng.randint(13, 40)
    return rng.randint(41, 96)


def _add_header_mistakes(
    drafts: list[_Draft], header_plans: dict[int, HeaderPlan], rng: random.Random
) -> None:
    for draft in _of(drafts, Category.HEADER_ERRORS):
        plan, sheet = header_plans[draft.number], _sheet_of(draft)
        for column in plan.drop:
            sheet.drop_column(column)
            draft.header.append(_missing(column, "column_dropped"))
        if plan.rename:
            old, new = plan.rename
            sheet.rename_column(old, new)
            draft.header.append(_missing(old, "column_renamed"))
            draft.header.append(_unknown(new, "column_renamed"))

    warning_drafts = _of(drafts, Category.WARNING_ONLY)
    unnamed = rng.sample(warning_drafts, WARNING_FILES_WITH_UNNAMED_COLUMN)
    for draft in warning_drafts:
        _add_unknown_column(draft, rng.choice(UNKNOWN_NAMES), rng)
        if draft in unnamed:
            _add_unknown_column(draft, "", rng)

    for draft in rng.sample(_of(drafts, Category.CELL_ERRORS), CELL_FILES_WITH_NOTES):
        _add_unknown_column(draft, "notes", rng, multiline=True)


def _add_unknown_column(
    draft: _Draft, name: str, rng: random.Random, *, multiline: bool = False
) -> None:
    sheet = _sheet_of(draft)
    if not name:
        sheet.add_column(name, [""] * len(sheet.rows))
        draft.header.append(_unknown(None, "unnamed_column"))
        return
    values = [rng.choice(NOTE_VALUES) for _ in sheet.rows]
    if multiline:
        values[0] = MULTILINE_NOTE  # moves every later row down one line
        values[len(values) // 2] = MULTILINE_NOTE
        draft.features.append("multiline_value")
    sheet.add_column(name, values)
    draft.header.append(_unknown(name, "extra_column"))


def _missing(column: str, mutation: str) -> Planted:
    return Planted(None, column, ExpectedCode.MISSING_COLUMN, mutation)


def _unknown(column: str | None, mutation: str) -> Planted:
    return Planted(None, column, ExpectedCode.UNKNOWN_COLUMN, mutation)


def _add_cell_errors(
    drafts: list[_Draft], header_plans: dict[int, HeaderPlan], rng: random.Random
) -> None:
    targets = [
        draft
        for draft in drafts
        if draft.category is Category.CELL_ERRORS
        or (draft.number in header_plans and header_plans[draft.number].with_cell_errors)
    ]
    codes = [code for code, count in CELL_ERROR_COUNTS.items() for _ in range(count)]
    rng.shuffle(codes)
    for draft, code in zip(targets, codes, strict=False):  # at least one each
        draft.codes.append(code)
    for code in codes[len(targets) :]:
        open_drafts = [d for d in targets if len(d.codes) < MAX_PLANTED_PER_FILE]
        rng.choice(open_drafts).codes.append(code)

    usage: Counter[str] = Counter()
    for draft in drafts:
        if draft.sheet is None:
            continue
        draft.planter = SheetPlanter(draft.sheet, rng, usage)
        # The two that need a pair of cells go first, while the sheet is still empty.
        paired = (ExpectedCode.DUPLICATE_SAMPLE_ID, ExpectedCode.INCONSISTENT_REFERENCE)
        for code in sorted(draft.codes, key=lambda c: c not in paired):
            draft.cells.append(draft.planter.plant(code))


def _add_hidden_mistakes(drafts: list[_Draft], rng: random.Random) -> None:
    """At most one per file, only in files whose rows are checked and otherwise unbroken."""
    available = [d for d in drafts if d.category in (Category.CLEAN, Category.CELL_ERRORS)]
    rng.shuffle(available)
    for kind, count in HIDDEN_COUNTS.items():
        planted = 0
        for draft in list(available):
            if planted == count:
                break
            assert draft.planter is not None
            try:
                draft.hidden.append(draft.planter.plant_hidden(kind))
            except PlantingError:
                continue  # for example, a file without the label column
            available.remove(draft)
            planted += 1
        if planted != count:
            raise PlantingError(f"could only plant {planted} of {count} {kind}")


# ------------------------------------------------------------------ assembling


def _assemble(seed: int, drafts: list[_Draft], rng: random.Random) -> Batch:
    manifests: dict[str, bytes] = {}
    records: list[SubmissionRecord] = []
    labels: list[Label] = []
    uncatchable: list[UncatchableLabel] = []

    for draft in drafts:
        if draft.fault is not None:
            broken = draft.fault.build(rng, draft.number)
            content, data_rows = broken.content, broken.data_rows
            own = [_label(draft, None, None, draft.fault.code, draft.fault.name)]
        else:
            sheet = _sheet_of(draft)
            if "reordered_columns" in draft.features:
                _reorder(sheet, rng)
            rendered = render(sheet, _style(draft.features), rng)
            content, data_rows = rendered.content, len(sheet.rows)
            own = [_label(draft, None, p.column, p.code, p.mutation) for p in draft.header]
            for planted in draft.cells:
                assert planted.row_index is not None
                line = rendered.row_lines[planted.row_index]
                own.append(_label(draft, line, planted.column, planted.code, planted.mutation))
            for hidden in draft.hidden:
                related = hidden.related_row_index
                uncatchable.append(
                    UncatchableLabel(
                        file=draft.name,
                        row=rendered.row_lines[hidden.row_index],
                        column=hidden.column,
                        mutation=hidden.kind,
                        related_row=None if related is None else rendered.row_lines[related],
                    )
                )
        manifests[draft.name] = content
        labels += own
        records.append(_record(draft, content, data_rows, own, rng))

    _require_unique(records)
    return Batch(
        seed=seed,
        manifests=manifests,
        submissions=tuple(records),
        labels=tuple(sorted(labels, key=_label_order)),
        uncatchable=tuple(sorted(uncatchable, key=lambda u: (u.file, u.row, u.column))),
    )


def _label(
    draft: _Draft, row: int | None, column: str | None, code: ExpectedCode, mutation: str
) -> Label:
    return Label(
        file=draft.name,
        row=row,
        column=column,
        expected_code=code,
        severity=severity_of(code),
        mutation=mutation,
    )


def _label_order(label: Label) -> tuple[str, int, str, str]:
    return (label.file, label.row or 0, label.column or "", label.expected_code)


def _record(
    draft: _Draft, content: bytes, data_rows: int, labels: list[Label], rng: random.Random
) -> SubmissionRecord:
    """The index line, with invented but valid form fields (spec section 4.2)."""
    client = rng.randint(1, 12)
    failed = any(label.severity is ExpectedSeverity.ERROR for label in labels)
    return SubmissionRecord(
        file=draft.name,
        client_id=f"C-{client:03d}",
        project_name=f"Synthetic project {draft.number:03d}",
        requested_analysis=rng.choice(("variant_calling_qc", "variant_annotation")),
        contact_email=f"lab-contact-{client:03d}@example.org",
        category=draft.category,
        features=";".join(draft.features),
        data_rows=data_rows,
        expected_status=ExpectedStatus.VALIDATION_FAILED if failed else ExpectedStatus.VALIDATED,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
    )


def _require_unique(records: list[SubmissionRecord]) -> None:
    """The service refuses a file it has seen before, so two equal files are a fault."""
    repeated = [digest for digest, count in Counter(r.sha256 for r in records).items() if count > 1]
    if repeated:
        names = [r.file for r in records if r.sha256 in repeated]
        raise PlantingError(f"identical files in the batch: {', '.join(names)}")


def _style(features: list[str]) -> Style:
    return Style(
        bom="bom" in features,
        crlf="crlf" in features,
        padded="padded" in features,
        blank_lines="blank_lines" in features,
    )


def _reorder(sheet: Sheet, rng: random.Random) -> None:
    original = list(sheet.columns)
    rng.shuffle(sheet.columns)
    if sheet.columns == original:
        sheet.columns.append(sheet.columns.pop(0))


def _of(drafts: list[_Draft], category: Category) -> list[_Draft]:
    return [draft for draft in drafts if draft.category is category]


def _sheet_of(draft: _Draft) -> Sheet:
    assert draft.sheet is not None
    return draft.sheet


# ------------------------------------------------------------------ writing


def batch_files(batch: Batch) -> dict[str, bytes]:
    """Every file of the batch, by path relative to its folder."""
    files = {
        "batch.json": _summary(batch),
        "submissions.csv": _table(SubmissionRecord, batch.submissions),
        "labels.csv": _table(Label, batch.labels),
        "uncatchable_labels.csv": _table(UncatchableLabel, batch.uncatchable),
    }
    for name, content in batch.manifests.items():
        files[f"{MANIFEST_DIR}/{name}"] = content
    return files


def write_batch(batch: Batch, out_dir: Path) -> None:
    """Write the batch, refusing a folder that holds manifests from something else."""
    manifest_dir = out_dir / MANIFEST_DIR
    if manifest_dir.exists():
        strangers = sorted(p.name for p in manifest_dir.iterdir() if p.name not in batch.manifests)
        if strangers:
            raise FileExistsError(
                f"{manifest_dir} holds {len(strangers)} file(s) that are not part of this "
                f"batch, such as {strangers[0]!r}. Choose an empty folder."
            )
    manifest_dir.mkdir(parents=True, exist_ok=True)
    for relative, content in batch_files(batch).items():
        (out_dir / relative).write_bytes(content)


def _table(model: type[BaseModel], rows: Sequence[BaseModel]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(model.model_fields), lineterminator="\n")
    writer.writeheader()
    writer.writerows(row.model_dump(mode="json") for row in rows)
    return buffer.getvalue().encode("utf-8")


def _summary(batch: Batch) -> bytes:
    summary = {
        "generator_version": GENERATOR_VERSION,
        "seed": batch.seed,
        "reference_date": REFERENCE_DATE.isoformat(),
        "spec": "docs/architecture/track-a-spec.md, rule set v1",
        "limits_assumed": {
            "max_data_rows": MAX_DATA_ROWS,
            "max_header_columns": MAX_HEADER_COLUMNS,
        },
        "rates": "assumed for evaluation; not taken from any source or real service",
        "submissions": len(batch.submissions),
        "submissions_by_category": _counts(r.category for r in batch.submissions),
        "data_rows": sum(r.data_rows for r in batch.submissions),
        "labels": len(batch.labels),
        "labels_by_code": _counts(label.expected_code for label in batch.labels),
        "uncatchable_labels": len(batch.uncatchable),
        "uncatchable_by_mutation": _counts(u.mutation for u in batch.uncatchable),
    }
    return (json.dumps(summary, indent=2) + "\n").encode("utf-8")


def _counts(values: Iterable[str]) -> dict[str, int]:
    return dict(sorted(Counter(str(value) for value in values).items()))
