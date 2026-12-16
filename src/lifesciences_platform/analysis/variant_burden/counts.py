"""Three per-sample burden counts from the pipeline's annotated VCF (ADR 0027).

All three count records of the filtered region (SNVs and indels, `config_version` 3.0.0;
structural variants set aside by the 3.3 filters) where the sample's genotype carries the
record's non-reference allele. Every record in the region has exactly one ALT allele, so
each `BCSQ` entry refers to that allele; a multi-allelic record with `BCSQ` is an error,
not a guess.

- `protein_altering_sites` (primary): at least one `BCSQ` entry has a term in
  PROTEIN_ALTERING_TERMS.
- `annotated_sites` (broader, defined in advance): at least one `BCSQ` entry at all.
- `nonref_sites`: every record, annotated or not. It is cross-checked for each sample
  against the PSC lines of `bcftools stats --samples -`, where it equals
  nNonRefHom + nHets + nIndels (PSC's hom and het columns count SNPs only).

All definitions were fixed before any count of the first two existed.
"""

import csv
import gzip
import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from lifesciences_platform.analysis.variant_burden.samples import AnalysisInputError, Sample

# bcftools csq terms. Excluded on purpose: synonymous, stop_retained, start_retained,
# splice_*, UTR, intron, non_coding and NMD_transcript.
PROTEIN_ALTERING_TERMS = frozenset(
    {
        "missense",
        "stop_gained",
        "stop_lost",
        "start_lost",
        "frameshift",
        "inframe_insertion",
        "inframe_deletion",
        "inframe_altering",
    }
)
OUTCOMES = ("protein_altering_sites", "annotated_sites", "nonref_sites")
COUNTS_HEADER = (
    "sample_id",
    "family_id",
    "population",
    "superpopulation",
    "snv_nonref_hom",
    "snv_het",
    "indel",
    "nonref_sites",
    "annotated_sites",
    "protein_altering_sites",
)
# Genotypes with no non-reference allele, checked first because they are most common.
_NO_ALT = frozenset({"0|0", "0/0", "0", ".", "./.", ".|.", "0|.", ".|0", "0/.", "./0"})


@dataclass(frozen=True)
class PscCounts:
    snv_nonref_hom: int
    snv_het: int
    indel: int

    @property
    def nonref_sites(self) -> int:
        return self.snv_nonref_hom + self.snv_het + self.indel


@dataclass(frozen=True)
class SampleCounts:
    nonref_sites: int
    annotated_sites: int
    protein_altering_sites: int


@dataclass(frozen=True)
class CountRow:
    sample: Sample
    psc: PscCounts
    counts: SampleCounts

    def outcome(self, name: str) -> int:
        if name not in OUTCOMES:
            raise KeyError(name)
        value: int = getattr(self.counts, name)
        return value


def parse_psc(lines: Iterable[str]) -> dict[str, PscCounts]:
    """Per-sample counts from the PSC lines of `bcftools stats --samples -`."""
    result: dict[str, PscCounts] = {}
    for line in lines:
        if not line.startswith("PSC\t"):
            continue
        fields = line.rstrip("\n").split("\t")
        if len(fields) < 9:
            raise AnalysisInputError(f"PSC line with {len(fields)} fields")
        sample = fields[2]
        if sample in result:
            raise AnalysisInputError(f"PSC: duplicate sample {sample}")
        try:
            result[sample] = PscCounts(
                snv_nonref_hom=int(fields[4]), snv_het=int(fields[5]), indel=int(fields[8])
            )
        except ValueError as error:
            raise AnalysisInputError(f"PSC: non-integer count for {sample}") from error
    if not result:
        raise AnalysisInputError("no PSC lines: was bcftools stats run with --samples -?")
    return result


def has_alt(genotype: str) -> bool:
    """True when the GT value (first FORMAT field) carries a non-reference allele."""
    gt = genotype.split(":", 1)[0]
    if gt in _NO_ALT:
        return False
    return any(allele not in ("0", ".") for allele in gt.replace("|", "/").split("/"))


def consequence_terms(info: str) -> set[str] | None:
    """The csq terms of a record's INFO column; None when it has no BCSQ.

    Compound terms ("missense&inframe_altering") are split on "&"; a leading "*" (a
    consequence downstream of a stop) is removed. An "@<pos>" entry exists only in
    haplotype mode, which this pipeline does not use, so it is an error.
    """
    for item in info.split(";"):
        if not item.startswith("BCSQ="):
            continue
        terms: set[str] = set()
        for entry in item.removeprefix("BCSQ=").split(","):
            if entry.startswith("@"):
                raise AnalysisInputError("haplotype-mode BCSQ reference ('@') found")
            consequence = entry.split("|", 1)[0]
            terms.update(term.lstrip("*") for term in consequence.split("&") if term)
        if not terms:
            raise AnalysisInputError("empty BCSQ value")
        return terms
    return None


def count_genotypes(lines: Iterable[str]) -> dict[str, SampleCounts]:
    """The three counts per sample, from annotated (or plain) VCF text lines."""
    samples: list[str] | None = None
    nonref: list[int] = []
    annotated: list[int] = []
    altering: list[int] = []
    for line in lines:
        if line.startswith("##"):
            continue
        fields = line.rstrip("\n").split("\t")
        if line.startswith("#CHROM"):
            samples = fields[9:]
            nonref, annotated, altering = ([0] * len(samples) for _ in range(3))
            continue
        if samples is None:
            raise AnalysisInputError("VCF record before the #CHROM header line")
        if len(fields) != 9 + len(samples):
            raise AnalysisInputError(f"VCF record at {fields[:2]} has {len(fields)} fields")
        if not fields[8].startswith("GT"):
            raise AnalysisInputError(f"VCF record at {fields[:2]}: GT is not the first field")
        if "SVTYPE=" in fields[7]:
            raise AnalysisInputError("structural variant in the filtered VCF")
        terms = consequence_terms(fields[7])
        if terms is not None and "," in fields[4]:
            raise AnalysisInputError(
                f"multi-allelic record with BCSQ at {fields[:2]}: allele matching not supported"
            )
        is_annotated = terms is not None
        is_altering = bool(terms and terms & PROTEIN_ALTERING_TERMS)
        for index, value in enumerate(fields[9:]):
            if value not in _NO_ALT and has_alt(value):
                nonref[index] += 1
                if is_annotated:
                    annotated[index] += 1
                if is_altering:
                    altering[index] += 1
    if samples is None:
        raise AnalysisInputError("VCF has no #CHROM header line")
    return {
        sample: SampleCounts(nonref[i], annotated[i], altering[i])
        for i, sample in enumerate(samples)
    }


def read_vcf_counts(path: Path) -> tuple[dict[str, SampleCounts], str]:
    """Counts and the SHA-256 of the decompressed VCF text."""
    if not path.is_file():
        raise AnalysisInputError(f"VCF not found: {path}")
    digest = hashlib.sha256()

    def lines() -> Iterable[str]:
        with gzip.open(path, "rb") as handle:
            for raw in handle:
                digest.update(raw)
                yield raw.decode("utf-8")

    counts = count_genotypes(lines())
    return counts, digest.hexdigest()


def build_rows(
    samples: Sequence[Sample], psc: dict[str, PscCounts], counts: dict[str, SampleCounts]
) -> list[CountRow]:
    """Join metadata and counts; every sample must appear in all three, PSC must agree."""
    ids = {s.sample_id for s in samples}
    for name, found in (("PSC", set(psc)), ("VCF", set(counts))):
        if found != ids:
            raise AnalysisInputError(
                f"{name} samples differ from the sample table: "
                f"missing {sorted(ids - found)[:5]}, extra {sorted(found - ids)[:5]}"
            )
    disagree = sorted(
        s.sample_id
        for s in samples
        if psc[s.sample_id].nonref_sites != counts[s.sample_id].nonref_sites
    )
    if disagree:
        raise AnalysisInputError(
            f"PSC and genotype counts disagree for {len(disagree)} samples, e.g. {disagree[:5]}"
        )
    return [
        CountRow(sample=s, psc=psc[s.sample_id], counts=counts[s.sample_id])
        for s in sorted(samples, key=_sample_id)
    ]


def _sample_id(sample: Sample) -> str:
    return sample.sample_id


def write_counts(path: Path, rows: Sequence[CountRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(COUNTS_HEADER)
        for row in rows:
            s, p, c = row.sample, row.psc, row.counts
            writer.writerow(
                (
                    s.sample_id,
                    s.family_id,
                    s.population,
                    s.superpopulation,
                    p.snv_nonref_hom,
                    p.snv_het,
                    p.indel,
                    c.nonref_sites,
                    c.annotated_sites,
                    c.protein_altering_sites,
                )
            )


def read_counts(path: Path) -> list[CountRow]:
    if not path.is_file():
        raise AnalysisInputError(f"counts file not found: {path}")
    rows: list[CountRow] = []
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        if tuple(next(reader, ())) != COUNTS_HEADER:
            raise AnalysisInputError(f"{path}: unexpected header")
        for line in reader:
            if len(line) != len(COUNTS_HEADER):
                raise AnalysisInputError(f"{path}: malformed row {line}")
            try:
                numbers = [int(value) for value in line[4:]]
            except ValueError as error:
                raise AnalysisInputError(f"{path}: non-integer count in {line[0]}") from error
            psc = PscCounts(*numbers[:3])
            counts = SampleCounts(*numbers[3:])
            if psc.nonref_sites != counts.nonref_sites:
                raise AnalysisInputError(f"{path}: {line[0]} total does not add up")
            if not counts.protein_altering_sites <= counts.annotated_sites <= counts.nonref_sites:
                raise AnalysisInputError(f"{path}: {line[0]} counts are not nested")
            rows.append(CountRow(Sample(line[0], line[1], line[2], line[3]), psc, counts))
    if not rows:
        raise AnalysisInputError(f"{path}: no rows")
    return rows


def sha256_file(path: Path) -> str:
    """SHA-256 of a text file with line endings read as LF (same on Windows and Linux)."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
