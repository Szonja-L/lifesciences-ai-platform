"""Command line: compute the simulated manual baseline for one batch.

python -m lifesciences_platform.analytics.baseline \
    --batch evaluation/batches/v1 --out evaluation/baseline/v1

`--markdown` also prints the tables that docs/evaluation/baseline.md embeds.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from lifesciences_platform.analytics.baseline.assumptions import scenarios
from lifesciences_platform.analytics.baseline.model import (
    BaselineInputError,
    assumptions_table,
    inputs_table,
    load_batch,
    results_csv,
    results_table,
    simulate,
)

RESULTS_FILE = "simulated_baseline.csv"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m lifesciences_platform.analytics.baseline",
        description="Compute the simulated manual baseline (a model, not a measurement).",
    )
    parser.add_argument("--batch", type=Path, required=True, help="synthetic batch folder")
    parser.add_argument("--out", type=Path, required=True, help=f"folder to write {RESULTS_FILE}")
    parser.add_argument(
        "--markdown", action="store_true", help="also print the tables for baseline.md"
    )
    args = parser.parse_args(argv)

    try:
        submissions = load_batch(args.batch)
    except BaselineInputError as error:
        print(f"Could not read the batch: {error}", file=sys.stderr)
        return 1
    results = [simulate(submissions, scenario) for scenario in scenarios()]
    try:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / RESULTS_FILE).write_bytes(results_csv(results))
    except OSError as error:
        print(f"Could not write the results: {error}", file=sys.stderr)
        return 1
    print(
        f"Simulated baseline: {len(results)} scenarios for {len(submissions)} submissions "
        f"written to {args.out / RESULTS_FILE}."
    )
    if args.markdown:
        print("\n" + assumptions_table() + "\n" + inputs_table(submissions))
        print(results_table(results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
