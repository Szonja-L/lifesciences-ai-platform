"""Load one synthetic batch: committed labels and index, manifests regenerated from the seed.

The manifests are not in git (ADR 0013), so they are rebuilt here and each one is checked
against the SHA-256 in `submissions.csv`. A measurement on different bytes than the labels
describe would be meaningless, so any difference is refused.
"""

import csv
import hashlib
import io
import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from lifesciences_platform.analytics.synthetic_batch.generate import GENERATOR_VERSION, build_batch
from lifesciences_platform.analytics.synthetic_batch.models import (
    Label,
    SubmissionRecord,
    UncatchableLabel,
)
from lifesciences_platform.common.validation.engine import MAX_HEADER_COLUMNS

INFO_FILE = "batch.json"
SUBMISSIONS_FILE = "submissions.csv"
LABELS_FILE = "labels.csv"
UNCATCHABLE_FILE = "uncatchable_labels.csv"
EMPTY_MEANS_NONE = ("row", "column", "related_row")


class KpiInputError(ValueError):
    """The batch folder is missing something, unreadable or does not match its generator."""


class BatchInfo(BaseModel):
    """What the KPI run takes from `batch.json`."""

    model_config = ConfigDict(frozen=True)

    generator_version: str
    seed: int
    reference_date: date  # the validation date: the batch is built relative to it
    max_data_rows: int = Field(gt=0)
    max_header_columns: int = Field(gt=0)


class EvaluationBatch(BaseModel):
    """A batch ready to be measured."""

    model_config = ConfigDict(frozen=True)

    info: BatchInfo
    submissions: tuple[SubmissionRecord, ...]
    labels: tuple[Label, ...]
    uncatchable: tuple[UncatchableLabel, ...]
    manifests: dict[str, bytes]  # file name -> content, for every submission


def load_evaluation_batch(batch_dir: Path) -> EvaluationBatch:
    """Read the committed files and rebuild the manifests, refusing any inconsistency."""
    info = _read_info(batch_dir / INFO_FILE)
    submissions = _read_rows(batch_dir / SUBMISSIONS_FILE, SubmissionRecord)
    labels = _read_rows(batch_dir / LABELS_FILE, Label)
    uncatchable = _read_rows(batch_dir / UNCATCHABLE_FILE, UncatchableLabel)
    if not submissions:
        raise KpiInputError(f"{SUBMISSIONS_FILE} lists no submissions")

    names = [record.file for record in submissions]
    if len(set(names)) != len(names):
        raise KpiInputError(f"{SUBMISSIONS_FILE} names a file twice")
    for table, files in (
        (LABELS_FILE, {label.file for label in labels}),
        (UNCATCHABLE_FILE, {label.file for label in uncatchable}),
    ):
        unknown = sorted(files - set(names))
        if unknown:
            raise KpiInputError(f"{table} names {unknown[0]!r}, not in {SUBMISSIONS_FILE}")

    return EvaluationBatch(
        info=info,
        submissions=submissions,
        labels=labels,
        uncatchable=uncatchable,
        manifests=_regenerate(info, submissions),
    )


def _regenerate(info: BatchInfo, submissions: Sequence[SubmissionRecord]) -> dict[str, bytes]:
    if info.generator_version != GENERATOR_VERSION:
        raise KpiInputError(
            f"the batch was written by generator version {info.generator_version}, "
            f"the code is version {GENERATOR_VERSION}"
        )
    if info.max_header_columns != MAX_HEADER_COLUMNS:
        raise KpiInputError(
            f"the batch assumes a header limit of {info.max_header_columns} columns, "
            f"the engine uses {MAX_HEADER_COLUMNS}"
        )
    built = build_batch(info.seed).manifests
    manifests: dict[str, bytes] = {}
    for record in submissions:
        content = built.get(record.file)
        if content is None or hashlib.sha256(content).hexdigest() != record.sha256:
            raise KpiInputError(
                f"the regenerated {record.file} does not match the checksum in {SUBMISSIONS_FILE}"
            )
        manifests[record.file] = content
    return manifests


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise KpiInputError(f"{path} does not exist") from None
    except (OSError, UnicodeDecodeError) as error:
        raise KpiInputError(f"could not read {path}: {error}") from None


def _read_info(path: Path) -> BatchInfo:
    try:
        raw: dict[str, Any] = json.loads(_read_text(path))
        limits = raw["limits_assumed"]
        return BatchInfo(
            generator_version=raw["generator_version"],
            seed=raw["seed"],
            reference_date=raw["reference_date"],
            max_data_rows=limits["max_data_rows"],
            max_header_columns=limits["max_header_columns"],
        )
    except (json.JSONDecodeError, KeyError, TypeError, ValidationError) as error:
        raise KpiInputError(f"{path.name} is not a readable batch summary: {error}") from None


def _read_rows[Row: BaseModel](path: Path, model: type[Row]) -> tuple[Row, ...]:
    reader = csv.DictReader(io.StringIO(_read_text(path)))
    missing = [name for name in model.model_fields if name not in (reader.fieldnames or [])]
    if missing:
        raise KpiInputError(f"{path.name} has no column(s) {missing}")
    rows: list[Row] = []
    for line, raw in enumerate(reader, start=2):
        values = {
            key: None if key in EMPTY_MEANS_NONE and value == "" else value
            for key, value in raw.items()
        }
        try:
            rows.append(model.model_validate(values))
        except ValidationError as error:
            raise KpiInputError(f"{path.name} line {line}: {error}") from None
    return tuple(rows)
