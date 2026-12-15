"""Rule `summary_tables`: four small TSV tables from the reports and statistics of a run.

    qc_counts.tsv                 `bcftools stats` counts before and after filtering
    filter_steps.tsv              records removed and left by each filter
    consequences.tsv              records per predicted consequence term
    consequences_per_gene.tsv     records per gene and consequence term

Every number is read from an output of an earlier rule, never recomputed from a guess, and
a missing value stops the run instead of being filled in. The tables carry no times and no
paths, so equal inputs give equal bytes (docs/decisions/0023). Consequences are predictions
from gene models, for research and education: not clinical interpretations.
"""

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from annotate_variants import consequences
from pipeline_io import PipelineError, vcf_lines

QC_COUNTS = "qc_counts.tsv"
FILTER_STEPS = "filter_steps.tsv"
CONSEQUENCES = "consequences.tsv"
CONSEQUENCES_PER_GENE = "consequences_per_gene.tsv"
TABLES = (QC_COUNTS, FILTER_STEPS, CONSEQUENCES, CONSEQUENCES_PER_GENE)

# `SN` lines of `bcftools stats` that become rows of qc_counts.tsv, in this order.
QC_METRICS = (
    "number of samples",
    "number of records",
    "number of SNPs",
    "number of MNPs",
    "number of indels",
    "number of others",
    "number of multiallelic sites",
    "number of multiallelic SNP sites",
)
TSTV = "ts/tv"

Rows = list[list[str]]


def read_json(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise PipelineError(f"cannot read the report {path}: {error}") from error
    if not isinstance(data, dict):
        raise PipelineError(f"the report {path} is not a JSON object")
    return data


def parse_stats(text: str) -> dict[str, str]:
    """The `SN` counts and the transition/transversion ratio of a `bcftools stats` report."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        fields = line.split("\t")
        if fields[0] == "SN" and len(fields) == 4 and fields[1] == "0":
            values[fields[2].removesuffix(":")] = fields[3]
        elif fields[0] == "TSTV" and len(fields) >= 5 and fields[1] == "0":
            values[TSTV] = fields[4]
    return values


def qc_rows(input_stats: str, filtered_stats: str) -> Rows:
    before, after = parse_stats(input_stats), parse_stats(filtered_stats)
    rows: Rows = []
    for metric in (*QC_METRICS, TSTV):
        for name, values in (("input", before), ("filtered", after)):
            if metric not in values:
                raise PipelineError(f"the {name} bcftools stats report has no '{metric}' value")
        rows.append([metric, before[metric], after[metric]])
    return rows


def _field(report: Mapping[str, object], key: str, what: str) -> object:
    if key not in report:
        raise PipelineError(f"the {what} report has no '{key}'")
    return report[key]


def filter_rows(report: Mapping[str, object]) -> Rows:
    steps = _field(report, "steps", "filter")
    if not isinstance(steps, list) or not steps:
        raise PipelineError("the filter report lists no filter steps")
    # A cell that does not apply is empty, not 0: the input row removed nothing, it filtered
    # nothing.
    rows: Rows = [["input", "", "", str(_field(report, "input_records", "filter"))]]
    for step in steps:
        try:
            rows.append(
                [
                    str(step["filter"]),
                    json.dumps(step["setting"], sort_keys=True),
                    str(step["removed"]),
                    str(step["remaining"]),
                ]
            )
        except (KeyError, TypeError) as error:
            raise PipelineError(f"a filter step is incomplete: {error!r}") from error
    rows.append(["kept", "", "", str(_field(report, "kept_records", "filter"))])
    return rows


def consequence_rows(report: Mapping[str, object]) -> Rows:
    terms = _field(report, "records_per_consequence", "annotation")
    if not isinstance(terms, dict):
        raise PipelineError("records_per_consequence in the annotation report is not a table")
    return [[term, str(count)] for term, count in terms.items()]


def gene_rows(lines: Iterable[str], report: Mapping[str, object]) -> Rows:
    """Records per gene and term, from the BCSQ tags, checked against the report's counts."""
    pairs: Counter[tuple[str, str]] = Counter()
    per_gene: Counter[str] = Counter()
    for line in lines:
        if line.startswith("#"):
            continue
        fields = line.rstrip("\n").split("\t")
        if len(fields) < 8:
            raise PipelineError("an annotated record has fewer than 8 columns")
        entries = [entry for entry in consequences(fields[7]) if len(entry) > 1 and entry[1]]
        # A record counts once per gene and once per term of that gene, however many
        # transcripts it touches, the same rule as the annotation report.
        pairs.update({(e[1], term) for e in entries for term in e[0].split("&") if term})
        per_gene.update({e[1] for e in entries})
    if dict(per_gene) != _field(report, "records_per_gene", "annotation"):
        raise PipelineError(
            "the genes in the annotated VCF do not match records_per_gene in the annotation "
            "report; the two come from different runs"
        )
    return [[gene, term, str(n)] for (gene, term), n in sorted(pairs.items(), key=_gene_order)]


def _gene_order(item: tuple[tuple[str, str], int]) -> tuple[str, int, str]:
    (gene, term), count = item
    return gene, -count, term


def write_tsv(path: Path, header: Sequence[str], rows: Rows) -> None:
    for cell in (*header, *(cell for row in rows for cell in row)):
        if "\t" in cell or "\n" in cell or "\r" in cell:
            raise PipelineError(f"a value for {path.name} contains a tab or line break: {cell!r}")
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join("\t".join(row) + "\n" for row in (header, *rows))
    path.write_text(text, encoding="utf-8", newline="\n")


def read_tsv(path: Path) -> tuple[list[str], Rows]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise PipelineError(f"cannot read the table {path}: {error}") from error
    if not lines:
        raise PipelineError(f"the table {path} is empty")
    header, *rows = (line.split("\t") for line in lines)
    return header, rows


def summary_tables(
    *,
    input_stats: Path,
    filtered_stats: Path,
    filter_report: Path,
    annotation_report: Path,
    annotated: Path,
    out_dir: Path,
) -> None:
    try:
        stats = [path.read_text(encoding="utf-8") for path in (input_stats, filtered_stats)]
    except (OSError, UnicodeDecodeError) as error:
        raise PipelineError(f"cannot read a bcftools stats report: {error}") from error
    annotation = read_json(annotation_report)
    tables = {
        QC_COUNTS: (("metric", "input", "filtered"), qc_rows(stats[0], stats[1])),
        FILTER_STEPS: (
            ("step", "setting", "records_removed", "records_remaining"),
            filter_rows(read_json(filter_report)),
        ),
        CONSEQUENCES: (("consequence", "records"), consequence_rows(annotation)),
        CONSEQUENCES_PER_GENE: (
            ("gene", "consequence", "records"),
            gene_rows(vcf_lines(annotated), annotation),
        ),
    }
    # Written only after every table is built, so a failure leaves no half set.
    for name, (header, rows) in tables.items():
        write_tsv(out_dir / name, header, rows)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the summary tables of one run.")
    parser.add_argument("--input-stats", type=Path, required=True)
    parser.add_argument("--filtered-stats", type=Path, required=True)
    parser.add_argument("--filter-report", type=Path, required=True)
    parser.add_argument("--annotation-report", type=Path, required=True)
    parser.add_argument("--annotated", type=Path, required=True, help="annotated.vcf.gz")
    parser.add_argument("--out-dir", type=Path, required=True)
    arguments = parser.parse_args(argv)
    try:
        summary_tables(
            input_stats=arguments.input_stats,
            filtered_stats=arguments.filtered_stats,
            filter_report=arguments.filter_report,
            annotation_report=arguments.annotation_report,
            annotated=arguments.annotated,
            out_dir=arguments.out_dir,
        )
    except (PipelineError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
