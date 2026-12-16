"""Command line for the variant burden analysis (task 5.6, ADR 0027).

    python -m lifesciences_platform.analysis.variant_burden split      # 1. from metadata only
    python -m lifesciences_platform.analysis.variant_burden extract    # 2. after the pipeline run
    python -m lifesciences_platform.analysis.variant_burden analyse    # 3. results and tables
    python -m lifesciences_platform.analysis.variant_burden check      # committed files current?

`split` and `extract` read git-ignored files below data/raw/ and pipelines/**/results/
(see docs/evaluation/analysis.md). `analyse` and `check` read only committed files.
"""

import argparse
import gzip
import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from lifesciences_platform.analysis.variant_burden.analysis import analyse
from lifesciences_platform.analysis.variant_burden.counts import (
    PROTEIN_ALTERING_TERMS,
    build_rows,
    parse_psc,
    read_counts,
    read_vcf_counts,
    sha256_file,
    write_counts,
)
from lifesciences_platform.analysis.variant_burden.report import render_tables
from lifesciences_platform.analysis.variant_burden.samples import (
    AnalysisInputError,
    Sample,
    check_no_overlap,
    make_split,
    read_sample_table,
    read_split,
    write_split,
)

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "evaluation/variant_burden/v1"
REGION = "chr22_30000000_30500000"
SAMPLE_TABLE = ROOT / f"data/raw/variants/{REGION}/20130606_g1k_3202_samples_ped_population.txt"
RESULTS = ROOT / f"pipelines/variant_annotation/results/{REGION}"
STATS = RESULTS / "qc/filtered.stats.txt"
FILTERED_VCF = RESULTS / "filtered/filtered.vcf.gz"
FILTER_REPORT = RESULTS / "filtered/filter_report.json"
ANNOTATED_VCF = RESULTS / "annotated/annotated.vcf.gz"
ANNOTATION_REPORT = RESULTS / "annotated/annotation_report.json"

SPLIT = OUT / "split.csv"
COUNTS = OUT / "per_sample_counts.csv"
INPUTS = OUT / "inputs.json"
RESULTS_JSON = OUT / "results.json"
TABLES = OUT / "tables.md"


def dump_json(value: object) -> str:
    return json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n"


def split_from_file(path: Path) -> dict[str, str]:
    return {sample: side for sample, (_, _, side) in read_split(path).items()}


def check_split_matches(samples: Sequence[Sample], path: Path) -> dict[str, str]:
    """The committed split must be what make_split gives for these samples."""
    committed = read_split(path)
    expected = make_split(samples)
    for s in samples:
        family, group, _ = committed.get(s.sample_id, ("", "", ""))
        if (family, group) != (s.family_id, s.superpopulation):
            raise AnalysisInputError(f"split.csv metadata differs for {s.sample_id}")
    split = split_from_file(path)
    if split != expected:
        raise AnalysisInputError("split.csv is not the split make_split gives for these samples")
    check_no_overlap(samples, split)
    return split


def command_split(args: argparse.Namespace) -> int:
    samples = read_sample_table(args.samples)
    if SPLIT.exists() and not args.force:
        check_split_matches(samples, SPLIT)
        print(f"{SPLIT.relative_to(ROOT)} exists and matches; nothing written")
        return 0
    write_split(SPLIT, samples, make_split(samples))
    print(f"wrote {SPLIT.relative_to(ROOT)}")
    return 0


def read_json_file(path: Path, what: str) -> dict[str, Any]:
    if not path.is_file():
        raise AnalysisInputError(f"{what} not found: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise AnalysisInputError(f"{what} is not a JSON object: {path}")
    return value


def gzip_content_sha256(path: Path) -> str:
    if not path.is_file():
        raise AnalysisInputError(f"VCF not found: {path}")
    digest = hashlib.sha256()
    with gzip.open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def command_extract(args: argparse.Namespace) -> int:
    if not SPLIT.exists():
        raise AnalysisInputError("run `split` first: the split is made before any count exists")
    samples = read_sample_table(args.samples)
    check_split_matches(samples, SPLIT)
    if not args.stats.is_file():
        raise AnalysisInputError(f"bcftools stats file not found: {args.stats}")
    filter_report = read_json_file(args.filter_report, "filter report")
    annotation_report = read_json_file(args.annotation_report, "annotation report")
    filtered_sha = gzip_content_sha256(args.filtered_vcf)
    if annotation_report["input_content_sha256"] != filtered_sha:
        raise AnalysisInputError("the annotated VCF was not made from this filtered VCF")
    psc = parse_psc(args.stats.read_text(encoding="utf-8").splitlines())
    counts, annotated_sha = read_vcf_counts(args.vcf)
    rows = build_rows(samples, psc, counts)
    write_counts(COUNTS, rows)
    inputs = {
        "region": REGION,
        "pipeline_config_version": filter_report["config_version"],
        "downloaded_vcf_sha256": filter_report["input_sha256"],
        "filtered_records": filter_report["kept_records"],
        "structural_records_set_aside": filter_report["structural_records_set_aside"],
        "sample_table_sha256": sha256_file(args.samples),
        "filtered_vcf_decompressed_sha256": filtered_sha,
        "filtered_stats_sha256": sha256_file(args.stats),
        "annotation": {
            "tool": annotation_report["tool"],
            "mode": annotation_report["mode"],
            "ensembl_release": annotation_report["ensembl_release"],
            "reference": annotation_report["reference"],
            "records_with_consequence": annotation_report["records_with_consequence"],
            "annotated_vcf_decompressed_sha256": annotated_sha,
            "annotation_report_sha256": sha256_file(args.annotation_report),
        },
        "protein_altering_terms": sorted(PROTEIN_ALTERING_TERMS),
        "split_sha256": sha256_file(SPLIT),
        "per_sample_counts_sha256": sha256_file(COUNTS),
        "check": "nonref_sites from genotypes equals PSC nNonRefHom + nHets + nIndels "
        f"for all {len(rows)} samples",
    }
    INPUTS.write_text(dump_json(inputs), encoding="utf-8", newline="\n")
    print(f"wrote {COUNTS.relative_to(ROOT)} ({len(rows)} samples) and inputs.json")
    return 0


def build_outputs() -> tuple[str, str]:
    rows = read_counts(COUNTS)
    split = check_split_matches([r.sample for r in rows], SPLIT)
    results = analyse(rows, split)
    return dump_json(results), render_tables(results)


def command_analyse(_: argparse.Namespace) -> int:
    results, tables = build_outputs()
    RESULTS_JSON.write_text(results, encoding="utf-8", newline="\n")
    TABLES.write_text(tables, encoding="utf-8", newline="\n")
    print(f"wrote {RESULTS_JSON.relative_to(ROOT)} and {TABLES.relative_to(ROOT)}")
    return 0


def command_check(_: argparse.Namespace) -> int:
    results, tables = build_outputs()
    stale = [
        path.relative_to(ROOT).as_posix()
        for path, text in ((RESULTS_JSON, results), (TABLES, tables))
        if not path.is_file() or path.read_text(encoding="utf-8").replace("\r\n", "\n") != text
    ]
    inputs = json.loads(INPUTS.read_text(encoding="utf-8"))
    for key, path in (("split_sha256", SPLIT), ("per_sample_counts_sha256", COUNTS)):
        if inputs[key] != sha256_file(path):
            stale.append(f"{path.relative_to(ROOT).as_posix()} (hash differs from inputs.json)")
    if stale:
        print("out of date: " + ", ".join(stale), file=sys.stderr)
        return 1
    print("up to date")
    return 0


def parser() -> argparse.ArgumentParser:
    main = argparse.ArgumentParser(prog="python -m lifesciences_platform.analysis.variant_burden")
    commands = main.add_subparsers(dest="command", required=True)
    split = commands.add_parser("split", help="make the family-level split from metadata")
    split.add_argument("--samples", type=Path, default=SAMPLE_TABLE)
    split.add_argument("--force", action="store_true", help="overwrite an existing split")
    split.set_defaults(run=command_split)
    extract = commands.add_parser("extract", help="per-sample counts from the pipeline run")
    extract.add_argument("--samples", type=Path, default=SAMPLE_TABLE)
    extract.add_argument("--stats", type=Path, default=STATS)
    extract.add_argument("--vcf", type=Path, default=ANNOTATED_VCF, help="annotated VCF")
    extract.add_argument("--filtered-vcf", type=Path, default=FILTERED_VCF)
    extract.add_argument("--filter-report", type=Path, default=FILTER_REPORT)
    extract.add_argument("--annotation-report", type=Path, default=ANNOTATION_REPORT)
    extract.set_defaults(run=command_extract)
    commands.add_parser("analyse", help="results.json and tables.md").set_defaults(
        run=command_analyse
    )
    commands.add_parser("check", help="committed outputs are current").set_defaults(
        run=command_check
    )
    return main


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return int(args.run(args))
    except AnalysisInputError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
