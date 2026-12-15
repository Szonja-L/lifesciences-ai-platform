"""Rule `provenance_manifest`: what produced these results, in one JSON file.

Tool versions, parameters (config file, `config_version`, config SHA-256), hashes of every
input, and for downloaded input the accession and retrieval time read from the download's
`provenance.json`. When the input is a local file given with `--config input_vcf`, there is
no download record: the manifest says so, with a reason, and leaves accession and retrieval
time empty. It never fills them in from the config, which describes the full call set and
not the file that was run (docs/decisions/0023).

No run time and no absolute paths are written, so equal inputs give equal bytes. Only
`tool_versions` depends on the machine; `output_hashes.py` leaves that object out.
"""

import argparse
import json
import platform
import re
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import pydantic
import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from pipeline_io import (
    PipelineError,
    Runner,
    content_sha256,
    run_command,
    sha256_of,
    write_report,
)
from provenance import ProvenanceRecord, ReferenceProvenanceRecord
from summary_tables import read_json
from variant_config import ConfigError, PipelineConfig, load_config

NOTE = (
    "Research and educational use only. Not clinical decision support: no diagnosis, no "
    "treatment recommendation."
)
NO_DOWNLOAD = (
    "The input was given with --config input_vcf, so no download record was read. Accession "
    "and retrieval time are not recorded for this run."
)
NO_REFERENCE_DOWNLOAD = (
    "The reference was given with --config reference_fasta, so no download record was read. "
    "Retrieval time is not recorded for this run."
)


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FileHash(_Section):
    file_name: str
    sha256: str


class InputVcf(_Section):
    file_name: str
    sha256: str  # of the file as given; compressed bytes depend on the htslib build
    content_sha256: str  # of the decompressed text
    records: int
    samples: int


class Accession(_Section):
    collection: str
    folder: str
    file_name: str
    url: str
    genome_build: str
    parent_md5_listed: str
    parent_md5_verified: bool
    citation: str


class DownloadFound(_Section):
    available: Literal[True] = True
    retrieved_at: str
    accession: Accession
    config_sha256_at_download: str


class DownloadAbsent(_Section):
    available: Literal[False] = False
    retrieved_at: None = None
    reason: str


class Parameters(_Section):
    config_file: str
    config_version: str
    config_sha256: str
    genome_build: str
    region: str
    filters: dict[str, object]
    annotation_tool: str
    annotation_mode: str


class ReferenceFile(_Section):
    file_name: str
    sha256: str
    pinned_sha256: str
    matches_pinned_release_file: bool


class ReferenceDownloadFound(_Section):
    available: Literal[True] = True
    retrieved_at: str
    source: str


class Reference(_Section):
    ensembl_release: int
    citation: str
    fasta: ReferenceFile
    gff3: ReferenceFile
    download: ReferenceDownloadFound | DownloadAbsent
    note: str | None


class Manifest(_Section):
    record_version: Literal[1] = 1
    note: str
    parameters: Parameters
    input_vcf: InputVcf
    sample_table: FileHash
    download: DownloadFound | DownloadAbsent
    reference: Reference
    filtered_content_sha256: str
    annotated_content_sha256: str
    tool_versions: dict[str, str]


def tool_versions(run: Runner, snakemake_version: str | None) -> dict[str, str]:
    output = run(["bcftools", "--version"])
    bcftools = re.search(r"^bcftools (\S+)", output, re.MULTILINE)
    htslib = re.search(r"^Using htslib (\S+)", output, re.MULTILINE)
    if bcftools is None or htslib is None:
        raise PipelineError("could not read the bcftools and htslib versions")
    versions = {
        "bcftools": bcftools.group(1),
        "htslib": htslib.group(1),
        "python": platform.python_version(),
        "pydantic": pydantic.VERSION,
        "pyyaml": yaml.__version__,
        "platform": platform.platform(),
    }
    if snakemake_version:
        versions["snakemake"] = snakemake_version
    return versions


def _integer(report: Mapping[str, object], key: str, what: str) -> int:
    value = report.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise PipelineError(f"the {what} report has no whole number '{key}'")
    return value


def _string(report: Mapping[str, object], key: str, what: str) -> str:
    value = report.get(key)
    if not isinstance(value, str) or not value:
        raise PipelineError(f"the {what} report has no text value '{key}'")
    return value


def _reference_report(annotation: Mapping[str, object], key: str) -> FileHash:
    reference = annotation.get("reference")
    entry = reference.get(key) if isinstance(reference, dict) else None
    if not isinstance(entry, dict) or not {"file_name", "sha256"} <= entry.keys():
        raise PipelineError(f"the annotation report has no reference.{key} entry")
    return FileHash(file_name=str(entry["file_name"]), sha256=str(entry["sha256"]))


def read_download_record(path: Path) -> ProvenanceRecord:
    try:
        return ProvenanceRecord.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as error:
        raise PipelineError(f"cannot use the download record {path}: {error}") from error


def read_reference_record(path: Path) -> ReferenceProvenanceRecord:
    try:
        return ReferenceProvenanceRecord.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as error:
        raise PipelineError(f"cannot use the reference download record {path}: {error}") from error


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def download_section(
    path: Path | None, content_hash: str, config_sha256: str
) -> DownloadFound | DownloadAbsent:
    if path is None:
        return DownloadAbsent(reason=NO_DOWNLOAD)
    record = read_download_record(path)
    if record.vcf_content_sha256 != content_hash:
        # A record for another file would give this run an accession it does not have.
        raise PipelineError(
            f"the download record {path.name} describes a different VCF: its content SHA-256 "
            f"is {record.vcf_content_sha256}, the input's is {content_hash}"
        )
    source = record.source
    return DownloadFound(
        retrieved_at=_utc(record.retrieved_at),
        accession=Accession(
            collection=source.collection,
            folder=source.folder,
            file_name=source.file_name,
            url=source.url,
            genome_build=source.genome_build,
            parent_md5_listed=record.checks.parent_md5_manifest,
            parent_md5_verified=record.checks.parent_md5_verified,
            citation=source.citation,
        ),
        config_sha256_at_download=record.config.sha256,
    )


def reference_section(
    config: PipelineConfig, annotation: Mapping[str, object], path: Path | None
) -> Reference:
    pins = config.annotation
    fasta, gff3 = _reference_report(annotation, "fasta"), _reference_report(annotation, "gff3")
    files = [
        ReferenceFile(
            file_name=used.file_name,
            sha256=used.sha256,
            pinned_sha256=pin.sha256,
            matches_pinned_release_file=used.sha256 == pin.sha256,
        )
        for used, pin in ((fasta, pins.fasta), (gff3, pins.gff3))
    ]
    download: ReferenceDownloadFound | DownloadAbsent = DownloadAbsent(reason=NO_REFERENCE_DOWNLOAD)
    if path is not None:
        record = read_reference_record(path)
        listed = {entry.file_name: entry.sha256 for entry in record.files}
        for used in (fasta, gff3):
            if listed.get(used.file_name) != used.sha256:
                raise PipelineError(
                    f"the reference download record {path.name} does not list {used.file_name} "
                    f"with SHA-256 {used.sha256}"
                )
        download = ReferenceDownloadFound(
            retrieved_at=_utc(record.retrieved_at), source=record.source
        )
    note = None
    if not all(f.matches_pinned_release_file for f in files):
        note = (
            "At least one reference file differs from the release file pinned in the config. "
            "That is expected for the committed CI reference, which is a cut of the release; "
            "for any other run it means the pins and the files used disagree."
        )
    return Reference(
        ensembl_release=pins.ensembl_release,
        citation=pins.citation,
        fasta=files[0],
        gff3=files[1],
        download=download,
        note=note,
    )


def build_manifest(
    config: PipelineConfig,
    *,
    config_path: Path,
    vcf: Path,
    samples: Path,
    annotated: Path,
    reports: Mapping[str, Mapping[str, object]],
    download_record: Path | None,
    reference_record: Path | None,
    snakemake_version: str | None,
    run: Runner,
) -> Manifest:
    for path in (vcf, samples, annotated, config_path):
        if not path.is_file():
            raise PipelineError(f"input {path} does not exist")
    vcf_report, samples_report, annotation = (
        reports["vcf"],
        reports["samples"],
        reports["annotation"],
    )
    file_sha256 = sha256_of(vcf)
    if file_sha256 != _string(vcf_report, "input_sha256", "VCF validation"):
        # The reports must belong to this input, or the manifest would describe two runs.
        raise PipelineError("the VCF validation report was made for a different input file")
    table_sha256 = sha256_of(samples)
    if table_sha256 != _string(samples_report, "table_sha256", "sample table"):
        raise PipelineError("the sample table report was made for a different table")
    input_content = content_sha256(vcf)
    config_sha256 = sha256_of(config_path)
    region = config.region
    return Manifest(
        note=NOTE,
        parameters=Parameters(
            config_file=config_path.name,
            config_version=config.config_version,
            config_sha256=config_sha256,
            genome_build=config.dataset.genome_build,
            region=f"{region.contig}:{region.start}-{region.end}",
            filters=config.filters.model_dump(mode="json"),
            annotation_tool=config.annotation.tool,
            annotation_mode=config.annotation.mode,
        ),
        input_vcf=InputVcf(
            file_name=vcf.name,
            sha256=file_sha256,
            content_sha256=input_content,
            records=_integer(vcf_report, "record_count", "VCF validation"),
            samples=_integer(vcf_report, "sample_count", "VCF validation"),
        ),
        sample_table=FileHash(file_name=samples.name, sha256=table_sha256),
        download=download_section(download_record, input_content, config_sha256),
        reference=reference_section(config, annotation, reference_record),
        filtered_content_sha256=_string(annotation, "input_content_sha256", "annotation"),
        annotated_content_sha256=content_sha256(annotated),
        tool_versions=tool_versions(run, snakemake_version),
    )


def main(argv: Sequence[str] | None = None, *, run: Runner = run_command) -> int:
    parser = argparse.ArgumentParser(description="Write the provenance manifest of one run.")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--vcf", type=Path, required=True)
    parser.add_argument("--samples", type=Path, required=True, help="the sample table")
    parser.add_argument("--annotated", type=Path, required=True)
    parser.add_argument("--vcf-report", type=Path, required=True)
    parser.add_argument("--samples-report", type=Path, required=True)
    parser.add_argument("--annotation-report", type=Path, required=True)
    parser.add_argument("--download-record", type=Path, help="provenance.json of the VCF download")
    parser.add_argument("--reference-record", type=Path, help="provenance.json of the reference")
    parser.add_argument("--snakemake-version")
    parser.add_argument("--manifest", type=Path, required=True)
    arguments = parser.parse_args(argv)
    try:
        config = load_config(arguments.config)
        manifest = build_manifest(
            config,
            config_path=arguments.config,
            vcf=arguments.vcf,
            samples=arguments.samples,
            annotated=arguments.annotated,
            reports={
                "vcf": read_json(arguments.vcf_report),
                "samples": read_json(arguments.samples_report),
                "annotation": read_json(arguments.annotation_report),
            },
            download_record=arguments.download_record,
            reference_record=arguments.reference_record,
            snakemake_version=arguments.snakemake_version,
            run=run,
        )
        write_report(arguments.manifest, json.loads(manifest.model_dump_json()))
    except (ConfigError, PipelineError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
