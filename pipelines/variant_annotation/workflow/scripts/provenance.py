"""Checksums, the provider's MD5 manifest and the provenance record of one download.

The manifest's MD5 for a call set file covers the whole file. A region extracted from
it has no published checksum, so the record states exactly what was and was not
verified instead of implying more (docs/decisions/0011).
"""

import hashlib
import re
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict

_MD5 = re.compile(r"[0-9a-f]{32}")


class ChecksumError(Exception):
    """A checksum manifest is unusable or a checksum does not match."""


def file_digest(path: Path, algorithm: Literal["md5", "sha256"]) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, algorithm).hexdigest()


def parse_manifest(text: str) -> dict[str, str]:
    """Read `<file name> <md5>` lines. Anything unexpected is an error, not skipped."""
    entries: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        fields = line.split()
        if len(fields) != 2 or not _MD5.fullmatch(fields[1]):
            raise ChecksumError(f"manifest line {number} is not '<file name> <md5>'")
        name, md5 = fields
        if name in entries:
            raise ChecksumError(f"manifest lists {name} more than once")
        entries[name] = md5
    if not entries:
        raise ChecksumError("manifest is empty")
    return entries


def require_match(what: str, expected: str, actual: str) -> None:
    if actual != expected:
        raise ChecksumError(f"{what} does not match: expected {expected}, got {actual}")


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Source(_Record):
    url: str
    collection: str
    folder: str
    file_name: str
    genome_build: str
    citation: str


class SourceChecks(_Record):
    """What was checked about the parent file on the server."""

    manifest_url: str
    manifest_sha256: str
    parent_md5_manifest: str
    # False unless the whole parent file was streamed through MD5 (--verify-parent-md5).
    parent_md5_verified: bool
    parent_md5_computed: str | None
    parent_size_bytes: int
    parent_last_modified: str | None
    parent_etag: str | None
    index_url: str
    index_md5_manifest: str
    index_md5_computed: str


class ExtractedRegion(_Record):
    contig: str
    start: int
    end: int
    selection: str
    record_count: int
    expected_records: int | None
    sample_count: int


class OutputFile(_Record):
    file_name: str
    size_bytes: int
    sha256: str


class SampleTable(_Record):
    url: str
    file_name: str
    sha256: str


class ConfigUsed(_Record):
    file: str
    config_version: str
    sha256: str


class ProvenanceRecord(_Record):
    record_version: Literal[1] = 1
    retrieved_at: AwareDatetime
    source: Source
    checks: SourceChecks
    region: ExtractedRegion
    # SHA-256 of the decompressed VCF. The compressed bytes may differ between htslib
    # builds even when every record is identical.
    vcf_content_sha256: str
    outputs: list[OutputFile]
    sample_table: SampleTable
    command: list[str]
    tool_versions: dict[str, str]
    config: ConfigUsed


def describe_output(path: Path) -> OutputFile:
    return OutputFile(
        file_name=path.name, size_bytes=path.stat().st_size, sha256=file_digest(path, "sha256")
    )
