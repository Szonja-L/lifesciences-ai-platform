"""Command line: compute the KPIs for one batch, or record a processing-time run.

python -m lifesciences_platform.analytics.kpis measure \
    --batch evaluation/batches/v1 --out evaluation/kpis/v1

python -m lifesciences_platform.analytics.kpis time \
    --batch evaluation/batches/v1 --out evaluation/kpis/v1 \
    --api-url http://127.0.0.1:8011 --setup "how the API and database were run"

`measure` needs no database. `time` needs a running API with an empty database, and the
`dev` or `app` extra (httpx). `--markdown` also prints the tables that
docs/evaluation/kpis.md embeds.
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from lifesciences_platform.analytics.kpis.baseline_link import simulated_baseline
from lifesciences_platform.analytics.kpis.batch import KpiInputError, load_evaluation_batch
from lifesciences_platform.analytics.kpis.measure import match_batch, validate_batch
from lifesciences_platform.analytics.kpis.output import (
    COMPARISON_FILE,
    MISMATCHES_FILE,
    RESULTS_FILE,
    comparison_csv,
    markdown_tables,
    mismatches_csv,
    results_csv,
)
from lifesciences_platform.analytics.kpis.report import comparison_rows, kpi_rows
from lifesciences_platform.analytics.kpis.timing_record import (
    TIMING_FILE,
    load_record,
    record_bytes,
)

REQUEST_TIMEOUT_SECONDS = 60.0


def _measure(args: argparse.Namespace) -> int:
    batch = load_evaluation_batch(args.batch)
    results = validate_batch(batch)
    match = match_batch(batch, results)
    baseline = simulated_baseline(args.batch)
    rows = kpi_rows(batch, results, match, baseline)
    comparison = comparison_rows(results, match, baseline)
    timing_path = args.out / TIMING_FILE
    timing = load_record(timing_path) if timing_path.exists() else None

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / RESULTS_FILE).write_bytes(results_csv(rows))
    (args.out / COMPARISON_FILE).write_bytes(comparison_csv(comparison))
    (args.out / MISMATCHES_FILE).write_bytes(mismatches_csv(results, match))
    print(
        f"KPIs for {len(results)} submissions written to {args.out}: "
        f"{len(match.matched)} rule labels caught, {len(match.missed)} missed, "
        f"{len(match.false_positives)} false positives, "
        f"{len(match.uncatchable_caught)} uncatchable mistakes caught."
    )
    if args.markdown:
        print("\n" + "\n".join(markdown_tables(rows, comparison, results, baseline, timing)))
    return 0


def _time(args: argparse.Namespace) -> int:
    # Imported here: only this command needs httpx.
    import httpx

    from lifesciences_platform.analytics.kpis.timing import TimingError, time_batch

    batch = load_evaluation_batch(args.batch)
    expected = validate_batch(batch)
    # trust_env=False: a proxy setting must not come between the run and the local API.
    with httpx.Client(
        base_url=args.api_url, timeout=REQUEST_TIMEOUT_SECONDS, trust_env=False
    ) as client:
        try:
            record = time_batch(client, batch, expected, recorded_on=date.today(), setup=args.setup)
        except TimingError as error:
            print(f"Not measured: {error}", file=sys.stderr)
            return 1
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / TIMING_FILE).write_bytes(record_bytes(record))
    summary = record.summary
    print(
        f"{summary.reached_final_state} of {summary.submissions} uploads reached a final state; "
        f"median {summary.median_seconds} s, p95 {summary.p95_seconds} s; "
        f"{len(record.disagreements)} differences from the engine. "
        f"Written to {args.out / TIMING_FILE}."
    )
    complete = summary.reached_final_state == summary.submissions
    if not complete or record.disagreements:
        print("Check the record: not every upload finished as the engine says.", file=sys.stderr)
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m lifesciences_platform.analytics.kpis",
        description="KPIs of the automated intake workflow on a synthetic batch.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, handler, text in (
        ("measure", _measure, "run rule set v1 on the batch and write the results"),
        ("time", _time, "upload the batch to a running API and record processing time"),
    ):
        command = commands.add_parser(name, help=text, description=text)
        command.set_defaults(handler=handler)
        command.add_argument("--batch", type=Path, required=True, help="synthetic batch folder")
        command.add_argument("--out", type=Path, required=True, help="folder for the results")
    commands.choices["measure"].add_argument(
        "--markdown", action="store_true", help="also print the tables for kpis.md"
    )
    commands.choices["time"].add_argument(
        "--api-url", required=True, help="address of the running API, with an empty database"
    )
    commands.choices["time"].add_argument(
        "--setup", required=True, help="how the API and database were run; stored in the record"
    )
    args = parser.parse_args(argv)

    try:
        code: int = args.handler(args)
    except KpiInputError as error:
        print(f"Could not use the input: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"Could not write the results: {error}", file=sys.stderr)
        return 1
    return code


if __name__ == "__main__":
    raise SystemExit(main())
