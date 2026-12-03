"""Valid synthetic manifests (spec sections 7 and 8) and how they are written to bytes.

Every value is invented. Sample ids are `S-` plus digits; labels and file names are built
from the submission number, which also keeps the files different from each other.
"""

import csv
import io
import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

LABEL_COLUMN = "client_sample_label"  # the only optional column
SCHEMA_COLUMNS = (
    "sample_id",
    LABEL_COLUMN,
    "organism",
    "reference_genome",
    "sample_type",
    "assay",
    "variant_file",
    "dna_conc_ng_per_ul",
    "collection_date",
)
REQUIRED_COLUMNS = tuple(name for name in SCHEMA_COLUMNS if name != LABEL_COLUMN)
REFERENCE_FOR = {"Homo sapiens": "GRCh38", "Mus musculus": "GRCm39"}
SAMPLE_TYPES = ("blood", "saliva", "tissue", "cell_line", "dna_extract")
ASSAYS = ("WGS", "WES", "targeted_panel")
MAX_DATA_ROWS = 1000
MAX_HEADER_COLUMNS = 50

# No valid collection date is later than this, and planted future dates are in the 2090s,
# so the labels stay true whatever day the batch is validated on after this date.
REFERENCE_DATE = date(2026, 11, 30)
EARLIEST_COLLECTION = date(2025, 6, 1)


@dataclass
class Sheet:
    """A manifest before it is written. `""` in `columns` is a column with no name."""

    columns: list[str]
    rows: list[dict[str, str]]

    def add_column(self, name: str, values: Sequence[str]) -> None:
        self.columns.append(name)
        for row, value in zip(self.rows, values, strict=True):
            row[name] = value

    def drop_column(self, name: str) -> None:
        self.columns.remove(name)
        for row in self.rows:
            del row[name]

    def rename_column(self, old: str, new: str) -> None:
        self.columns[self.columns.index(old)] = new
        for row in self.rows:
            row[new] = row.pop(old)


@dataclass(frozen=True)
class Style:
    """Ways of writing a file that the spec allows and that must raise nothing."""

    bom: bool = False
    crlf: bool = False
    padded: bool = False  # whitespace around some values and one column name
    blank_lines: bool = False


@dataclass(frozen=True)
class Rendered:
    content: bytes
    row_lines: tuple[int, ...]  # file line on which each data row starts


def clean_sheet(rng: random.Random, number: int, row_count: int) -> Sheet:
    first_id = rng.randint(1, 9999 - row_count)
    return Sheet(
        columns=list(SCHEMA_COLUMNS),
        rows=[_clean_row(rng, number, index, first_id + index) for index in range(row_count)],
    )


def _clean_row(rng: random.Random, number: int, index: int, sample_number: int) -> dict[str, str]:
    organism = "Homo sapiens" if rng.random() < 0.75 else "Mus musculus"
    extension = ".vcf" if rng.random() < 0.15 else ".vcf.gz"
    return {
        "sample_id": f"S-{sample_number:04d}",
        LABEL_COLUMN: "" if rng.random() < 0.1 else f"b{number:03d}_s{index + 1}",
        "organism": organism,
        "reference_genome": REFERENCE_FOR[organism],
        "sample_type": rng.choice(SAMPLE_TYPES),
        "assay": rng.choice(ASSAYS),
        "variant_file": f"B{number:03d}-{index + 1:04d}{extension}",
        "dna_conc_ng_per_ul": _clean_concentration(rng),
        "collection_date": _clean_date(rng).isoformat(),
    }


def _clean_concentration(rng: random.Random) -> str:
    if rng.random() < 0.03:
        return rng.choice(("0.5", "500"))  # the limits are inclusive
    tenths = rng.randint(6, 4999)
    if rng.random() < 0.1:
        return str(max(1, tenths // 10))  # a whole number is a valid decimal
    return f"{tenths // 10}.{tenths % 10}"


def _clean_date(rng: random.Random) -> date:
    if rng.random() < 0.03:
        return REFERENCE_DATE  # "not later than the validation date" includes the day itself
    return EARLIEST_COLLECTION + timedelta(
        days=rng.randrange((REFERENCE_DATE - EARLIEST_COLLECTION).days)
    )


def render(sheet: Sheet, style: Style, rng: random.Random) -> Rendered:
    """Write the sheet as CSV bytes and note which line each row landed on."""
    newline = "\r\n" if style.crlf else "\n"
    header = list(sheet.columns)
    records = [[row[name] for name in sheet.columns] for row in sheet.rows]
    if style.padded:
        _pad(header, records, rng)
    blank_before = _blank_positions(len(records), rng) if style.blank_lines else {}

    parts = [_csv_line(header, newline)]
    next_line = 1 + parts[0].count("\n")
    row_lines: list[int] = []
    for index, record in enumerate(records):
        if index in blank_before:
            parts.append(blank_before[index].format(commas="," * (len(header) - 1)) + newline)
            next_line += 1
        row_lines.append(next_line)
        parts.append(_csv_line(record, newline))
        next_line += parts[-1].count("\n")  # a quoted value may span lines
    if style.blank_lines:
        parts.append(newline)

    encoding = "utf-8-sig" if style.bom else "utf-8"
    return Rendered("".join(parts).encode(encoding), tuple(row_lines))


def _csv_line(cells: Sequence[str], newline: str) -> str:
    buffer = io.StringIO(newline="")
    csv.writer(buffer, lineterminator=newline).writerow(cells)
    return buffer.getvalue()


def _pad(header: list[str], records: list[list[str]], rng: random.Random) -> None:
    """Add surrounding whitespace, which the spec says is trimmed before any check."""
    named = [position for position, name in enumerate(header) if name]
    position = rng.choice(named)
    header[position] = f" {header[position]} "
    for record in records:
        for index, value in enumerate(record):
            if value and rng.random() < 0.15:
                record[index] = f"  {value} "


def _blank_positions(row_count: int, rng: random.Random) -> dict[int, str]:
    """Row index -> a blank line to put before it: truly empty, or only empty cells."""
    if row_count == 0:
        return {}
    positions = sorted(rng.sample(range(row_count), k=min(2, row_count)))
    return dict(zip(positions, ("", "{commas}"), strict=False))
