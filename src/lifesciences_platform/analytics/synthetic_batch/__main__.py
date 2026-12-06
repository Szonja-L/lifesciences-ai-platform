"""Command line: write the synthetic batch to a folder.

python -m lifesciences_platform.analytics.synthetic_batch --out evaluation/batches/v1
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from lifesciences_platform.analytics.synthetic_batch.generate import (
    DEFAULT_SEED,
    build_batch,
    write_batch,
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m lifesciences_platform.analytics.synthetic_batch",
        description="Generate the synthetic submission batch and its ground-truth labels.",
    )
    parser.add_argument("--out", type=Path, required=True, help="folder to write the batch to")
    parser.add_argument(
        "--seed", type=int, default=DEFAULT_SEED, help=f"random seed (default {DEFAULT_SEED})"
    )
    args = parser.parse_args(argv)

    batch = build_batch(args.seed)
    try:
        write_batch(batch, args.out)
    except OSError as error:
        print(f"Could not write the batch: {error}", file=sys.stderr)
        return 1
    print(
        f"Wrote {len(batch.manifests)} manifests, {len(batch.labels)} labels and "
        f"{len(batch.uncatchable)} uncatchable labels to {args.out} (seed {args.seed})."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
