"""Fetch the pinned PDFs, accept only exact matches, and record when each was retrieved.

The retrieval log lives next to the downloaded files (git-ignored): it describes this
machine's copy, whereas the manifest describes the corpus. A date that is not known is
stored as null, never guessed.
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from lifesciences_platform.documents.corpus.fetch import Fetcher, FetchError, https_fetch
from lifesciences_platform.documents.corpus.manifest import (
    Manifest,
    Paper,
    load_manifest,
    sha256_hex,
    write_bytes_atomically,
    write_text_atomically,
)

LOG_NAME = "retrieval_log.json"

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


class Retrieval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sha256: str
    source_url: str
    retrieved_at: datetime | None  # null: the file was already there, origin date unknown
    verified_at: datetime  # last time the checksum was confirmed


class RetrievalLog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    files: dict[str, Retrieval] = {}


def load_log(directory: Path) -> RetrievalLog:
    path = directory / LOG_NAME
    if not path.exists():
        return RetrievalLog()
    return RetrievalLog.model_validate_json(path.read_bytes())


def save_log(directory: Path, log: RetrievalLog) -> None:
    ordered = RetrievalLog(files=dict(sorted(log.files.items())))
    write_text_atomically(directory / LOG_NAME, ordered.model_dump_json(indent=2) + "\n")


@dataclass(frozen=True)
class Outcome:
    pmcid: str
    status: Literal["downloaded", "already present", "failed"]
    detail: str = ""


def download_paper(
    paper: Paper, directory: Path, log: RetrievalLog, fetch: Fetcher, now: Clock
) -> Outcome:
    path = directory / paper.filename
    detail = ""
    if path.exists():
        if sha256_hex(path.read_bytes()) == paper.sha256:
            previous = log.files.get(paper.filename)
            known = previous is not None and previous.sha256 == paper.sha256
            log.files[paper.filename] = Retrieval(
                sha256=paper.sha256,
                source_url=paper.pdf_url,
                retrieved_at=previous.retrieved_at if previous and known else None,
                verified_at=now(),
            )
            return Outcome(paper.pmcid, "already present")
        # Keep the file for inspection, but out of the way of anything that reads *.pdf.
        path.replace(path.with_name(path.name + ".rejected"))
        log.files.pop(paper.filename, None)
        detail = "the earlier local copy did not match and was renamed to .rejected; "

    try:
        content = fetch(paper.pdf_url, paper.size_bytes)
    except FetchError as error:
        return Outcome(paper.pmcid, "failed", f"{detail}{error}")
    actual = sha256_hex(content)
    if actual != paper.sha256:
        return Outcome(
            paper.pmcid,
            "failed",
            f"{detail}checksum mismatch: expected {paper.sha256}, got {actual} "
            f"({len(content)} bytes). The file was not saved.",
        )
    write_bytes_atomically(path, content)
    retrieved_at = now()
    log.files[paper.filename] = Retrieval(
        sha256=actual, source_url=paper.pdf_url, retrieved_at=retrieved_at, verified_at=retrieved_at
    )
    return Outcome(paper.pmcid, "downloaded", detail.removesuffix("; "))


def download_corpus(
    manifest: Manifest,
    directory: Path,
    fetch: Fetcher,
    now: Clock = utc_now,
    report: Callable[[Outcome], None] = lambda outcome: None,
) -> list[Outcome]:
    """Try every paper; one failure does not stop the others."""
    directory.mkdir(parents=True, exist_ok=True)
    log = load_log(directory)
    outcomes = []
    for paper in manifest.papers:
        outcome = download_paper(paper, directory, log, fetch, now)
        save_log(directory, log)  # after every paper, so an interrupted run keeps its record
        report(outcome)
        outcomes.append(outcome)
    return outcomes


def main(
    argv: Sequence[str] | None = None, *, root: Path = Path(), fetch: Fetcher = https_fetch
) -> int:
    parser = argparse.ArgumentParser(description="Download the pinned CC BY paper corpus.")
    parser.add_argument("--manifest", type=Path, default=root / "data/corpus/manifest.json")
    parser.add_argument("--out", type=Path, default=root / "data/raw/corpus")
    arguments = parser.parse_args(argv)

    try:
        manifest = load_manifest(arguments.manifest)
        load_log(arguments.out)  # fail before downloading if the existing log is damaged
    except (OSError, ValidationError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    def report(outcome: Outcome) -> None:
        print(f"{outcome.pmcid}: {outcome.status} {outcome.detail}".rstrip(), flush=True)

    outcomes = download_corpus(manifest, arguments.out, fetch, report=report)
    failed = sum(outcome.status == "failed" for outcome in outcomes)
    print(f"{len(outcomes) - failed} of {len(outcomes)} files verified in {arguments.out}")
    return 1 if failed else 0
