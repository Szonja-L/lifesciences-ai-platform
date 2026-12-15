"""Content hashes of the pipeline's outputs, to show that a rerun gives the same results.

    python output_hashes.py RESULTS_DIR [--expected FILE]

VCFs are hashed decompressed, because compressed bytes may differ between htslib builds.
In `bcftools stats` reports the comment lines (version, command) and the `ID` lines
(file paths) are left out. Indexes are not hashed.
"""

import argparse
import gzip
import hashlib
import sys
import zlib
from collections.abc import Sequence
from pathlib import Path

from pipeline_io import PipelineError

OUTPUTS = (
    "validation/vcf.json",
    "validation/samples.json",
    "qc/input.stats.txt",
    "qc/filtered.stats.txt",
    "filtered/filtered.vcf.gz",
    "filtered/structural.vcf.gz",
    "filtered/filter_report.json",
    "annotated/annotated.vcf.gz",
    "annotated/annotation_report.json",
)


def content_hash(path: Path) -> str:
    try:
        data = path.read_bytes()
        if path.name.endswith(".gz"):
            data = gzip.decompress(data)
    except (OSError, EOFError, zlib.error) as error:
        raise PipelineError(f"cannot read the output {path}: {error}") from error
    if path.name.endswith(".stats.txt"):
        data = b"".join(
            line for line in data.splitlines(keepends=True) if not line.startswith((b"#", b"ID\t"))
        )
    return hashlib.sha256(data).hexdigest()


def hash_outputs(results: Path) -> dict[str, str]:
    return {name: content_hash(results / name) for name in OUTPUTS}


def format_hashes(hashes: dict[str, str]) -> str:
    return "".join(f"{digest}  {name}\n" for name, digest in hashes.items())


def parse_hashes(text: str) -> dict[str, str]:
    entries = {}
    for line in text.splitlines():
        digest, separator, name = line.partition("  ")
        if not separator or len(digest) != 64:
            raise PipelineError(f"not a '<sha256>  <file>' line: {line!r}")
        entries[name] = digest
    return entries


def differences(expected: dict[str, str], actual: dict[str, str]) -> list[str]:
    return [
        f"{name}: expected {expected.get(name, 'nothing')}, got {actual.get(name, 'nothing')}"
        for name in sorted(expected.keys() | actual.keys())
        if expected.get(name) != actual.get(name)
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Hash the outputs of one pipeline run.")
    parser.add_argument("results", type=Path)
    parser.add_argument("--expected", type=Path, help="compare with this list instead of printing")
    arguments = parser.parse_args(argv)
    try:
        actual = hash_outputs(arguments.results)
        if arguments.expected is None:
            sys.stdout.write(format_hashes(actual))
            return 0
        found = differences(parse_hashes(arguments.expected.read_text(encoding="utf-8")), actual)
    except (PipelineError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    for difference in found:
        print(difference, file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
