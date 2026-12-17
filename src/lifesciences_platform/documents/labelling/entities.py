"""Validate a filled `entities.csv` into entity spans on page 1 (task 2.5, ADR 0028).

A span is `start` and `end` offsets into the stored page 1 text: 0-based, `end` exclusive,
counted in Python characters (Unicode code points), the same as `char_length` in
PostgreSQL. `text` is the exact slice `page[start:end]`.

Nobody counts characters by hand, so a row gives the text and the tool finds the offsets:

- `text` alone: it must occur exactly once as a whole token (the characters before and after
  must not be letters, digits or underscore; case matters; a run of whitespace in the text
  matches any run of whitespace on the page, so a mention broken across a line still matches);
- `which` = `all`: every such occurrence; `which` = a number n: the n-th, counted from 1;
- `start` and `end` together: used as given, and the slice must equal `text` under the same
  whitespace rule. A span never starts or ends on whitespace.

One row `none` and nothing else says the page has no entities. A file with no rows is
refused, so "forgot" and "none" never look the same. Spans may not overlap.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from lifesciences_platform.documents.labelling.columns import (
    ENTITY_COLUMNS,
    ENTITY_TYPES,
    NO_ENTITIES,
)
from lifesciences_platform.documents.labelling.problems import (
    LabelProblem,
    collapse,
    read_table,
)

Row = tuple[int, dict[str, str]]
_SIGNED_INTEGER = re.compile(r"-?\d+")


@dataclass(frozen=True)
class EntitySpan:
    entity_type: str
    start: int
    end: int
    text: str  # the exact slice of the page


def find_matches(page_text: str, text: str) -> list[tuple[int, int]]:
    """Whole-token, case-sensitive matches of `text`, left to right, not overlapping."""
    tokens = text.split()
    if not tokens:
        return []
    pattern = r"(?<!\w)" + r"\s+".join(re.escape(token) for token in tokens) + r"(?!\w)"
    return [(match.start(), match.end()) for match in re.finditer(pattern, page_text)]


def _signed(cell: str) -> int | None:
    return int(cell) if cell.isascii() and _SIGNED_INTEGER.fullmatch(cell) else None


def _spans_for_row(
    number: int, cells: dict[str, str], page_text: str, problems: list[LabelProblem]
) -> list[tuple[int, EntitySpan]]:
    entity_type = cells["entity_type"].casefold()
    if entity_type not in ENTITY_TYPES:
        problems.append(
            LabelProblem(
                "bad_entity_type", f"entity_type must be one of {', '.join(ENTITY_TYPES)}", number
            )
        )
        return []
    text = collapse(cells["text"])
    if not text:
        problems.append(LabelProblem("missing_text", "the span needs its text", number))
        return []
    if cells["start"] or cells["end"]:
        return _explicit(number, cells, entity_type, text, page_text, problems)

    matches = find_matches(page_text, text)
    which = cells["which"].casefold()
    if not matches:
        problems.append(LabelProblem("text_not_on_page", "the text is not on page 1", number))
        return []
    if which == "all":
        chosen = matches
    elif which.isascii() and which.isdigit() and 1 <= int(which) <= len(matches):
        chosen = [matches[int(which) - 1]]
    elif which:
        problems.append(
            LabelProblem(
                "bad_which", f"which must be all or a number from 1 to {len(matches)}", number
            )
        )
        return []
    elif len(matches) == 1:
        chosen = matches
    else:
        problems.append(
            LabelProblem(
                "ambiguous_text",
                f"the text occurs {len(matches)} times: set which to all or to 1..{len(matches)}",
                number,
            )
        )
        return []
    return [(number, EntitySpan(entity_type, s, e, page_text[s:e])) for s, e in chosen]


def _explicit(
    number: int,
    cells: dict[str, str],
    entity_type: str,
    text: str,
    page_text: str,
    problems: list[LabelProblem],
) -> list[tuple[int, EntitySpan]]:
    if not (cells["start"] and cells["end"]):
        problems.append(LabelProblem("offsets_incomplete", "give both start and end", number))
        return []
    start, end = _signed(cells["start"]), _signed(cells["end"])
    if start is None or end is None:
        problems.append(LabelProblem("bad_offsets", "start and end must be whole numbers", number))
        return []
    if cells["which"]:
        problems.append(
            LabelProblem("which_with_offsets", "leave which empty with offsets", number)
        )
        return []
    if not 0 <= start < end <= len(page_text):
        problems.append(
            LabelProblem(
                "offsets_outside_page",
                f"offsets {start}..{end} are not inside the page text (0..{len(page_text)})",
                number,
            )
        )
        return []
    sliced = page_text[start:end]
    if sliced != sliced.strip():
        problems.append(
            LabelProblem("span_edge_whitespace", "a span cannot start or end on whitespace", number)
        )
        return []
    if collapse(sliced) != text:
        problems.append(
            LabelProblem(
                "offsets_do_not_match_text",
                "the page text at those offsets is not the text",
                number,
            )
        )
        return []
    return [(number, EntitySpan(entity_type, start, end, sliced))]


def _overlaps(spans: list[tuple[int, EntitySpan]]) -> list[LabelProblem]:
    problems: list[LabelProblem] = []
    ordered = sorted(spans, key=lambda item: (item[1].start, item[1].end, item[0]))
    for (_, earlier), (row, later) in pairwise(ordered):
        if later.start < earlier.end:
            code = (
                "duplicate_span"
                if (later.start, later.end) == (earlier.start, earlier.end)
                else "overlapping_spans"
            )
            problems.append(LabelProblem(code, "this span overlaps another span", row))
    return problems


def validate_entities(
    rows: Sequence[Row], page_text: str
) -> tuple[list[EntitySpan] | None, list[LabelProblem]]:
    """Resolve the rows to spans. An empty list with no problems means `none`."""
    if any(cells["entity_type"].casefold() == NO_ENTITIES for _, cells in rows):
        others = len(rows) > 1 or any(
            cells[name] for _, cells in rows for name in ("text", "which", "start", "end")
        )
        if others:
            return None, [LabelProblem("none_not_alone", "a none row stands alone", rows[0][0])]
        return [], []

    problems: list[LabelProblem] = []
    spans: list[tuple[int, EntitySpan]] = []
    for number, cells in rows:
        spans += _spans_for_row(number, cells, page_text, problems)
    problems += _overlaps(spans)
    if problems:
        return None, sorted(problems, key=lambda p: p.row or 0)
    return sorted((span for _, span in spans), key=lambda s: (s.start, s.end, s.entity_type)), []


def validate_entities_file(
    path: Path, page_text: str
) -> tuple[list[EntitySpan] | None, list[LabelProblem]]:
    """Read `entities.csv` at `path` and validate it against the page 1 text."""
    table, problems = read_table(path, ENTITY_COLUMNS)
    if problems:
        return None, problems
    if not table:
        return None, [
            LabelProblem(
                "no_rows", "no entity rows: add the spans, or one row none if there are none"
            )
        ]
    return validate_entities(table, page_text)
