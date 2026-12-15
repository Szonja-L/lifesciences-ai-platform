"""Rule `validate_samples`: does the sample table describe exactly the samples in the VCF?

The table has the layout of the 1000 Genomes pedigree file. A sample in only one of the
two is an error, as are repeated IDs and missing values. A parent that the table names
but does not list is only counted: the published 3202-sample table has such parents.
"""

import argparse
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pipeline_io import PipelineError, sha256_of, vcf_lines, write_report

COLUMNS = ["FamilyID", "SampleID", "FatherID", "MotherID", "Sex", "Population", "Superpopulation"]
SEX_CODES = ("0", "1", "2")  # PED convention: 0 unknown, 1 male, 2 female
NO_PARENT = "0"
NAMES_SHOWN = 10


@dataclass(frozen=True)
class Sample:
    family: str
    sample: str
    father: str
    mother: str
    sex: str
    population: str
    superpopulation: str


def read_sample_table(path: Path) -> list[Sample]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as error:
        raise PipelineError(f"cannot read the sample table {path}: {error}") from error
    if not lines or lines[0].split() != COLUMNS:
        raise PipelineError(f"the sample table must start with the columns {' '.join(COLUMNS)}")
    samples: list[Sample] = []
    seen: set[str] = set()
    for number, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue
        fields = line.split()
        if len(fields) != len(COLUMNS):
            raise PipelineError(
                f"sample table line {number} has {len(fields)} values, expected "
                f"{len(COLUMNS)}: a value is missing or contains a space"
            )
        sample = Sample(*fields)
        if sample.sex not in SEX_CODES:
            raise PipelineError(f"sample table line {number}: Sex {sample.sex!r} is not 0, 1 or 2")
        if sample.sample in seen:
            raise PipelineError(f"sample table lists {sample.sample} more than once")
        seen.add(sample.sample)
        samples.append(sample)
    if not samples:
        raise PipelineError("the sample table has no samples")
    return samples


def read_vcf_samples(path: Path) -> list[str]:
    for line in vcf_lines(path):
        if line.startswith("#CHROM\t"):
            names = line.rstrip("\r\n").split("\t")[9:]
            if not names or len(set(names)) != len(names):
                raise PipelineError("the VCF needs unique sample columns")
            return names
        if not line.startswith("#"):
            break
    raise PipelineError(f"{path} has no #CHROM line")


def _listed(names: Sequence[str]) -> str:
    more = f" and {len(names) - NAMES_SHOWN} more" if len(names) > NAMES_SHOWN else ""
    return ", ".join(names[:NAMES_SHOWN]) + more


def validate_samples(vcf: Path, table: Path) -> dict[str, object]:
    names = read_vcf_samples(vcf)
    samples = read_sample_table(table)
    listed = {sample.sample for sample in samples}
    problems = []
    if without_row := sorted(set(names) - listed):
        problems.append(f"in the VCF but not in the table: {_listed(without_row)}")
    if without_column := sorted(listed - set(names)):
        problems.append(f"in the table but not in the VCF: {_listed(without_column)}")
    if problems:
        raise PipelineError("the sample table does not match the VCF\n  " + "\n  ".join(problems))
    parents = [parent for s in samples for parent in (s.father, s.mother) if parent != NO_PARENT]
    return {
        "check": "samples",
        "table_sha256": sha256_of(table),
        "sample_count": len(samples),
        "sex_counts": dict(sorted(Counter(s.sex for s in samples).items())),
        "superpopulation_counts": dict(sorted(Counter(s.superpopulation for s in samples).items())),
        "parent_references_not_in_table": sum(parent not in listed for parent in parents),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the sample table against the VCF.")
    parser.add_argument("--vcf", type=Path, required=True)
    parser.add_argument("--samples", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    arguments = parser.parse_args(argv)
    try:
        write_report(arguments.report, validate_samples(arguments.vcf, arguments.samples))
    except (PipelineError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
