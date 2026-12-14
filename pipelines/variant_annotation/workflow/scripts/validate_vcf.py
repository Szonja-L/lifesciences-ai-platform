"""Rule `validate_vcf`: is the input a VCF that the later rules can rely on?

First the checks below, which report line numbers, then a full parse by bcftools. Some
checks are stricter than the VCF specification because the pipeline depends on them:
one ALT allele per row (a variant is CHROM, POS, REF, ALT), `INFO/SVTYPE` on every
symbolic ALT (filtering finds structural variants by it), records on the configured
contig and inside the configured region (docs/decisions/0019).
"""

import argparse
import math
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pipeline_io import (
    PipelineError,
    Runner,
    run_command,
    sha256_of,
    vcf_lines,
    write_report,
)
from variant_config import ConfigError, Region, load_config

FIXED_COLUMNS = ["#CHROM", "POS", "ID", "REF", "ALT", "QUAL", "FILTER", "INFO", "FORMAT"]
# Reading stops here: one broken column usually breaks every line the same way.
MAX_PROBLEMS = 20

_FILEFORMAT = re.compile(r"##fileformat=VCFv4\.\d")
_DECLARATION = re.compile(r"##(INFO|FORMAT|FILTER|contig)=<ID=([^,>]+)(.*)>")
_LENGTH = re.compile(r",length=(\d+)(?:,|$)")
_BASES = re.compile(r"[ACGTNacgtn]+")
_ALT = re.compile(r"[ACGTNacgtn]+|\*|<[^<>,\s]+>")
_GENOTYPE = re.compile(r"(?:\.|[01])(?:[|/](?:\.|[01]))*")


class InvalidVcf(PipelineError):
    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = list(problems)
        super().__init__("the VCF is invalid:\n" + "\n".join(f"  {p}" for p in self.problems))


@dataclass
class Header:
    fileformat: str = ""
    declared: dict[str, set[str]] = field(
        default_factory=lambda: {"INFO": set(), "FORMAT": set(), "FILTER": {"PASS"}}
    )
    contig_lengths: dict[str, int | None] = field(default_factory=dict)
    columns: list[str] = field(default_factory=list)

    @property
    def samples(self) -> list[str]:
        return self.columns[len(FIXED_COLUMNS) :]

    def add(self, line: str) -> None:
        match = _DECLARATION.fullmatch(line)
        if match is None:
            return
        kind, identifier, rest = match.groups()
        if kind == "contig":
            length = _LENGTH.search(rest)
            self.contig_lengths[identifier] = int(length.group(1)) if length else None
        else:
            self.declared[kind].add(identifier)


@dataclass(frozen=True)
class VcfFacts:
    fileformat: str
    sample_count: int
    record_count: int
    structural_count: int


def _header_problems(header: Header, region: Region) -> list[str]:
    columns = header.columns
    if columns[: len(FIXED_COLUMNS)] != FIXED_COLUMNS or not header.samples:
        return [
            f"the #CHROM line must hold {' '.join(FIXED_COLUMNS)} and at least one sample, "
            "separated by tabs"
        ]
    problems = []
    if "" in header.samples or len(set(header.samples)) != len(header.samples):
        problems.append("sample names in the #CHROM line must be non-empty and unique")
    if region.contig not in header.contig_lengths:
        problems.append(f"the header does not declare contig {region.contig}")
    elif header.contig_lengths[region.contig] != region.contig_length:
        problems.append(
            f"contig {region.contig} has length {header.contig_lengths[region.contig]} in the "
            f"header, but the config expects {region.contig_length} (wrong genome build?)"
        )
    return problems


class _Records:
    """Checks data lines one at a time and keeps what spans several of them."""

    def __init__(self, header: Header, region: Region) -> None:
        self.header = header
        self.region = region
        self.count = 0
        self.structural = 0
        self._position = 0
        self._alleles: set[tuple[str, str]] = set()  # REF and ALT seen at this position
        self._good_genotypes: set[str] = set()  # GT-only files repeat a handful of values

    def check(self, line: str) -> list[str]:
        self.count += 1
        fields = line.split("\t")
        if len(fields) != len(self.header.columns):
            return [f"has {len(fields)} columns, expected {len(self.header.columns)}"]
        chrom, pos, _, ref, alt, qual, filters, info, form = fields[: len(FIXED_COLUMNS)]
        problems = []
        if chrom != self.region.contig:
            problems.append(f"contig {chrom!r} is not the configured {self.region.contig}")
        problems += self._position_problems(pos, ref, alt)
        if not _BASES.fullmatch(ref):
            problems.append(f"REF {ref!r} is not a sequence of A, C, G, T or N")
        if "," in alt:
            problems.append("has several ALT alleles; split them first (bcftools norm -m-)")
        elif not _ALT.fullmatch(alt):
            problems.append(f"ALT {alt!r} is not bases, '*' or a symbolic allele such as <DEL>")
        if not _is_quality(qual):
            problems.append(f"QUAL {qual!r} is not '.' or a non-negative number")
        if filters != ".":
            problems += self._undeclared("FILTER", filters.split(";"))
        keys = [] if info == "." else [item.partition("=")[0] for item in info.split(";")]
        problems += self._undeclared("INFO", keys)
        structural = "SVTYPE" in keys
        self.structural += structural
        if alt.startswith("<") and not structural:
            problems.append(f"symbolic ALT {alt} has no INFO/SVTYPE")
        problems += self._genotype_problems(form.split(":"), fields[len(FIXED_COLUMNS) :])
        return problems

    def _position_problems(self, pos: str, ref: str, alt: str) -> list[str]:
        if not (pos.isascii() and pos.isdigit()):
            return [f"POS {pos!r} is not a positive whole number"]
        position = int(pos)
        if not self.region.start <= position <= self.region.end:
            return [f"POS {position} lies outside the configured region {self.region.locus}"]
        if position < self._position:
            return [f"POS {position} comes after {self._position}: records are not sorted"]
        if position > self._position:
            self._position = position
            self._alleles = set()
        if (ref, alt) in self._alleles:
            return [f"repeats the variant {position} {ref}>{alt}"]
        self._alleles.add((ref, alt))
        return []

    def _undeclared(self, kind: str, names: Sequence[str]) -> list[str]:
        return [
            f"{kind} {name!r} is not declared in the header"
            for name in names
            if name not in self.header.declared[kind]
        ]

    def _genotype_problems(self, keys: Sequence[str], values: Sequence[str]) -> list[str]:
        if keys[0] != "GT":
            return ["FORMAT must start with GT"]
        problems = self._undeclared("FORMAT", keys)
        for value in set(values) - self._good_genotypes:
            parts = value.split(":")
            if len(parts) > len(keys) or not _GENOTYPE.fullmatch(parts[0]):
                sample = self.header.samples[values.index(value)]
                problems.append(f"sample {sample} has the unusable genotype {value!r}")
            elif len(keys) == 1:
                self._good_genotypes.add(value)
        return problems


def _is_quality(text: str) -> bool:
    if text == ".":
        return True
    try:
        value = float(text)
    except ValueError:
        return False
    return math.isfinite(value) and value >= 0


def check_vcf(path: Path, region: Region) -> VcfFacts:
    """Read the whole file. Raises `InvalidVcf` with line numbers, or `PipelineError`."""
    header = Header()
    records: _Records | None = None
    problems: list[str] = []
    for number, raw in enumerate(vcf_lines(path), start=1):
        if not raw.endswith("\n"):
            problems.append(f"line {number}: no line ending; the file looks cut off")
        line = raw.rstrip("\r\n")
        if number == 1:
            if not _FILEFORMAT.fullmatch(line):
                raise InvalidVcf(["line 1: expected ##fileformat=VCFv4.x"])
            header.fileformat = line.partition("=")[2]
        elif records is None:
            if line.startswith("##"):
                header.add(line)
            elif line.startswith("#CHROM"):
                header.columns = line.split("\t")
                found = _header_problems(header, region)
                if found:
                    raise InvalidVcf([f"line {number}: {problem}" for problem in found])
                records = _Records(header, region)
            else:
                raise InvalidVcf([f"line {number}: data before the #CHROM line"])
        else:
            problems += [f"line {number}: {problem}" for problem in records.check(line)]
        if len(problems) >= MAX_PROBLEMS:
            problems = [*problems[:MAX_PROBLEMS], "stopped here; there may be more"]
            break
    if records is None:
        problems.append("the file has no #CHROM line" if header.fileformat else "the file is empty")
    elif records.count == 0:
        problems.append("the file has no records")
    if problems or records is None:
        raise InvalidVcf(problems)
    return VcfFacts(header.fileformat, len(header.samples), records.count, records.structural)


def validate_vcf(path: Path, region: Region, run: Runner) -> dict[str, object]:
    facts = check_vcf(path, region)
    # A second, independent parser: it checks values against the types in the header.
    run(["bcftools", "view", "--output-type", "u", "--output", os.devnull, str(path)])
    return {
        "check": "vcf",
        "input_sha256": sha256_of(path),
        "fileformat": facts.fileformat,
        "contig": region.contig,
        "contig_length": region.contig_length,
        "sample_count": facts.sample_count,
        "record_count": facts.record_count,
        "structural_record_count": facts.structural_count,
        "bcftools_parse": "passed",
    }


def main(argv: Sequence[str] | None = None, *, run: Runner = run_command) -> int:
    parser = argparse.ArgumentParser(description="Validate the input VCF.")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--vcf", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    arguments = parser.parse_args(argv)
    try:
        config = load_config(arguments.config)
        write_report(arguments.report, validate_vcf(arguments.vcf, config.region, run))
    except (ConfigError, PipelineError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
