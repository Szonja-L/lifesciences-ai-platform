"""The pinned corpus manifest (`data/corpus/manifest.json`).

Loading it validates it, so a hand-edited or tampered entry (wrong licence, odd download
address, malformed checksum) is refused before anything is fetched.
"""

import hashlib
from collections import Counter
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

PMC_BUCKET_URL = "https://pmc-oa-opendata.s3.amazonaws.com"
PMC_ARTICLE_URL = "https://pmc.ncbi.nlm.nih.gov/articles"

PMCID_PATTERN = r"^PMC[1-9]\d*$"
TOPIC_PATTERN = r"^[a-z][a-z0-9-]*$"
CC_BY_URL_PATTERN = r"^https://creativecommons\.org/licenses/by/\d\.\d/$"

MAX_PDF_BYTES = 20 * 1024 * 1024


def pdf_url_for(pmcid: str, version: int) -> str:
    return f"{PMC_BUCKET_URL}/{pmcid}.{version}/{pmcid}.{version}.pdf"


def article_url_for(pmcid: str) -> str:
    return f"{PMC_ARTICLE_URL}/{pmcid}/"


def sha256_hex(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class Paper(BaseModel):
    """One pinned paper. Every field comes from a source response, none is typed by hand."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    pmcid: str = Field(pattern=PMCID_PATTERN)
    version: int = Field(ge=1)
    doi: str = Field(pattern=r"^10\.\d{4,9}/\S+$")
    title: str = Field(min_length=1)
    authors: list[str] = Field(min_length=1)
    journal: str = Field(min_length=1)
    year: int = Field(ge=1900, le=2100)
    topic: str = Field(pattern=TOPIC_PATTERN)
    licence: str = Field(pattern=r"^CC BY \d\.\d$")
    licence_url: str = Field(pattern=CC_BY_URL_PATTERN)
    # What the DOI registry said when the licence was checked.
    crossref_licence: Literal["cc-by", "not stated"]
    licence_checked_on: date
    article_url: str
    pdf_url: str
    pdf_md5: str = Field(pattern=r"^[0-9a-f]{32}$")  # as published by PMC
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")  # computed here; what downloads must match
    size_bytes: int = Field(gt=0, le=MAX_PDF_BYTES)
    pinned_on: date  # when this checksum was first recorded

    @model_validator(mode="after")
    def addresses_match_the_id(self) -> Self:
        # The file name and download address are derived from the id, so neither can be
        # pointed somewhere else by editing the manifest.
        if self.pdf_url != pdf_url_for(self.pmcid, self.version):
            raise ValueError(f"{self.pmcid}: pdf_url does not match the PMC id and version")
        if self.article_url != article_url_for(self.pmcid):
            raise ValueError(f"{self.pmcid}: article_url does not match the PMC id")
        if self.licence_url.split("/")[-2] != self.licence.removeprefix("CC BY "):
            raise ValueError(f"{self.pmcid}: licence and licence_url name different versions")
        return self

    @property
    def filename(self) -> str:
        return f"{self.pmcid}.{self.version}.pdf"


def duplicates(values: Iterable[str]) -> list[str]:
    return sorted(value for value, count in Counter(values).items() if count > 1)


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    papers: list[Paper] = Field(min_length=1)

    @model_validator(mode="after")
    def no_paper_twice(self) -> Self:
        for name, values in (
            ("PMC id", [paper.pmcid for paper in self.papers]),
            ("DOI", [paper.doi.lower() for paper in self.papers]),
            ("checksum", [paper.sha256 for paper in self.papers]),
        ):
            if repeated := duplicates(values):
                raise ValueError(f"duplicate {name}: {', '.join(repeated)}")
        return self


def load_manifest(path: Path) -> Manifest:
    """Raise OSError if the file cannot be read, pydantic.ValidationError if it is invalid."""
    return Manifest.model_validate_json(path.read_bytes())


def write_text_atomically(path: Path, text: str) -> None:
    """Replace `path` in one step, so an interrupted run never leaves half a file."""
    write_bytes_atomically(path, text.encode("utf-8"))


def write_bytes_atomically(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".part")
    temporary.write_bytes(content)
    temporary.replace(path)
