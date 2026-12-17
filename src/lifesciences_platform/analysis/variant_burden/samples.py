"""The sample table of the 1000 Genomes high-coverage panel, and the train/test split.

The split reads only sample, family and superpopulation. It is made before any count is
computed, and it holds out whole families, because relatives share variants: a split by
sample would put part of a family's genotypes on each side.
"""

import csv
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

SUPERPOPULATIONS = ("AFR", "AMR", "EAS", "EUR", "SAS")
SAMPLE_TABLE_HEADER = (
    "FamilyID",
    "SampleID",
    "FatherID",
    "MotherID",
    "Sex",
    "Population",
    "Superpopulation",
)
SPLIT_HEADER = ("sample_id", "family_id", "superpopulation", "side")
TRAIN = "train"
TEST = "test"

# Fixed in ADR 0024 before any count was computed.
SPLIT_SEED = 2026
TEST_FRACTION = 0.2


class AnalysisInputError(ValueError):
    """An input file is missing, malformed or inconsistent with another input."""


@dataclass(frozen=True)
class Sample:
    sample_id: str
    family_id: str
    population: str
    superpopulation: str


def parse_sample_table(lines: Iterable[str]) -> list[Sample]:
    """Read the provider's space-separated table. Sex and parents are not kept."""
    rows = [line.split() for line in lines if line.strip()]
    if not rows:
        raise AnalysisInputError("the sample table is empty")
    if tuple(rows[0]) != SAMPLE_TABLE_HEADER:
        raise AnalysisInputError(f"unexpected sample table header: {rows[0]}")
    samples = []
    for number, row in enumerate(rows[1:], start=2):
        if len(row) != len(SAMPLE_TABLE_HEADER):
            raise AnalysisInputError(f"sample table line {number} has {len(row)} fields")
        samples.append(
            Sample(sample_id=row[1], family_id=row[0], population=row[5], superpopulation=row[6])
        )
    check_samples(samples)
    return samples


def read_sample_table(path: Path) -> list[Sample]:
    if not path.is_file():
        raise AnalysisInputError(f"sample table not found: {path}")
    with path.open(encoding="utf-8") as handle:
        return parse_sample_table(handle)


def check_samples(samples: Sequence[Sample]) -> None:
    """Unique sample ids, known superpopulations, one superpopulation per family."""
    seen: set[str] = set()
    family_group: dict[str, str] = {}
    for sample in samples:
        if sample.sample_id in seen:
            raise AnalysisInputError(f"duplicate sample id {sample.sample_id}")
        seen.add(sample.sample_id)
        if sample.superpopulation not in SUPERPOPULATIONS:
            raise AnalysisInputError(
                f"sample {sample.sample_id}: unknown superpopulation {sample.superpopulation!r}"
            )
        group = family_group.setdefault(sample.family_id, sample.superpopulation)
        if group != sample.superpopulation:
            raise AnalysisInputError(
                f"family {sample.family_id} spans {group} and {sample.superpopulation}"
            )


def make_split(
    samples: Sequence[Sample], seed: int = SPLIT_SEED, test_fraction: float = TEST_FRACTION
) -> dict[str, str]:
    """Map sample id to "train" or "test", holding out whole families per superpopulation.

    Within each superpopulation (in a fixed order) the sorted family ids are shuffled with
    one seeded generator and the first round(test_fraction * families) go to test.
    """
    if not 0 < test_fraction < 1:
        raise ValueError("test_fraction must be between 0 and 1")
    check_samples(samples)
    rng = random.Random(seed)
    test_families: set[str] = set()
    for group in SUPERPOPULATIONS:
        families = sorted({s.family_id for s in samples if s.superpopulation == group})
        rng.shuffle(families)
        test_families.update(families[: round(test_fraction * len(families))])
    return {s.sample_id: TEST if s.family_id in test_families else TRAIN for s in samples}


def check_no_overlap(samples: Sequence[Sample], split: dict[str, str]) -> None:
    """Fail if a sample is missing or unknown, or if a family has members on both sides."""
    ids = {s.sample_id for s in samples}
    if set(split) != ids:
        missing = sorted(ids - set(split))[:5]
        extra = sorted(set(split) - ids)[:5]
        raise AnalysisInputError(
            f"split does not match the samples: missing {missing}, extra {extra}"
        )
    bad = sorted(set(split.values()) - {TRAIN, TEST})
    if bad:
        raise AnalysisInputError(f"unknown split side(s): {bad}")
    sides: dict[str, set[str]] = {}
    for sample in samples:
        sides.setdefault(sample.family_id, set()).add(split[sample.sample_id])
    leaking = sorted(family for family, found in sides.items() if len(found) > 1)
    if leaking:
        raise AnalysisInputError(f"families on both sides of the split: {leaking[:5]}")


def write_split(path: Path, samples: Sequence[Sample], split: dict[str, str]) -> None:
    check_no_overlap(samples, split)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(SPLIT_HEADER)
        for s in sorted(samples, key=lambda s: s.sample_id):
            writer.writerow((s.sample_id, s.family_id, s.superpopulation, split[s.sample_id]))


def read_split(path: Path) -> dict[str, tuple[str, str, str]]:
    """Map sample id to (family id, superpopulation, side)."""
    if not path.is_file():
        raise AnalysisInputError(f"split file not found: {path}")
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        if tuple(next(reader, ())) != SPLIT_HEADER:
            raise AnalysisInputError(f"{path}: unexpected header")
        result: dict[str, tuple[str, str, str]] = {}
        for row in reader:
            if len(row) != len(SPLIT_HEADER):
                raise AnalysisInputError(f"{path}: malformed row {row}")
            if row[0] in result:
                raise AnalysisInputError(f"{path}: duplicate sample {row[0]}")
            result[row[0]] = (row[1], row[2], row[3])
    return result
