"""Problems found in a label file, and reading a label CSV safely.

A problem carries a code, a row number and a message built from numbers and column names
only. It never repeats what was typed in a cell or what a page says: label text and paper
text stay out of terminal output and logs.
"""

import csv
import hashlib
import io
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from lifesciences_platform.documents.labelling.columns import (
    MODEL_SHAPED_COLUMNS,
    MODEL_SHAPED_PREFIXES,
)

_DELIMITERS = (",", ";", "\t")


@dataclass(frozen=True)
class LabelProblem:
    code: str
    message: str
    row: int | None = None  # spreadsheet row: the header is row 1, the first label row is 2

    def __str__(self) -> str:
        where = f"row {self.row}: " if self.row is not None else ""
        return f"{where}{self.code}: {self.message}"


def sha256_lf(path: Path) -> str:
    """SHA-256 of a text file with CRLF read as LF, the same on every checkout."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def collapse(text: str) -> str:
    """The v1 whitespace rule: runs of whitespace become one space, the ends are stripped."""
    return " ".join(text.split())


def _is_model_shaped(name: str) -> bool:
    folded = name.casefold()
    return folded in MODEL_SHAPED_COLUMNS or folded.startswith(MODEL_SHAPED_PREFIXES)


def read_table(
    path: Path, expected: Sequence[str]
) -> tuple[list[tuple[int, dict[str, str]]], list[LabelProblem]]:
    """Read a label CSV into (row number, cells) pairs, with the problems found on the way.

    Accepts a UTF-8 byte order mark and a comma, semicolon or tab delimiter (Excel on a
    European locale saves with semicolons), chosen from the header line. The header must be
    exactly the expected columns in any order. Blank rows are skipped.
    """
    problems: list[LabelProblem] = []
    try:
        content = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        return [], [LabelProblem("not_utf8", "the file is not UTF-8; save it as CSV UTF-8")]
    except OSError:
        return [], [LabelProblem("unreadable_file", "the file could not be read")]

    header_line = content.splitlines()[0] if content.strip() else ""
    delimiter = max(_DELIMITERS, key=header_line.count) if header_line else ","
    reader = csv.reader(io.StringIO(content, newline=""), delimiter=delimiter)
    try:
        all_rows = list(reader)
    except csv.Error:
        return [], [LabelProblem("bad_csv", "the file is not valid CSV")]
    if not all_rows:
        return [], [LabelProblem("empty_file", "the file has no header row")]

    header = [cell.strip() for cell in all_rows[0]]
    shaped = [name for name in header if _is_model_shaped(name)]
    if shaped:
        problems.append(
            LabelProblem(
                "model_shaped_column",
                f"{len(shaped)} column(s) look like model output; labels never carry any. "
                "Start again from a generated template",
                row=1,
            )
        )
    unexpected = [name for name in header if name not in expected and not _is_model_shaped(name)]
    missing = [name for name in expected if name not in header]
    if unexpected:
        problems.append(
            LabelProblem("unexpected_column", f"{len(unexpected)} column(s) not in the layout", 1)
        )
    if missing:
        problems.append(
            LabelProblem("missing_column", f"missing column(s): {', '.join(missing)}", 1)
        )
    if len(set(header)) != len(header):
        problems.append(LabelProblem("duplicate_column", "a column name appears twice", 1))
    if problems:
        return [], problems

    rows: list[tuple[int, dict[str, str]]] = []
    for number, cells in enumerate(all_rows[1:], start=2):
        if not any(cell.strip() for cell in cells):
            continue
        if len(cells) > len(header):
            problems.append(
                LabelProblem("too_many_cells", "the row has more cells than columns", number)
            )
            continue
        padded = [*cells, *[""] * (len(header) - len(cells))]
        rows.append(
            (number, {name: cell.strip() for name, cell in zip(header, padded, strict=True)})
        )
    return rows, problems
