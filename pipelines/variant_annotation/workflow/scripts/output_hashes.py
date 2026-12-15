"""Content hashes of the pipeline's outputs, to show that a rerun gives the same results.

    python output_hashes.py RESULTS_DIR [--expected FILE]

VCFs are hashed decompressed, because compressed bytes may differ between htslib builds.
In `bcftools stats` reports the comment lines (version, command) and the `ID` lines
(file paths) are left out. In the provenance manifest the `tool_versions` object is left
out, and in the HTML report the block between the two marker comments below: both depend
on the machine's environment (docs/decisions/0023). Indexes are not hashed.
"""

import argparse
import gzip
import hashlib
import json
import re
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
    "tables/qc_counts.tsv",
    "tables/filter_steps.tsv",
    "tables/consequences.tsv",
    "tables/consequences_per_gene.tsv",
    "provenance/manifest.json",
    "report/report.html",
)

# The report wraps what depends on the environment in these comments; they are not hashed.
HASH_EXCLUDE_START = "<!-- hash-exclude:start -->"
HASH_EXCLUDE_END = "<!-- hash-exclude:end -->"
_EXCLUDED_BLOCK = re.compile(
    re.escape(HASH_EXCLUDE_START) + r".*?" + re.escape(HASH_EXCLUDE_END), re.DOTALL
)
MACHINE_DEPENDENT_KEY = "tool_versions"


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
    elif path.name == "manifest.json":
        data = _without_tool_versions(path, data)
    elif path.name == "report.html":
        try:
            text, removed = _EXCLUDED_BLOCK.subn("", data.decode("utf-8"))
        except UnicodeDecodeError as error:
            raise PipelineError(f"{path} is not UTF-8 text: {error}") from error
        if removed != 1:
            raise PipelineError(f"{path} must hold exactly one hash-exclude block, has {removed}")
        data = text.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _without_tool_versions(path: Path, data: bytes) -> bytes:
    try:
        manifest = json.loads(data)
    except ValueError as error:
        raise PipelineError(f"{path} is not valid JSON: {error}") from error
    if not isinstance(manifest, dict) or MACHINE_DEPENDENT_KEY not in manifest:
        raise PipelineError(f"{path} has no '{MACHINE_DEPENDENT_KEY}' object")
    del manifest[MACHINE_DEPENDENT_KEY]
    return json.dumps(manifest, sort_keys=True).encode("utf-8")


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
