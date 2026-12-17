"""Validate a filled `fields.csv` and turn it into a `PaperRecord` (task 2.5, ADR 0028).

The label record is the same `PaperRecord` the model returns (ADR 0016), so task 2.7
compares like with like. The CSV column `quote` becomes the item's `evidence`.

Rules, in the order they are reported:

- every one of the 7 fields has at least one row, and `status` is `found` or `unknown`;
- `unknown` is one row with nothing else in it, and never mixed with `found` rows;
- a `found` item has a value (not blank, not a placeholder such as `n/a`), a `page` that is a
  whole number inside the document, and a `quote` (blank is allowed for `authors` only);
- the quote must be on its stated page under the v1 whitespace rule; a quote copied from a
  PDF viewer is also accepted when it matches after NFKC and joining line-end hyphens (the
  `loose_match` diagnostic of ADR 0016), because ligatures and hyphens copy differently;
- for `year`, `techniques`, `data_accessions` and `key_findings` the quote must contain the
  whole value (guide decision 5);
- `title` and `year` take one item, `key_findings` at most 5, no repeated value in a field.

A problem names a row and a code and never repeats cell text.
"""

from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from lifesciences_platform.documents.extraction.evidence import PageIndex, loose_normalise
from lifesciences_platform.documents.labelling.columns import FIELD_COLUMNS, FIELD_NAMES
from lifesciences_platform.documents.labelling.problems import (
    LabelProblem,
    collapse,
    read_table,
)
from lifesciences_platform.documents.schema import (
    PLACEHOLDER_VALUES,
    YEAR_MAX,
    YEAR_MIN,
    PaperRecord,
)

MAX_KEY_FINDINGS = 5
SINGLE_ITEM_FIELDS = frozenset({"title", "year"})
QUOTE_OPTIONAL_FIELDS = frozenset({"authors"})
QUOTE_MUST_CONTAIN_VALUE = frozenset({"year", "techniques", "data_accessions", "key_findings"})

# Hyphen, non-breaking hyphen, en dash, em dash and minus sign, all read as a plain hyphen.
_DASHES = str.maketrans(dict.fromkeys(map(chr, (0x2010, 0x2011, 0x2013, 0x2014, 0x2212)), "-"))

Row = tuple[int, dict[str, str]]


def _quote_contains(value: str, quote: str) -> bool:
    def normal(text: str) -> str:
        return loose_normalise(text).translate(_DASHES).casefold()

    return normal(value) in normal(quote)


def _page_cell(cell: str) -> int | None:
    return int(cell) if cell.isascii() and cell.isdigit() else None


def _year_cell(cell: str) -> int | None:
    return int(cell) if cell.isascii() and cell.isdigit() else None


class _FieldReader:
    def __init__(self, index: PageIndex, page_count: int):
        self.index = index
        self.page_count = page_count
        self.problems: list[LabelProblem] = []

    def problem(self, code: str, message: str, row: int | None) -> None:
        self.problems.append(LabelProblem(code, message, row))

    def read(self, name: str, rows: list[Row]) -> dict[str, object] | None:
        if not rows:
            self.problem(
                "missing_field",
                f"no row for {name}; write a row with status unknown if the paper does not say",
                None,
            )
            return None
        before = len(self.problems)
        statuses: list[str] = []
        for number, cells in rows:
            status = cells["status"].casefold()
            if status not in ("found", "unknown"):
                self.problem("bad_status", "status must be found or unknown", number)
            statuses.append(status)
        if len(self.problems) > before:
            return None
        if len(set(statuses)) > 1:
            self.problem("mixed_status", f"{name} has both found and unknown rows", rows[0][0])
            return None
        if statuses[0] == "unknown":
            return self._unknown(name, rows)
        return self._found(name, rows)

    def _unknown(self, name: str, rows: list[Row]) -> dict[str, object] | None:
        before = len(self.problems)
        if len(rows) > 1:
            self.problem("unknown_has_several_rows", f"{name} is unknown: use one row", rows[1][0])
        for number, cells in rows:
            if cells["value"] or cells["page"] or cells["quote"]:
                self.problem(
                    "unknown_with_content", "an unknown row has no value, page or quote", number
                )
        return None if len(self.problems) > before else {"status": "unknown", "items": []}

    def _found(self, name: str, rows: list[Row]) -> dict[str, object] | None:
        before = len(self.problems)
        limit = (
            1
            if name in SINGLE_ITEM_FIELDS
            else MAX_KEY_FINDINGS
            if name == "key_findings"
            else None
        )
        if limit is not None and len(rows) > limit:
            self.problem("too_many_items", f"{name} takes at most {limit} item(s)", rows[limit][0])
        items: list[dict[str, object]] = []
        seen: set[str] = set()
        for number, cells in rows:
            item = self._item(name, number, cells)
            if item is None:
                continue
            key = str(item["value"]).casefold()
            if key in seen:
                self.problem("duplicate_item", f"{name} repeats a value", number)
                continue
            seen.add(key)
            items.append(item)
        return None if len(self.problems) > before else {"status": "found", "items": items}

    def _item(self, name: str, number: int, cells: dict[str, str]) -> dict[str, object] | None:
        before = len(self.problems)
        value_text = collapse(cells["value"])
        value: str | int = value_text
        if not value_text:
            self.problem("missing_value", "a found item needs a value", number)
        elif name == "year":
            year = _year_cell(value_text)
            if year is None or not YEAR_MIN <= year <= YEAR_MAX:
                self.problem(
                    "bad_year", f"year must be four digits, {YEAR_MIN} to {YEAR_MAX}", number
                )
            else:
                value = year
        elif value_text.casefold() in PLACEHOLDER_VALUES:
            self.problem("placeholder_value", "a value is never a placeholder: use unknown", number)

        page = _page_cell(cells["page"])
        if page is None:
            self.problem(
                "bad_page", "page must be a whole number (PDF page, starting at 1)", number
            )
        elif not 1 <= page <= self.page_count:
            self.problem(
                "page_out_of_range", f"page {page} is outside 1..{self.page_count}", number
            )

        quote = cells["quote"]
        value_is_valid = len(self.problems) == before
        if page is not None and 1 <= page <= self.page_count:
            self._check_quote(name, number, page, quote, value_text if value_is_valid else "")
        elif not quote and name not in QUOTE_OPTIONAL_FIELDS:
            self.problem("missing_quote", f"{name} needs a quote", number)

        if len(self.problems) > before or page is None:
            return None
        return {"value": value, "page": page, "evidence": quote}

    def _check_quote(self, name: str, number: int, page: int, quote: str, value: str) -> None:
        if not collapse(quote):
            if name not in QUOTE_OPTIONAL_FIELDS:
                self.problem("missing_quote", f"{name} needs a quote", number)
            return
        result = self.index.check(page, quote)
        if result.reason is not None and not result.loose_match:
            elsewhere = (
                f"; it is on page(s) {', '.join(map(str, result.found_on_pages))}"
                if result.found_on_pages
                else ""
            )
            self.problem(result.reason, f"the quote is not on page {page}{elsewhere}", number)
            return
        if name in QUOTE_MUST_CONTAIN_VALUE and value and not _quote_contains(value, quote):
            self.problem("value_not_in_quote", "the quote must contain the whole value", number)


def validate_fields(
    rows: Sequence[Row], pages: Sequence[str]
) -> tuple[PaperRecord | None, list[LabelProblem]]:
    """Check the rows of a `fields.csv` against the stored pages (page 1 is pages[0])."""
    reader = _FieldReader(PageIndex(dict(enumerate(pages, start=1))), len(pages))
    grouped: dict[str, list[Row]] = {name: [] for name in FIELD_NAMES}
    for number, cells in rows:
        name = cells["field"].casefold()
        if name in grouped:
            grouped[name].append((number, cells))
        else:
            reader.problem("unknown_field", "the field name is not one of the 7 fields", number)
    built = {name: reader.read(name, grouped[name]) for name in FIELD_NAMES}
    if reader.problems:
        return None, sorted(reader.problems, key=lambda p: p.row or 0)
    try:
        return PaperRecord.model_validate(built), []
    except ValidationError as error:
        return None, [LabelProblem("schema_error", f"{error.error_count()} schema error(s)")]


def validate_fields_file(
    path: Path, pages: Sequence[str]
) -> tuple[PaperRecord | None, list[LabelProblem]]:
    """Read `fields.csv` at `path` and validate it."""
    table, problems = read_table(path, FIELD_COLUMNS)
    if problems:
        return None, problems
    if not table:
        return None, [LabelProblem("no_rows", "the file has no label rows")]
    return validate_fields(table, pages)
