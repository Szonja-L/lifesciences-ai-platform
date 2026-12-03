"""Files broken as a whole (spec sections 7 and 9).

Each holds exactly one file-level fault, because the spec stops at the first and does not
say which of two would win.
"""

import random
from collections.abc import Callable
from dataclasses import dataclass

from lifesciences_platform.analytics.synthetic_batch.models import ExpectedCode
from lifesciences_platform.analytics.synthetic_batch.sheet import (
    LABEL_COLUMN,
    MAX_DATA_ROWS,
    MAX_HEADER_COLUMNS,
    SCHEMA_COLUMNS,
    Sheet,
    Style,
    clean_sheet,
    render,
)

MARKER = "XXMARKERXX"  # stands where raw bytes are put in after the CSV is written


@dataclass(frozen=True)
class BrokenFile:
    content: bytes
    data_rows: int


@dataclass(frozen=True)
class FileFault:
    name: str
    code: ExpectedCode
    build: Callable[[random.Random, int], BrokenFile]  # takes the submission number


def _empty(content: bytes) -> Callable[[random.Random, int], BrokenFile]:
    return lambda rng, number: BrokenFile(content, 0)


def _sheet(rng: random.Random, number: int, rows: int | None = None) -> Sheet:
    return clean_sheet(rng, number, rows or rng.randint(4, 24))


def _written(sheet: Sheet, rng: random.Random, style: Style | None = None) -> BrokenFile:
    return BrokenFile(render(sheet, style or Style(), rng).content, len(sheet.rows))


def _with_marker(column: str, replacement: bytes) -> Callable[[random.Random, int], BrokenFile]:
    def build(rng: random.Random, number: int) -> BrokenFile:
        sheet = _sheet(rng, number)
        rng.choice(sheet.rows)[column] = MARKER
        written = _written(sheet, rng)
        return BrokenFile(written.content.replace(MARKER.encode(), replacement), written.data_rows)

    return build


def _repeated_column(rng: random.Random, number: int) -> BrokenFile:
    sheet = _sheet(rng, number)
    sheet.columns.append("organism")
    return _written(sheet, rng)


def _header_only(
    style: Style, *, reverse: bool = False
) -> Callable[[random.Random, int], BrokenFile]:
    def build(rng: random.Random, number: int) -> BrokenFile:
        columns = list(reversed(SCHEMA_COLUMNS)) if reverse else list(SCHEMA_COLUMNS)
        content = render(Sheet(columns, []), style, rng).content
        if style.blank_lines:  # render() has no row to put them between
            content += b",,,,,,,,\r\n\r\n"
        return BrokenFile(content, 0)

    return build


def _too_many_rows(rows: int) -> Callable[[random.Random, int], BrokenFile]:
    return lambda rng, number: _written(_sheet(rng, number, rows), rng)


def _too_many_columns(columns: int) -> Callable[[random.Random, int], BrokenFile]:
    def build(rng: random.Random, number: int) -> BrokenFile:
        sheet = _sheet(rng, number)
        for extra in range(columns - len(sheet.columns)):
            sheet.add_column(f"extra_{extra + 1:02d}", ["x"] * len(sheet.rows))
        return _written(sheet, rng)

    return build


FILE_FAULTS: tuple[FileFault, ...] = (
    FileFault("zero_bytes", ExpectedCode.EMPTY_FILE, _empty(b"")),
    FileFault("only_whitespace", ExpectedCode.EMPTY_FILE, _empty(b"   \n\n  \n")),
    FileFault("only_commas", ExpectedCode.EMPTY_FILE, _empty(b",,,,,,,,\n,,,,,,,,\n")),
    # 0xE9 is "e acute" in Latin-1 and not valid UTF-8 on its own.
    FileFault("latin1_byte", ExpectedCode.MALFORMED_CSV, _with_marker(LABEL_COLUMN, b"caf\xe9")),
    FileFault("nul_byte", ExpectedCode.MALFORMED_CSV, _with_marker(LABEL_COLUMN, b"ab\x00cd")),
    FileFault(
        "unclosed_quote", ExpectedCode.MALFORMED_CSV, _with_marker(LABEL_COLUMN, b'"unclosed')
    ),
    FileFault("repeated_column_name", ExpectedCode.MALFORMED_CSV, _repeated_column),
    FileFault(
        "unquoted_decimal_comma",
        ExpectedCode.MALFORMED_CSV,
        _with_marker("dna_conc_ng_per_ul", b"42,5"),
    ),
    FileFault("header_only", ExpectedCode.NO_DATA_ROWS, _header_only(Style())),
    FileFault(
        "header_only_reordered", ExpectedCode.NO_DATA_ROWS, _header_only(Style(), reverse=True)
    ),
    FileFault("header_only_with_bom", ExpectedCode.NO_DATA_ROWS, _header_only(Style(bom=True))),
    FileFault(
        "header_then_blank_lines",
        ExpectedCode.NO_DATA_ROWS,
        _header_only(Style(crlf=True, blank_lines=True)),
    ),
    FileFault("one_row_too_many", ExpectedCode.TOO_MANY_ROWS, _too_many_rows(MAX_DATA_ROWS + 1)),
    FileFault(
        "many_rows_too_many", ExpectedCode.TOO_MANY_ROWS, _too_many_rows(MAX_DATA_ROWS + 200)
    ),
    FileFault(
        "one_column_too_many",
        ExpectedCode.TOO_MANY_COLUMNS,
        _too_many_columns(MAX_HEADER_COLUMNS + 1),
    ),
    FileFault(
        "many_columns_too_many",
        ExpectedCode.TOO_MANY_COLUMNS,
        _too_many_columns(MAX_HEADER_COLUMNS + 10),
    ),
)
