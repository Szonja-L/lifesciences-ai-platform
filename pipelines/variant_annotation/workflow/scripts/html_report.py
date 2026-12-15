"""Rule `html_report`: one self-contained HTML page for a run, rendered with Jinja.

The page shows the summary tables and the provenance manifest and starts with the research
and educational notice. Everything comes from files of earlier rules; a missing value stops
the run (`StrictUndefined`) instead of printing an empty cell. Gene names, file names and
other text read from the data are escaped by Jinja. No times and no paths, so equal inputs
give equal bytes; the tool-version block sits between marker comments that
`output_hashes.py` leaves out (docs/decisions/0023).
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateError

from output_hashes import HASH_EXCLUDE_END, HASH_EXCLUDE_START
from pipeline_io import PipelineError
from summary_tables import (
    CONSEQUENCES,
    CONSEQUENCES_PER_GENE,
    FILTER_STEPS,
    QC_COUNTS,
    Rows,
    read_json,
    read_tsv,
)

TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "report.html.j2"


def thousands(value: object) -> str:
    """12345 as '12,345'; anything that is not a whole number is shown as it is."""
    return f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else str(value)


def gene_summaries(rows: Rows, records_per_gene: dict[str, int]) -> list[dict[str, Any]]:
    """One entry per gene: its record count and its (term, records) pairs."""
    terms: dict[str, list[tuple[str, str]]] = {}
    for gene, term, number in rows:
        terms.setdefault(gene, []).append((term, number))
    if terms.keys() != records_per_gene.keys():
        raise PipelineError("the gene table and the annotation report list different genes")
    return [
        {"name": gene, "records": records_per_gene[gene], "terms": terms[gene]}
        for gene in sorted(terms)
    ]


def render_report(
    *,
    template: Path,
    tables_dir: Path,
    manifest: Path,
    reports: dict[str, Path],
) -> str:
    qc = read_tsv(tables_dir / QC_COUNTS)[1]
    steps = read_tsv(tables_dir / FILTER_STEPS)[1]
    terms = read_tsv(tables_dir / CONSEQUENCES)[1]
    per_gene = read_tsv(tables_dir / CONSEQUENCES_PER_GENE)[1]
    annotation = read_json(reports["annotation"])
    records_per_gene = annotation.get("records_per_gene")
    if not isinstance(records_per_gene, dict):
        raise PipelineError("the annotation report has no records_per_gene table")
    context = {
        "manifest": read_json(manifest),
        "samples_report": read_json(reports["samples"]),
        "filter_report": read_json(reports["filters"]),
        "annotation_report": annotation,
        "qc_counts": qc,
        "filter_steps": steps,
        "consequence_terms": terms,
        "genes": gene_summaries(per_gene, records_per_gene),
        "hash_exclude_start": HASH_EXCLUDE_START,
        "hash_exclude_end": HASH_EXCLUDE_END,
    }
    environment = Environment(
        loader=FileSystemLoader(template.parent),
        autoescape=True,  # gene and file names come from outside
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    environment.filters["thousands"] = thousands
    try:
        html = environment.get_template(template.name).render(context)
    except TemplateError as error:
        raise PipelineError(f"the report template failed: {error}") from error
    if html.count(HASH_EXCLUDE_START) != 1 or html.count(HASH_EXCLUDE_END) != 1:
        raise PipelineError("the report must hold exactly one hash-exclude block")
    return html


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render the HTML report of one run.")
    parser.add_argument("--template", type=Path, default=TEMPLATE)
    parser.add_argument("--tables-dir", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--samples-report", type=Path, required=True)
    parser.add_argument("--filter-report", type=Path, required=True)
    parser.add_argument("--annotation-report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args(argv)
    try:
        html = render_report(
            template=arguments.template,
            tables_dir=arguments.tables_dir,
            manifest=arguments.manifest,
            reports={
                "samples": arguments.samples_report,
                "filters": arguments.filter_report,
                "annotation": arguments.annotation_report,
            },
        )
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(html, encoding="utf-8", newline="\n")
    except (PipelineError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
