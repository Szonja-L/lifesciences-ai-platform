"""Schema of `config/config.yaml`, the versioned configuration of the variant pipeline.

Every value that decides which bytes are downloaded and where they are written comes
from this file, so it is validated strictly: unknown keys, malformed checksums, an
oversized region or an output folder that git would track are all rejected.
"""

from pathlib import Path, PurePosixPath
from typing import Annotated, Literal, Self

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    PositiveInt,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

# chr22 is about 51 Mb, so this limit also rules out asking for a whole chromosome.
MAX_REGION_BP = 5_000_000

# Downloads may only go below this folder, which .gitignore excludes.
DATA_ROOT = ("data", "raw")

Md5 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
FileName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")]
HttpsUrl = Annotated[str, StringConstraints(pattern=r"^https://[A-Za-z0-9._/-]+[A-Za-z0-9_-]$")]
NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ConfigError(Exception):
    """The configuration file is missing, unreadable or invalid."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _check_relative(value: str) -> str:
    """A forward-slash relative path that cannot climb out of its parent."""
    parts = value.split("/")
    if "\\" in value or ":" in value or any(part in ("", ".", "..") for part in parts):
        raise ValueError("must be a relative path with forward slashes and no '.' or '..'")
    return value


class RemoteVcf(_Strict):
    name: FileName
    md5: Md5
    index_md5: Md5
    size_bytes: PositiveInt

    @property
    def index_name(self) -> str:
        return f"{self.name}.tbi"


class SampleMetadata(_Strict):
    file: str
    sha256: Sha256

    @field_validator("file")
    @classmethod
    def _relative_file(cls, value: str) -> str:
        return _check_relative(value)

    @property
    def name(self) -> str:
        return PurePosixPath(self.file).name


class Dataset(_Strict):
    collection: FileName
    collection_url: HttpsUrl
    folder: str
    genome_build: Literal["GRCh38"]
    manifest: FileName
    citation: NonEmpty
    vcf: RemoteVcf
    sample_metadata: SampleMetadata

    @field_validator("folder")
    @classmethod
    def _relative_folder(cls, value: str) -> str:
        return _check_relative(value)

    def folder_url(self, name: str) -> str:
        """URL of a file that sits in the call set folder."""
        return f"{self.collection_url}/{self.folder}/{name}"

    @property
    def vcf_url(self) -> str:
        return self.folder_url(self.vcf.name)

    @property
    def index_url(self) -> str:
        return self.folder_url(self.vcf.index_name)

    @property
    def manifest_url(self) -> str:
        return self.folder_url(self.manifest)

    @property
    def sample_metadata_url(self) -> str:
        return f"{self.collection_url}/{self.sample_metadata.file}"


class Region(_Strict):
    """A 1-based region with both ends included, as bcftools and tabix write it."""

    contig: Annotated[str, StringConstraints(pattern=r"^chr([1-9]|1[0-9]|2[0-2]|X)$")]
    start: PositiveInt
    end: PositiveInt
    expected_records: PositiveInt | None = None

    @model_validator(mode="after")
    def _bounded(self) -> Self:
        if self.end < self.start:
            raise ValueError("region end is before region start")
        length = self.end - self.start + 1
        if length > MAX_REGION_BP:
            raise ValueError(f"region is {length} bp long; the limit is {MAX_REGION_BP} bp")
        return self

    @property
    def locus(self) -> str:
        return f"{self.contig}:{self.start}-{self.end}"

    @property
    def slug(self) -> str:
        """The region as a file name."""
        return f"{self.contig}_{self.start}_{self.end}"


class PipelineConfig(_Strict):
    schema_version: Literal[1]
    config_version: Annotated[str, StringConstraints(pattern=r"^\d+\.\d+\.\d+$")]
    dataset: Dataset
    region: Region
    output_dir: str

    @field_validator("output_dir")
    @classmethod
    def _ignored_by_git(cls, value: str) -> str:
        _check_relative(value)
        if PurePosixPath(value).parts[: len(DATA_ROOT)] != DATA_ROOT:
            raise ValueError(f"must be below {'/'.join(DATA_ROOT)}/, which git ignores")
        return value

    @model_validator(mode="after")
    def _region_matches_file(self) -> Self:
        # The call set has one file per chromosome, with the contig in the file name.
        if f".{self.region.contig}." not in self.dataset.vcf.name:
            raise ValueError(
                f"region contig {self.region.contig} does not match the file "
                f"{self.dataset.vcf.name}"
            )
        return self


def load_config(path: Path) -> PipelineConfig:
    """Read and validate the YAML config. Every failure is a `ConfigError`."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"cannot read config {path}: {error}") from error
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ConfigError(f"config {path} is not valid YAML: {error}") from error
    try:
        return PipelineConfig.model_validate(data)
    except ValidationError as error:
        raise ConfigError(f"config {path} is invalid:\n{error}") from error
