"""Put mistakes into a valid sheet and say what was put where.

Each expected code comes from the spec's description of the mistake (sections 8 and 9),
never from running the validator. One cell takes at most one mistake, and a cell another
mistake depends on is protected, so no spec rule can hide a label or add an unlabelled one:

- a duplicate needs the earlier `sample_id` to stay valid;
- a wrong reference genome needs the organism to stay valid (spec section 8.1).
"""

import random
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from lifesciences_platform.analytics.synthetic_batch.models import ExpectedCode, HiddenKind
from lifesciences_platform.analytics.synthetic_batch.sheet import (
    LABEL_COLUMN,
    REFERENCE_FOR,
    REQUIRED_COLUMNS,
    Sheet,
)

MAX_PLANTED_PER_ROW = 3  # also keeps any row from being emptied, which would hide it


@dataclass(frozen=True)
class Planted:
    row_index: int | None  # position in Sheet.rows; None for a header-level mistake
    column: str | None
    code: ExpectedCode
    mutation: str


@dataclass(frozen=True)
class Hidden:
    row_index: int
    related_row_index: int | None
    column: str
    kind: HiddenKind


class PlantingError(Exception):
    """The sheet has no cell left that can take this mistake."""


@dataclass(frozen=True)
class CellMutation:
    name: str
    code: ExpectedCode
    column: str
    new_value: Callable[[str], str]  # takes the valid value it replaces


def _mutations(
    code: ExpectedCode, column: str, **named: Callable[[str], str]
) -> list[CellMutation]:
    return [CellMutation(name, code, column, change) for name, change in named.items()]


def _day_first(value: str) -> str:
    year, month, day = value.split("-")
    return f"{day}/{month}/{year}"


CELL_MUTATIONS: tuple[CellMutation, ...] = (
    *(
        mutation
        for column in REQUIRED_COLUMNS
        for mutation in _mutations(
            ExpectedCode.MISSING_VALUE,
            column,
            empty_cell=lambda value: "",
            whitespace_only=lambda value: "   ",
        )
    ),
    # --- INVALID_VALUE: wrong pattern, not an allowed value, disallowed character
    *_mutations(
        ExpectedCode.INVALID_VALUE,
        "sample_id",
        sample_id_too_short=lambda value: "S-" + value[-2:],
        sample_id_too_long=lambda value: "S-0" + value[2:],
        sample_id_lower_case=str.lower,
        sample_id_without_hyphen=lambda value: value.replace("-", ""),
    ),
    *_mutations(
        ExpectedCode.INVALID_VALUE,
        "organism",
        organism_typo=lambda value: value[:-1],
        organism_common_name=lambda value: "human" if value == "Homo sapiens" else "mouse",
        organism_wrong_case=str.lower,
    ),
    *_mutations(
        ExpectedCode.INVALID_VALUE,
        "reference_genome",
        reference_other_naming=lambda value: "hg38" if value == "GRCh38" else "mm39",
        reference_wrong_case=str.lower,
    ),
    *_mutations(
        ExpectedCode.INVALID_VALUE,
        "sample_type",
        sample_type_not_listed=lambda value: "plasma",
        sample_type_wrong_case=str.capitalize,
    ),
    *_mutations(
        ExpectedCode.INVALID_VALUE,
        "assay",
        assay_not_listed=lambda value: "RNA-seq",
        assay_wrong_case=str.swapcase,
    ),
    *_mutations(
        ExpectedCode.INVALID_VALUE,
        "variant_file",
        variant_file_wrong_extension=lambda value: value.split(".")[0] + ".bam",
        variant_file_with_folder=lambda value: "data/" + value,
        variant_file_with_backslash=lambda value: "run\\" + value,
        variant_file_with_tab=lambda value: value.replace("-", "\t", 1),
    ),
    *_mutations(
        ExpectedCode.INVALID_VALUE,
        LABEL_COLUMN,
        label_with_space_and_hash=lambda value: f"{value or 'ctrl'} #2",
        label_too_long=lambda value: (value or "ctrl").ljust(65, "x"),
    ),
    # --- INVALID_TYPE: not a number, not a real date written as YYYY-MM-DD
    *_mutations(
        ExpectedCode.INVALID_TYPE,
        "dna_conc_ng_per_ul",
        concentration_text=lambda value: "abc",
        concentration_decimal_comma=lambda value: value.split(".")[0] + ",5",
        concentration_with_unit=lambda value: value + " ng/ul",
        concentration_not_available=lambda value: "n/a",
    ),
    *_mutations(
        ExpectedCode.INVALID_TYPE,
        "collection_date",
        date_impossible_month=lambda value: value[:4] + "-13-" + value[8:],
        date_impossible_day=lambda value: value[:4] + "-02-30",
        date_day_first=_day_first,
        date_written_out=lambda value: "September " + value[:4],
    ),
    # --- OUT_OF_RANGE: outside 0.5 to 500, or later than the validation date
    *_mutations(
        ExpectedCode.OUT_OF_RANGE,
        "dna_conc_ng_per_ul",
        concentration_just_below=lambda value: "0.49",
        concentration_zero=lambda value: "0",
        concentration_negative=lambda value: "-" + value,
        concentration_just_above=lambda value: "500.1",
        concentration_far_above=lambda value: "5000",
    ),
    *_mutations(
        ExpectedCode.OUT_OF_RANGE,
        "collection_date",
        date_year_in_2090s=lambda value: "209" + value[3:],
        date_end_of_century=lambda value: "2099-12-31",
    ),
)


class SheetPlanter:
    """Plants mistakes into one sheet.

    `usage` is shared by the whole batch: the least used mutation is picked first, so every
    variant appears and none dominates.
    """

    def __init__(self, sheet: Sheet, rng: random.Random, usage: Counter[str]) -> None:
        self._sheet = sheet
        self._rng = rng
        self._usage = usage
        self._changed: set[tuple[int, str]] = set()
        self._protected: set[tuple[int, str]] = set()  # must stay valid for another mistake
        self._per_row: Counter[int] = Counter()

    # -------------------------------------------------------------- rule set v1 mistakes

    def plant(self, code: ExpectedCode) -> Planted:
        if code is ExpectedCode.DUPLICATE_SAMPLE_ID:
            return self._plant_duplicate_id()
        if code is ExpectedCode.INCONSISTENT_REFERENCE:
            return self._plant_wrong_reference()
        return self._plant_cell(code)

    def _plant_cell(self, code: ExpectedCode) -> Planted:
        candidates = [
            (mutation, rows)
            for mutation in CELL_MUTATIONS
            if mutation.code is code and (rows := self._free_rows(mutation.column))
        ]
        if not candidates:
            raise PlantingError(f"no free cell for {code}")
        fewest = min(self._usage[mutation.name] for mutation, _ in candidates)
        mutation, rows = self._rng.choice(
            [item for item in candidates if self._usage[item[0].name] == fewest]
        )
        index = self._rng.choice(rows)
        row = self._sheet.rows[index]
        self._change(index, mutation.column, mutation.new_value(row[mutation.column]))
        self._usage[mutation.name] += 1
        return Planted(index, mutation.column, code, mutation.name)

    def _plant_duplicate_id(self) -> Planted:
        source, target = self._pick_pair("sample_id")
        value = self._sheet.rows[source]["sample_id"]
        exact, padded = "duplicate_exact_copy", "duplicate_with_spaces"
        name = exact if self._usage[exact] <= self._usage[padded] else padded
        self._change(target, "sample_id", value if name == exact else f" {value} ")
        self._protected.add((source, "sample_id"))
        self._usage[name] += 1
        return Planted(target, "sample_id", ExpectedCode.DUPLICATE_SAMPLE_ID, name)

    def _plant_wrong_reference(self) -> Planted:
        organism_rows = self._free_rows("organism")
        rows = [i for i in self._free_rows("reference_genome") if i in organism_rows]
        if not rows:
            raise PlantingError("no row left for a wrong reference genome")
        index = self._rng.choice(rows)
        correct = self._sheet.rows[index]["reference_genome"]
        wrong = next(genome for genome in REFERENCE_FOR.values() if genome != correct)
        self._change(index, "reference_genome", wrong)
        self._protected.add((index, "organism"))
        # The spec does not name a column for this code; the Phase 1 fixtures README does.
        return Planted(
            index, "reference_genome", ExpectedCode.INCONSISTENT_REFERENCE, "wrong_genome"
        )

    # -------------------------------------------------------------- uncatchable mistakes

    def plant_hidden(self, kind: HiddenKind) -> Hidden:
        match kind:
            case HiddenKind.DUPLICATE_VARIANT_FILE:
                return self._plant_copy(kind, "variant_file")
            case HiddenKind.DUPLICATE_CLIENT_SAMPLE_LABEL:
                return self._plant_copy(kind, LABEL_COLUMN)
            case HiddenKind.IMPLAUSIBLE_COLLECTION_YEAR:
                rows = self._free_rows("collection_date")
                if not rows:
                    raise PlantingError("no free collection date")
                index = self._rng.choice(rows)
                value = self._sheet.rows[index]["collection_date"]
                self._change(index, "collection_date", "19" + value[2:])  # a century out
                return Hidden(index, None, "collection_date", kind)

    def _plant_copy(self, kind: HiddenKind, column: str) -> Hidden:
        source, target = self._pick_pair(column)
        self._change(target, column, self._sheet.rows[source][column])
        self._protected.add((source, column))
        return Hidden(target, source, column, kind)

    # -------------------------------------------------------------- bookkeeping

    def _is_free(self, index: int, column: str) -> bool:
        return (index, column) not in self._changed and (index, column) not in self._protected

    def _free_rows(self, column: str) -> list[int]:
        if column not in self._sheet.columns:
            return []
        return [
            index
            for index in range(len(self._sheet.rows))
            if self._is_free(index, column) and self._per_row[index] < MAX_PLANTED_PER_ROW
        ]

    def _pick_pair(self, column: str) -> tuple[int, int]:
        """An earlier row to copy from and a later row to overwrite, both holding a value."""
        targets = [i for i in self._free_rows(column) if self._sheet.rows[i][column]]
        pairs = [
            (source, target)
            for target in targets
            for source in range(target)
            if (source, column) not in self._changed and self._sheet.rows[source][column]
        ]
        if not pairs:
            raise PlantingError(f"no pair of rows to duplicate {column}")
        return self._rng.choice(pairs)

    def _change(self, index: int, column: str, value: str) -> None:
        self._sheet.rows[index][column] = value
        self._changed.add((index, column))
        self._per_row[index] += 1
