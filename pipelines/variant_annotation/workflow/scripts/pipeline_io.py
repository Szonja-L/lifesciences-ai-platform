"""Small helpers shared by the pipeline rules: reading VCF text, running tools, reports.

Standard library only, so that a rule environment needs nothing more to import it.
"""

import gzip
import hashlib
import json
import subprocess
import sys
import zlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path

# The empty block that ends every complete BGZF file (SAM/BAM specification, section 4.1.2).
BGZF_EOF = bytes.fromhex("1f8b08040000000000ff0600424302001b0003000000000000000000")


class PipelineError(Exception):
    """A rule cannot continue: unusable input or a failed tool."""


Runner = Callable[[Sequence[str]], str]


def run_command(command: Sequence[str]) -> str:
    """Run a tool and return its output. Its warnings are passed on to the rule's log."""
    try:
        result = subprocess.run(list(command), capture_output=True, text=True, check=False)
    except FileNotFoundError as error:
        raise PipelineError(
            f"{command[0]} was not found. Run the pipeline through Snakemake with "
            "--sdm conda (pipelines/variant_annotation/README.md)."
        ) from error
    if result.returncode != 0:
        detail = result.stderr.strip()[-2000:]
        raise PipelineError(f"{command[0]} failed with exit code {result.returncode}: {detail}")
    if result.stderr:
        sys.stderr.write(result.stderr)
    return result.stdout


def vcf_lines(path: Path) -> Iterator[str]:
    """Lines of a `.vcf` or bgzip-compressed `.vcf.gz`, each with its line ending.

    A file that cannot be read to its end is a `PipelineError`, never a shorter file.
    """
    compressed = path.name.endswith(".gz")
    try:
        if compressed:
            _require_bgzf_end(path)
        opener = gzip.open if compressed else open
        with opener(path, "rt", encoding="utf-8", newline="") as handle:
            yield from handle
    except (OSError, EOFError, UnicodeDecodeError, zlib.error) as error:
        raise PipelineError(f"cannot read {path}: {error}") from error


def _require_bgzf_end(path: Path) -> None:
    # A file cut between two blocks still decompresses cleanly; only the end marker tells.
    with path.open("rb") as handle:
        handle.seek(0, 2)
        handle.seek(max(handle.tell() - len(BGZF_EOF), 0))
        if handle.read() != BGZF_EOF:
            raise PipelineError(f"{path} is not a complete bgzip file (no BGZF end marker)")


def count_records(path: Path) -> int:
    return sum(1 for line in vcf_lines(path) if not line.startswith("#"))


def content_sha256(path: Path) -> str:
    """SHA-256 of the decompressed text of a `.vcf` or `.vcf.gz`.

    Compressed bytes may differ between htslib builds even when every record is the same.
    """
    digest = hashlib.sha256()
    for line in vcf_lines(path):
        digest.update(line.encode("utf-8"))
    return digest.hexdigest()


def sha256_of(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def write_report(path: Path, report: Mapping[str, object]) -> None:
    """A JSON report. No times and no paths, so equal inputs give equal bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
