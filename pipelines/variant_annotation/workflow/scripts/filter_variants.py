"""Rule `filter_variants`: apply the filters of the config and count what each one removes.

Filters run one after another with bcftools: FILTER column, structural variants, panel
allele frequency. Every step appears in the report, also when it is off. Structural
variants are written to their own VCF rather than dropped (docs/decisions/0019).
"""

import argparse
import os
import sys
import tempfile
from collections.abc import Sequence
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

STRUCTURAL = 'INFO/SVTYPE!="."'
NO_FREQUENCY = 'INFO/AF="."'


def _view(run: Runner, source: Path, destination: Path, *options: str) -> None:
    run(
        [
            "bcftools",
            "view",
            "--no-version",  # no timestamp in the header, so reruns give identical content
            *options,
            "--output-type",
            "z",
            "--output",
            str(destination),
            str(source),
        ]
    )


def _declares_info(path: Path, tag: str) -> bool:
    for line in vcf_lines(path):
        if not line.startswith("##"):
            return False
        if line.startswith(f"##INFO=<ID={tag},"):
            return True
    return False


class _Steps:
    """The records after the latest filter, and the account of every filter so far."""

    def __init__(self, run: Runner, source: Path, work: Path) -> None:
        self.run = run
        self.work = work
        self.current = source
        self.input_count = self.remaining = count_records(source)
        self.account: list[dict[str, object]] = []

    def apply(self, name: str, setting: object, options: Sequence[str] | None) -> None:
        """Run bcftools with `options`; `None` records a filter that is switched off."""
        before = self.remaining
        if options is not None:
            destination = self.work / f"step{len(self.account)}.vcf.gz"
            _view(self.run, self.current, destination, *options)
            self.current, self.remaining = destination, count_records(destination)
        self.account.append(
            {
                "filter": name,
                "setting": setting,
                "removed": before - self.remaining,
                "remaining": self.remaining,
            }
        )


def _require_frequencies(run: Runner, path: Path) -> None:
    """A record without AF would pass or fail a bound by accident, so it stops the run."""
    if not _declares_info(path, "AF"):
        raise PipelineError("an allele frequency filter is set, but the header declares no INFO/AF")
    command = ["bcftools", "view", "--no-header", "--drop-genotypes", "--include", NO_FREQUENCY]
    missing = len(run([*command, str(path)]).splitlines())
    if missing:
        raise PipelineError(f"an allele frequency filter is set, but {missing} records have no AF")


def filter_variants(
    config: PipelineConfig,
    *,
    vcf: Path,
    filtered: Path,
    structural: Path,
    report: Path,
    run: Runner,
) -> dict[str, object]:
    filters = config.filters
    filtered.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=filtered.parent) as temporary:
        work = Path(temporary)
        steps = _Steps(run, vcf, work)

        allowed = filters.allowed_filter_values
        steps.apply("allowed_filter_values", allowed, ["--apply-filters", ",".join(allowed)])

        # Without a declared SVTYPE there can be no structural record to set aside, and
        # bcftools refuses an expression about an undeclared tag.
        separate = filters.structural_variants == "set_aside" and _declares_info(vcf, "SVTYPE")
        set_aside = work / "structural.vcf.gz"
        if separate:
            _view(run, steps.current, set_aside, "--include", STRUCTURAL)
        else:
            _view(run, vcf, set_aside, "--header-only")
        steps.apply(
            "structural_variants",
            filters.structural_variants,
            ["--exclude", STRUCTURAL] if separate else None,
        )

        frequency = filters.panel_allele_frequency
        if (frequency.min, frequency.max) != (None, None):
            _require_frequencies(run, steps.current)
        for name, bound, sign in (("min", frequency.min, "<"), ("max", frequency.max, ">")):
            steps.apply(
                f"panel_allele_frequency.{name}",
                bound,
                None if bound is None else ["--exclude", f"INFO/AF{sign}{bound}"],
            )

        if steps.remaining == 0:
            summary = ", ".join(f"{s['filter']} removed {s['removed']}" for s in steps.account)
            raise PipelineError(f"no records are left after filtering ({summary})")

        # The FILTER step always runs, so `current` is a staged file, never the input.
        kept = work / "filtered.vcf.gz"
        os.replace(steps.current, kept)
        run(["bcftools", "index", "--tbi", str(kept)])
        index = Path(f"{kept}.tbi")
        if not index.is_file():
            raise PipelineError("bcftools did not write an index for the filtered VCF")

        result: dict[str, object] = {
            "check": "filters",
            "config_version": config.config_version,
            "input_sha256": sha256_of(vcf),
            "input_records": steps.input_count,
            "steps": steps.account,
            "kept_records": steps.remaining,
            "structural_records_set_aside": count_records(set_aside),
        }
        os.replace(kept, filtered)
        os.replace(index, f"{filtered}.tbi")
        structural.parent.mkdir(parents=True, exist_ok=True)
        os.replace(set_aside, structural)
    write_report(report, result)
    return result


def main(argv: Sequence[str] | None = None, *, run: Runner = run_command) -> int:
    parser = argparse.ArgumentParser(description="Filter the validated VCF.")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--vcf", type=Path, required=True)
    parser.add_argument("--filtered", type=Path, required=True, help="kept records, .vcf.gz")
    parser.add_argument("--structural", type=Path, required=True, help="set aside, .vcf.gz")
    parser.add_argument("--report", type=Path, required=True)
    arguments = parser.parse_args(argv)
    try:
        filter_variants(
            load_config(arguments.config),
            vcf=arguments.vcf,
            filtered=arguments.filtered,
            structural=arguments.structural,
            report=arguments.report,
            run=run,
        )
    except (ConfigError, PipelineError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
