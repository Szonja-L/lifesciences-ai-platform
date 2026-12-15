"""Rule `annotate_variants`: predict consequences with `bcftools csq` (docs/decisions/0022).

Each record gets an `INFO/BCSQ` value per affected transcript of the Ensembl gene models:
`consequence|gene|transcript|biotype|strand|amino_acid_change|dna_change`. Records that
touch no transcript get none. csq stops when a REF allele differs from the reference
sequence where it needs that sequence, so a wrong build or a damaged input fails loudly.

The report counts records per consequence term and per gene. These are predictions from
gene models, for research and education: not clinical interpretations of any variant.
"""

import argparse
import gzip
import hashlib
import os
import shutil
import sys
import tempfile
import zlib
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path

from pipeline_io import (
    PipelineError,
    Runner,
    count_records,
    run_command,
    sha256_of,
    vcf_lines,
    write_report,
)
from variant_config import ConfigError, PipelineConfig, load_config

TAG = "BCSQ"
NOTE = (
    "Research and educational use only. Consequences are predicted from gene models; "
    "they are not clinical interpretations."
)


def _decompressed_reference(fasta: Path, work: Path) -> Path:
    """A plain copy of the FASTA in `work`, where csq may write its `.fai` index.

    Ensembl publishes gzip, not bgzip, and htslib can only index plain or bgzip files.
    """
    target = work / "reference.fa"
    try:
        opener = gzip.open if fasta.name.endswith(".gz") else open
        with opener(fasta, "rb") as source, target.open("wb") as destination:
            shutil.copyfileobj(source, destination, 1 << 20)
    except (OSError, EOFError, zlib.error) as error:
        raise PipelineError(f"cannot read the reference FASTA {fasta}: {error}") from error
    return target


def csq_command(vcf: Path, fasta: Path, gff: Path, output: Path) -> list[str]:
    return [
        "bcftools",
        "csq",
        "--fasta-ref",
        str(fasta),
        "--gff-annot",
        str(gff),
        # One record at a time and no genotypes: the model Ensembl VEP uses, so task 3.7
        # compares like with like. Phased haplotype-aware calling is a later option.
        "--local-csq",
        "--samples",
        "-",
        # The VCF says "chr22", Ensembl says "22": strip "chr" on the VCF side only.
        "--unify-chr-names",
        "chr,-,-",
        "--no-version",  # no command line (with paths) in the header
        "--output-type",
        "z",
        "--output",
        str(output),
        str(vcf),
    ]


def consequences(info: str) -> list[list[str]]:
    """The BCSQ entries of one INFO column, each split into its fields."""
    for item in info.split(";"):
        if item.startswith(f"{TAG}="):
            entries = item.removeprefix(f"{TAG}=").split(",")
            # "@<pos>" points to a consequence on another record (haplotype mode only);
            # a leading "*" marks one that is not on the haplotype being shown.
            return [e.lstrip("*").split("|") for e in entries if e and not e.startswith("@")]
    return []


def summarise(lines: Iterable[str]) -> dict[str, object]:
    records = with_consequence = 0
    terms: Counter[str] = Counter()
    genes: Counter[str] = Counter()
    for line in lines:
        if line.startswith("#"):
            continue
        records += 1
        fields = line.rstrip("\n").split("\t")
        if len(fields) < 8:
            raise PipelineError(f"annotated record {records} has fewer than 8 columns")
        entries = consequences(fields[7])
        if not entries:
            continue
        with_consequence += 1
        terms.update({term for entry in entries for term in entry[0].split("&") if term})
        genes.update({entry[1] for entry in entries if len(entry) > 1 and entry[1]})
    return {
        "records": records,
        "records_with_consequence": with_consequence,
        "records_without_consequence": records - with_consequence,
        # Records per term or gene; a record counts once per term, however many transcripts.
        "records_per_consequence": dict(sorted(terms.items(), key=lambda kv: (-kv[1], kv[0]))),
        "records_per_gene": dict(sorted(genes.items())),
    }


def _content_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    for line in vcf_lines(path):
        digest.update(line.encode("utf-8"))
    return digest.hexdigest()


def annotate_variants(
    config: PipelineConfig,
    *,
    vcf: Path,
    fasta: Path,
    gff: Path,
    annotated: Path,
    report: Path,
    run: Runner,
) -> dict[str, object]:
    for path in (vcf, fasta, gff):
        if not path.is_file():
            raise PipelineError(f"input {path} does not exist")
    input_records = count_records(vcf)
    annotated.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=annotated.parent) as temporary:
        work = Path(temporary)
        reference = _decompressed_reference(fasta, work)
        staged = work / "annotated.vcf.gz"
        run(csq_command(vcf, reference, gff, staged))
        run(["bcftools", "index", "--tbi", str(staged)])
        index = Path(f"{staged}.tbi")
        if not index.is_file():
            raise PipelineError("bcftools did not write an index for the annotated VCF")
        summary = summarise(vcf_lines(staged))
        if summary["records"] != input_records:
            raise PipelineError(
                f"csq wrote {summary['records']} records for {input_records} input records"
            )
        annotation = config.annotation
        result: dict[str, object] = {
            "check": "annotation",
            "config_version": config.config_version,
            "tool": "bcftools csq",
            "mode": "local: one record at a time, genotypes ignored",
            "ensembl_release": annotation.ensembl_release,
            # File names and hashes only: the CI fixture and the full download differ.
            "reference": {
                "fasta": {"file_name": fasta.name, "sha256": sha256_of(fasta)},
                "gff3": {"file_name": gff.name, "sha256": sha256_of(gff)},
            },
            "input_content_sha256": _content_sha256(vcf),
            "input_records": input_records,
            **{key: value for key, value in summary.items() if key != "records"},
            "note": NOTE,
        }
        os.replace(staged, annotated)
        os.replace(index, f"{annotated}.tbi")
    write_report(report, result)
    return result


def main(argv: Sequence[str] | None = None, *, run: Runner = run_command) -> int:
    parser = argparse.ArgumentParser(description="Annotate the filtered VCF with bcftools csq.")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--vcf", type=Path, required=True, help="filtered records, .vcf.gz")
    parser.add_argument("--fasta", type=Path, required=True, help="reference, .fa or .fa.gz")
    parser.add_argument("--gff", type=Path, required=True, help="Ensembl GFF3, plain or .gz")
    parser.add_argument("--annotated", type=Path, required=True, help="output, .vcf.gz")
    parser.add_argument("--report", type=Path, required=True)
    arguments = parser.parse_args(argv)
    try:
        annotate_variants(
            load_config(arguments.config),
            vcf=arguments.vcf,
            fasta=arguments.fasta,
            gff=arguments.gff,
            annotated=arguments.annotated,
            report=arguments.report,
            run=run,
        )
    except (ConfigError, PipelineError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
