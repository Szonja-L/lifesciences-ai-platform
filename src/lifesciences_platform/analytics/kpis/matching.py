"""Match validator issues against planted labels (ADR 0021).

A rule label is matched one-to-one by an issue with the same row, column and code in the
same file. An empty row or column matches only an empty one. Every issue left over is
classified by where it sits:

| Left-over issue sits on                        | Class                                |
|------------------------------------------------|--------------------------------------|
| a cell with only an uncatchable label (first)  | uncatchable mistake caught           |
| a cell with a rule label no issue has matched  | false positive: wrong code           |
| any other labelled cell                        | false positive: extra on labelled    |
| a cell with no label                           | false positive: unlabelled location  |

An uncatchable label has no expected code, so any code on its cell counts, once.
"""

from collections.abc import Sequence
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from lifesciences_platform.analytics.synthetic_batch.models import Label, UncatchableLabel
from lifesciences_platform.common.validation import ValidationIssue

Location = tuple[int | None, str | None]  # row, column
Key = tuple[int | None, str | None, str]  # row, column, code


class FalsePositiveKind(StrEnum):
    UNLABELLED_LOCATION = "unlabelled_location"  # what spec section 11 calls a false positive
    WRONG_CODE = "wrong_code"
    EXTRA_ON_LABELLED = "extra_on_labelled"


class _Result(BaseModel):
    model_config = ConfigDict(frozen=True)


class Matched(_Result):
    label: Label
    issue: ValidationIssue


class FalsePositive(_Result):
    file: str
    kind: FalsePositiveKind
    issue: ValidationIssue


class UncatchableCaught(_Result):
    label: UncatchableLabel
    issue: ValidationIssue


class Match(_Result):
    """Every label and every issue ends up in exactly one of these."""

    matched: tuple[Matched, ...] = ()
    missed: tuple[Label, ...] = ()
    false_positives: tuple[FalsePositive, ...] = ()
    uncatchable_caught: tuple[UncatchableCaught, ...] = ()
    uncatchable_missed: tuple[UncatchableLabel, ...] = ()

    @property
    def issues(self) -> int:
        return len(self.matched) + len(self.false_positives) + len(self.uncatchable_caught)


def combine(matches: Sequence[Match]) -> Match:
    return Match(
        matched=tuple(item for m in matches for item in m.matched),
        missed=tuple(item for m in matches for item in m.missed),
        false_positives=tuple(item for m in matches for item in m.false_positives),
        uncatchable_caught=tuple(item for m in matches for item in m.uncatchable_caught),
        uncatchable_missed=tuple(item for m in matches for item in m.uncatchable_missed),
    )


def match_file(
    file: str,
    issues: Sequence[ValidationIssue],
    labels: Sequence[Label],
    uncatchable: Sequence[UncatchableLabel],
) -> Match:
    """Match the issues of one file against that file's labels."""
    if ({x.file for x in labels} | {x.file for x in uncatchable}) - {file}:
        raise ValueError(f"labels of another file were passed for {file}")

    unused: dict[Key, list[Label]] = {}
    for label in labels:
        unused.setdefault((label.row, label.column, str(label.expected_code)), []).append(label)

    # All exact matches first, so that the order of the issues cannot change the outcome.
    matched: list[Matched] = []
    leftover: list[ValidationIssue] = []
    for issue in issues:
        candidates = unused.get((issue.row, issue.column, str(issue.code)))
        if candidates:
            matched.append(Matched(label=candidates.pop(0), issue=issue))
        else:
            leftover.append(issue)
    missed = tuple(label for candidates in unused.values() for label in candidates)

    missed_at: set[Location] = {(label.row, label.column) for label in missed}
    labelled_at: set[Location] = {(label.row, label.column) for label in labels}
    open_uncatchable: dict[Location, list[UncatchableLabel]] = {}
    for hidden in uncatchable:
        open_uncatchable.setdefault((hidden.row, hidden.column), []).append(hidden)
    uncatchable_at = set(open_uncatchable)

    false_positives: list[FalsePositive] = []
    caught: list[UncatchableCaught] = []
    for issue in leftover:
        location = (issue.row, issue.column)
        if location not in labelled_at and open_uncatchable.get(location):
            caught.append(UncatchableCaught(label=open_uncatchable[location].pop(0), issue=issue))
            continue
        if location in missed_at:
            kind = FalsePositiveKind.WRONG_CODE
        elif location in labelled_at or location in uncatchable_at:
            kind = FalsePositiveKind.EXTRA_ON_LABELLED
        else:
            kind = FalsePositiveKind.UNLABELLED_LOCATION
        false_positives.append(FalsePositive(file=file, kind=kind, issue=issue))

    return Match(
        matched=tuple(matched),
        missed=missed,
        false_positives=tuple(false_positives),
        uncatchable_caught=tuple(caught),
        uncatchable_missed=tuple(h for rest in open_uncatchable.values() for h in rest),
    )
