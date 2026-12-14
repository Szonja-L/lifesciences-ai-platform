"""Run rule set v1 on every manifest of a batch and match the issues against its labels.

The validation date and row limit come from the batch, never from the clock or a developer's
settings, so a run can be repeated. An engine crash is recorded as the workflow would leave
it (the submission stays SUBMITTED, spec section 6), not hidden and not fatal to the run.
"""

import tempfile
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from lifesciences_platform.analytics.kpis.batch import EvaluationBatch
from lifesciences_platform.analytics.kpis.matching import Match, combine, match_file
from lifesciences_platform.analytics.synthetic_batch.models import SubmissionRecord
from lifesciences_platform.common.schemas import SubmissionStatus
from lifesciences_platform.common.validation import (
    RULE_SET_V1,
    Severity,
    ValidationIssue,
    validate_manifest,
)

Validator = Callable[[Path], list[ValidationIssue]]

FINAL_STATES = frozenset({SubmissionStatus.VALIDATED, SubmissionStatus.VALIDATION_FAILED})


class FileResult(BaseModel):
    """What the engine did with one manifest."""

    model_config = ConfigDict(frozen=True)

    record: SubmissionRecord
    status: SubmissionStatus
    issues: tuple[ValidationIssue, ...]
    failure: str | None = None  # exception class name when the engine did not finish


def status_for(issues: list[ValidationIssue]) -> SubmissionStatus:
    """The rule of `workflows.validate_submission`; the timing run checks they agree."""
    has_errors = any(issue.severity is Severity.ERROR for issue in issues)
    return SubmissionStatus.VALIDATION_FAILED if has_errors else SubmissionStatus.VALIDATED


def validate_batch(batch: EvaluationBatch, validator: Validator | None = None) -> list[FileResult]:
    """Validate every manifest, in index order."""

    def rule_set_v1(path: Path) -> list[ValidationIssue]:
        return validate_manifest(
            path, RULE_SET_V1, today=batch.info.reference_date, max_rows=batch.info.max_data_rows
        )

    check = validator or rule_set_v1
    results: list[FileResult] = []
    with tempfile.TemporaryDirectory() as folder:
        for record in batch.submissions:
            path = Path(folder) / record.file
            path.write_bytes(batch.manifests[record.file])
            try:
                issues = check(path)
            except Exception as error:  # as broad as the workflow: any crash means SUBMITTED
                results.append(
                    FileResult(
                        record=record,
                        status=SubmissionStatus.SUBMITTED,
                        issues=(),
                        failure=type(error).__name__,
                    )
                )
                continue
            results.append(
                FileResult(record=record, status=status_for(issues), issues=tuple(issues))
            )
    return results


def match_batch(batch: EvaluationBatch, results: list[FileResult]) -> Match:
    return combine(
        [
            match_file(
                result.record.file,
                result.issues,
                [label for label in batch.labels if label.file == result.record.file],
                [label for label in batch.uncatchable if label.file == result.record.file],
            )
            for result in results
        ]
    )
