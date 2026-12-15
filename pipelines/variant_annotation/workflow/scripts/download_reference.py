"""Fetch the Ensembl reference that annotation needs: one chromosome's DNA and gene models.

Each file is checked three ways before it is kept: its size on the server against the
config, its BSD `sum` against Ensembl's CHECKSUMS file (whose listed value must also equal
the one pinned in the config), and its SHA-256 against the config. Files are assembled in
a staging folder and moved into place at the end, `provenance.json` last.

    python pipelines/variant_annotation/workflow/scripts/download_reference.py

Standard library and the pipeline's own modules only, so it also runs on Windows; the
annotation itself needs Linux or WSL2. Research and education only.
"""

import argparse
import os
import platform
import sys
import tempfile
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

import pydantic
import yaml

from download_region import DownloadError, HttpRemote, Remote, _relative_to
from provenance import (
    ChecksumError,
    ConfigUsed,
    ReferenceFileRecord,
    ReferenceProvenanceRecord,
    bsd_sum,
    file_digest,
    parse_bsd_checksums,
    require_match,
)
from variant_config import Annotation, ConfigError, PipelineConfig, ReferenceFile, load_config

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_CONFIG = REPO_ROOT / "pipelines" / "variant_annotation" / "config" / "config.yaml"
PROVENANCE_NAME = "provenance.json"


def _fetch(
    annotation: Annotation, pinned: ReferenceFile, kind: str, staging: Path, remote: Remote
) -> ReferenceFileRecord:
    """Download one file into `staging` and check it, or raise."""
    checksums_url = annotation.url(f"{pinned.folder}/CHECKSUMS")
    checksums_path = staging / f"CHECKSUMS.{kind}"
    remote.download(checksums_url, checksums_path)
    listed = parse_bsd_checksums(checksums_path.read_text(encoding="utf-8", errors="replace"))
    if pinned.name not in listed:
        raise ChecksumError(f"{checksums_url} does not list {pinned.name}")
    require_match(
        f"listed BSD sum of {pinned.name} (config pin)", pinned.bsd_sum, listed[pinned.name]
    )

    url = annotation.url(pinned.path)
    info = remote.info(url)
    if info.size_bytes != pinned.size_bytes:
        raise DownloadError(
            f"{pinned.name} is {info.size_bytes} bytes on the server, "
            f"but the config expects {pinned.size_bytes}"
        )
    path = staging / pinned.name
    remote.download(url, path)
    size = path.stat().st_size
    if size != pinned.size_bytes:
        raise DownloadError(f"{pinned.name}: received {size} of {pinned.size_bytes} bytes")
    computed = bsd_sum(path)
    require_match(f"BSD sum of {pinned.name}", listed[pinned.name], computed)
    sha256 = file_digest(path, "sha256")
    require_match(f"SHA-256 of {pinned.name}", pinned.sha256, sha256)
    return ReferenceFileRecord(
        url=url,
        file_name=pinned.name,
        size_bytes=size,
        checksums_url=checksums_url,
        bsd_sum_listed=listed[pinned.name],
        bsd_sum_computed=computed,
        sha256=sha256,
        last_modified=info.last_modified,
    )


def download_reference(
    config: PipelineConfig,
    *,
    config_path: Path,
    root: Path,
    remote: Remote,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    force: bool = False,
) -> ReferenceProvenanceRecord:
    annotation = config.annotation
    out_dir = root / annotation.download_dir
    if out_dir.exists() and any(out_dir.iterdir()) and not force:
        raise DownloadError(f"{out_dir} already has files; use --force to replace them")
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=out_dir.parent) as temporary:
        staging = Path(temporary)
        files = [
            _fetch(annotation, annotation.fasta, "fasta", staging, remote),
            _fetch(annotation, annotation.gff3, "gff3", staging, remote),
        ]
        record = ReferenceProvenanceRecord(
            retrieved_at=now(),
            source=annotation.base_url,
            ensembl_release=annotation.ensembl_release,
            genome_build=config.dataset.genome_build,
            citation=annotation.citation,
            files=files,
            tool_versions={
                "python": platform.python_version(),
                "pydantic": pydantic.VERSION,
                "pyyaml": yaml.__version__,
                "platform": platform.platform(),
            },
            config=ConfigUsed(
                file=_relative_to(config_path, root),
                config_version=config.config_version,
                sha256=file_digest(config_path, "sha256"),
            ),
        )
        out_dir.mkdir(exist_ok=True)
        # An old record must not vouch for new files if the move below is interrupted.
        (out_dir / PROVENANCE_NAME).unlink(missing_ok=True)
        for path in sorted(staging.iterdir()):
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
) -> int:
    parser = argparse.ArgumentParser(description="Download the Ensembl reference for annotation.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="pipeline config")
    parser.add_argument("--force", action="store_true", help="replace an earlier download")
    arguments = parser.parse_args(argv)
    try:
        config = load_config(arguments.config)
        record = download_reference(
            config,
            config_path=arguments.config,
            root=root,
            remote=remote if remote is not None else HttpRemote(),
            force=arguments.force,
        )
    except (ConfigError, ChecksumError, DownloadError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    names = ", ".join(entry.file_name for entry in record.files)
    print(
        f"wrote {names} (Ensembl release {record.ensembl_release}) to "
        f"{config.annotation.download_dir}/\n"
        "size, BSD sum (Ensembl CHECKSUMS) and SHA-256 (config) verified for each file"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
