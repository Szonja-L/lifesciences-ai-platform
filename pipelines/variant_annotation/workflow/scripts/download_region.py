"""Extract one region of the configured call set straight from the provider's server.

The whole chromosome file is never saved: bcftools reads the tabix index and fetches
only the compressed blocks that cover the region. Everything is assembled in a staging
folder and moved into place at the end, `provenance.json` last, so a failed run never
leaves output that looks complete.

    python pipelines/variant_annotation/workflow/scripts/download_region.py

Needs bcftools on PATH (workflow/envs/download.yaml). Research and education only.
"""

import argparse
import gzip
import hashlib
import http.client
import os
import platform
import re
import subprocess
import sys
import tempfile
import urllib.request
import zlib
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import pydantic
import yaml

from provenance import (
    ChecksumError,
    ConfigUsed,
    ExtractedRegion,
    ProvenanceRecord,
    SampleTable,
    Source,
    SourceChecks,
    describe_output,
    file_digest,
    parse_manifest,
    require_match,
)
from variant_config import ConfigError, PipelineConfig, Region, load_config

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_CONFIG = REPO_ROOT / "pipelines" / "variant_annotation" / "config" / "config.yaml"
PROVENANCE_NAME = "provenance.json"
# Identifies the client to the server without any personal details.
USER_AGENT = "variant-annotation-download/1"
CHUNK_BYTES = 1 << 20
TIMEOUT_SECONDS = 120


class DownloadError(Exception):
    """The region could not be fetched, or what was fetched is not what was asked for."""


@dataclass(frozen=True)
class RemoteInfo:
    size_bytes: int
    last_modified: str | None
    etag: str | None


class Remote(Protocol):
    def download(self, url: str, destination: Path) -> None: ...

    def info(self, url: str) -> RemoteInfo: ...

    def md5(self, url: str) -> str: ...


Runner = Callable[[Sequence[str]], str]


class HttpRemote:
    """HTTPS access to the provider. Network failures and short reads are `DownloadError`."""

    @contextmanager
    def _open(self, url: str, method: str = "GET") -> Iterator[http.client.HTTPResponse]:
        request = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                yield response
        except (OSError, http.client.HTTPException) as error:
            raise DownloadError(f"request for {url} failed: {error}") from error

    def _chunks(self, url: str) -> Iterator[bytes]:
        with self._open(url) as response:
            declared = response.headers.get("Content-Length")
            received = 0
            while chunk := response.read(CHUNK_BYTES):
                received += len(chunk)
                yield chunk
        if declared is not None and received != int(declared):
            raise DownloadError(f"{url} ended early: {received} of {declared} bytes")

    def download(self, url: str, destination: Path) -> None:
        with destination.open("wb") as handle:
            for chunk in self._chunks(url):
                handle.write(chunk)

    def info(self, url: str) -> RemoteInfo:
        with self._open(url, method="HEAD") as response:
            size = response.headers.get("Content-Length")
            if size is None:
                raise DownloadError(f"server did not report a size for {url}")
            return RemoteInfo(
                size_bytes=int(size),
                last_modified=response.headers.get("Last-Modified"),
                etag=response.headers.get("ETag"),
            )

    def md5(self, url: str) -> str:
        """MD5 of a remote file, streamed through memory and never saved."""
        digest = hashlib.md5()
        for chunk in self._chunks(url):
            digest.update(chunk)
        return digest.hexdigest()


def run_command(command: Sequence[str]) -> str:
    try:
        result = subprocess.run(list(command), capture_output=True, text=True, check=False)
    except FileNotFoundError as error:
        raise DownloadError(
            f"{command[0]} was not found. Activate the environment from "
            "pipelines/variant_annotation/workflow/envs/download.yaml (Linux or WSL2)."
        ) from error
    if result.returncode != 0:
        detail = result.stderr.strip()[-2000:]
        raise DownloadError(f"{command[0]} failed with exit code {result.returncode}: {detail}")
    return result.stdout


def tool_versions(run: Runner) -> dict[str, str]:
    output = run(["bcftools", "--version"])
    bcftools = re.search(r"^bcftools (\S+)", output, re.MULTILINE)
    htslib = re.search(r"^Using htslib (\S+)", output, re.MULTILINE)
    if bcftools is None or htslib is None:
        raise DownloadError("could not read the bcftools and htslib versions")
    return {
        "bcftools": bcftools.group(1),
        "htslib": htslib.group(1),
        "python": platform.python_version(),
        "pydantic": pydantic.VERSION,
        "pyyaml": yaml.__version__,
        "platform": platform.platform(),
    }


@dataclass(frozen=True)
class VcfSummary:
    record_count: int
    sample_count: int
    content_sha256: str


def inspect_vcf(path: Path, region: Region) -> VcfSummary:
    """Read the whole extracted file: it must be intact and hold only the region."""
    digest = hashlib.sha256()
    records = 0
    samples: int | None = None
    contig = region.contig.encode()
    try:
        with gzip.open(path, "rb") as handle:
            for line in handle:
                digest.update(line)
                if line.startswith(b"#"):
                    if line.startswith(b"#CHROM\t"):
                        samples = line.count(b"\t") - 8  # eight fixed columns, then FORMAT
                    continue
                if samples is None:
                    raise DownloadError("extracted VCF has records before its #CHROM line")
                fields = line.split(b"\t", 2)
                if len(fields) < 3 or not fields[1].isdigit():
                    raise DownloadError(f"extracted VCF record {records + 1} is malformed")
                if fields[0] != contig or not region.start <= int(fields[1]) <= region.end:
                    raise DownloadError(
                        f"extracted VCF record {records + 1} lies outside {region.locus}"
                    )
                records += 1
    except (OSError, EOFError, zlib.error) as error:
        raise DownloadError(f"extracted VCF cannot be read: {error}") from error
    if samples is None or samples < 1:
        raise DownloadError("extracted VCF has no sample columns")
    if records == 0:
        raise DownloadError(f"no records were extracted for {region.locus}")
    if region.expected_records is not None and records != region.expected_records:
        raise DownloadError(
            f"extracted {records} records for {region.locus}, "
            f"but the config expects {region.expected_records}"
        )
    return VcfSummary(records, samples, digest.hexdigest())


def _relative_to(path: Path, root: Path) -> str:
    """Path as written into the record: relative, so no home folder ends up in it."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.name


def _with_final_paths(command: Sequence[str], staging: Path, relative_dir: str) -> list[str]:
    """The command as it can be repeated from the repository root after the files moved."""
    return [argument.replace(f"{staging}{os.sep}", f"{relative_dir}/") for argument in command]


def download_region(
    config: PipelineConfig,
    *,
    config_path: Path,
    root: Path,
    remote: Remote,
    run: Runner,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    verify_parent_md5: bool = False,
    force: bool = False,
) -> ProvenanceRecord:
    """Verify the source, extract the region and write it with its provenance record."""
    dataset, region = config.dataset, config.region
    relative_dir = f"{config.output_dir}/{region.slug}"
    out_dir = root / relative_dir
    if out_dir.exists() and any(out_dir.iterdir()) and not force:
        raise DownloadError(f"{out_dir} already has files; use --force to replace them")

    versions = tool_versions(run)  # fail on a missing tool before touching the network
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=out_dir.parent) as temporary:
        staging = Path(temporary)

        manifest_path = staging / dataset.manifest
        remote.download(dataset.manifest_url, manifest_path)
        manifest = parse_manifest(manifest_path.read_text(encoding="utf-8", errors="replace"))
        for name, pinned in (
            (dataset.vcf.name, dataset.vcf.md5),
            (dataset.vcf.index_name, dataset.vcf.index_md5),
        ):
            if name not in manifest:
                raise ChecksumError(f"manifest does not list {name}")
            require_match(f"manifest MD5 of {name} (config pin)", pinned, manifest[name])

        # The index is small, so it is downloaded whole, verified, and the verified
        # copy is the one bcftools uses.
        index_path = staging / dataset.vcf.index_name
        remote.download(dataset.index_url, index_path)
        index_md5 = file_digest(index_path, "md5")
        require_match("MD5 of the downloaded index", manifest[dataset.vcf.index_name], index_md5)

        before = remote.info(dataset.vcf_url)
        if before.size_bytes != dataset.vcf.size_bytes:
            raise DownloadError(
                f"{dataset.vcf.name} is {before.size_bytes} bytes on the server, "
                f"but the config expects {dataset.vcf.size_bytes}"
            )
        parent_md5: str | None = None
        if verify_parent_md5:
            parent_md5 = remote.md5(dataset.vcf_url)
            require_match(f"MD5 of {dataset.vcf.name}", manifest[dataset.vcf.name], parent_md5)

        table_path = staging / dataset.sample_metadata.name
        remote.download(dataset.sample_metadata_url, table_path)
        table_sha256 = file_digest(table_path, "sha256")
        require_match("SHA-256 of the sample table", dataset.sample_metadata.sha256, table_sha256)

        vcf_path = staging / f"{region.slug}.vcf.gz"
        view = [
            "bcftools",
            "view",
            "--no-version",  # no timestamp in the header, so reruns give identical content
            "--regions-overlap",
            "pos",
            "--regions",
            region.locus,
            "--output-type",
            "z",
            "--output",
            str(vcf_path),
            f"{dataset.vcf_url}##idx##{index_path}",  # htslib: remote file, local index
        ]
        run(view)
        if remote.info(dataset.vcf_url) != before:
            raise DownloadError(f"{dataset.vcf.name} changed on the server during the download")
        summary = inspect_vcf(vcf_path, region)
        run(["bcftools", "index", "--tbi", str(vcf_path)])
        slice_index = Path(f"{vcf_path}.tbi")
        if not slice_index.is_file():
            raise DownloadError("bcftools did not write an index for the extracted VCF")

        record = ProvenanceRecord(
            retrieved_at=now(),
            source=Source(
                url=dataset.vcf_url,
                collection=dataset.collection,
                folder=dataset.folder,
                file_name=dataset.vcf.name,
                genome_build=dataset.genome_build,
                citation=dataset.citation,
            ),
            checks=SourceChecks(
                manifest_url=dataset.manifest_url,
                manifest_sha256=file_digest(manifest_path, "sha256"),
                parent_md5_manifest=manifest[dataset.vcf.name],
                parent_md5_verified=parent_md5 is not None,
                parent_md5_computed=parent_md5,
                parent_size_bytes=before.size_bytes,
                parent_last_modified=before.last_modified,
                parent_etag=before.etag,
                index_url=dataset.index_url,
                index_md5_manifest=manifest[dataset.vcf.index_name],
                index_md5_computed=index_md5,
            ),
            region=ExtractedRegion(
                contig=region.contig,
                start=region.start,
                end=region.end,
                selection="records whose POS is inside the region, 1-based, ends included",
                record_count=summary.record_count,
                expected_records=region.expected_records,
                sample_count=summary.sample_count,
            ),
            vcf_content_sha256=summary.content_sha256,
            outputs=[
                describe_output(path)
                for path in (vcf_path, slice_index, index_path, manifest_path, table_path)
            ],
            sample_table=SampleTable(
                url=dataset.sample_metadata_url,
                file_name=table_path.name,
                sha256=table_sha256,
            ),
            command=_with_final_paths(view, staging, relative_dir),
            tool_versions=versions,
            config=ConfigUsed(
                file=_relative_to(config_path, root),
                config_version=config.config_version,
                sha256=file_digest(config_path, "sha256"),
            ),
        )

        out_dir.mkdir(exist_ok=True)
        # An old record must not vouch for new files if the move below is interrupted.
        (out_dir / PROVENANCE_NAME).unlink(missing_ok=True)
        for path in (vcf_path, slice_index, index_path, manifest_path, table_path):
            os.replace(path, out_dir / path.name)
        staged_record = staging / PROVENANCE_NAME
        staged_record.write_text(
            record.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        os.replace(staged_record, out_dir / PROVENANCE_NAME)
    return record


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = REPO_ROOT,
    remote: Remote | None = None,
    run: Runner = run_command,
) -> int:
    parser = argparse.ArgumentParser(description="Download one region of the configured VCF.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="pipeline config")
    parser.add_argument(
        "--verify-parent-md5",
        action="store_true",
        help="also stream the whole parent file (hundreds of MB, not saved) and check its MD5",
    )
    parser.add_argument("--force", action="store_true", help="replace an earlier download")
    arguments = parser.parse_args(argv)
    try:
        config = load_config(arguments.config)
        record = download_region(
            config,
            config_path=arguments.config,
            root=root,
            remote=remote if remote is not None else HttpRemote(),
            run=run,
            verify_parent_md5=arguments.verify_parent_md5,
            force=arguments.force,
        )
    except (ConfigError, ChecksumError, DownloadError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    parent = (
        "verified"
        if record.checks.parent_md5_verified
        else "NOT verified (region only; see --verify-parent-md5)"
    )
    print(
        f"wrote {record.region.record_count} records and {record.region.sample_count} samples "
        f"to {config.output_dir}/{config.region.slug}/\n"
        f"index MD5: verified against the manifest; parent file MD5: {parent}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
