"""Ingest the downloaded corpus PDFs into the database, after checking each against the manifest.

A file that is missing, or whose SHA-256 differs from the manifest, is reported and not
ingested: its bytes are not the paper the manifest names. Running the command again changes
nothing (ADR 0015).
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import ValidationError
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from lifesciences_platform.common.config import get_settings
from lifesciences_platform.common.db import (
    DatabaseNotConfiguredError,
    create_db_engine,
    create_session_factory,
)
from lifesciences_platform.documents.corpus.manifest import (
    Manifest,
    Paper,
    load_manifest,
    sha256_hex,
)
from lifesciences_platform.documents.ingest import ingest_pdf
from lifesciences_platform.documents.models import DocumentSource, DocumentStatus

Status = Literal["ingested", "already ingested", "unsupported", "failed", "not verified"]


@dataclass(frozen=True)
class CorpusOutcome:
    pmcid: str
    status: Status
    detail: str = ""

    @property
    def is_problem(self) -> bool:
        return self.status in ("unsupported", "failed", "not verified")


def ingest_paper(paper: Paper, directory: Path, sessions: sessionmaker[Session]) -> CorpusOutcome:
    path = directory / paper.filename
    try:
        content = path.read_bytes()
    except OSError as error:
        return CorpusOutcome(
            paper.pmcid, "not verified", f"cannot read {path.name} ({error.strerror})"
        )
    if sha256_hex(content) != paper.sha256:
        return CorpusOutcome(
            paper.pmcid, "not verified", "checksum differs from the manifest; not ingested"
        )

    with sessions() as session:
        outcome = ingest_pdf(
            session,
            content,
            source=DocumentSource.CORPUS,
            filename=paper.filename,
            pmcid=paper.pmcid,
        )
    if outcome.status is DocumentStatus.FAILED:
        return CorpusOutcome(paper.pmcid, "failed", outcome.error or "")
    if outcome.status is DocumentStatus.UNSUPPORTED:
        return CorpusOutcome(paper.pmcid, "unsupported", outcome.error or "")
    summary = f"{outcome.page_count} pages, {outcome.needs_ocr_pages} need OCR"
    return CorpusOutcome(
        paper.pmcid, "ingested" if outcome.created else "already ingested", summary
    )


def ingest_corpus(
    manifest: Manifest,
    directory: Path,
    sessions: sessionmaker[Session],
    report: Callable[[CorpusOutcome], None] = lambda outcome: None,
) -> list[CorpusOutcome]:
    """Try every paper; one problem does not stop the others."""
    outcomes = []
    for paper in manifest.papers:
        outcome = ingest_paper(paper, directory, sessions)
        report(outcome)
        outcomes.append(outcome)
    return outcomes


def database_problem(engine: Engine) -> str | None:
    """A sentence saying why the database cannot be used, or None when it can."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            has_tables = inspect(connection).has_table("documents")
    except OperationalError:
        return "PostgreSQL is not reachable at DATABASE_URL (is the container running?)"
    if not has_tables:
        return "the documents table does not exist: run `alembic upgrade head` first"
    return None


def main(argv: Sequence[str] | None = None, *, root: Path = Path()) -> int:
    parser = argparse.ArgumentParser(description="Ingest the downloaded paper corpus.")
    parser.add_argument("--manifest", type=Path, default=root / "data/corpus/manifest.json")
    parser.add_argument("--dir", type=Path, default=root / "data/raw/corpus")
    arguments = parser.parse_args(argv)

    try:
        manifest = load_manifest(arguments.manifest)
        engine = create_db_engine(get_settings())
    except (OSError, ValidationError, DatabaseNotConfiguredError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    try:
        if (problem := database_problem(engine)) is not None:
            print(f"error: {problem}", file=sys.stderr)
            return 2

        def report(outcome: CorpusOutcome) -> None:
            print(f"{outcome.pmcid}: {outcome.status} {outcome.detail}".rstrip(), flush=True)

        outcomes = ingest_corpus(manifest, arguments.dir, create_session_factory(engine), report)
    finally:
        engine.dispose()
    problems = sum(outcome.is_problem for outcome in outcomes)
    print(f"{len(outcomes) - problems} of {len(outcomes)} papers ingested or already ingested")
    return 1 if problems else 0
