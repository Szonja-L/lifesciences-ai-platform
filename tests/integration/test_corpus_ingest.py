"""The corpus command on synthetic papers and a throwaway folder; no real corpus PDF."""

import hashlib
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Connection, func, select
from sqlalchemy.orm import Session, sessionmaker

from lifesciences_platform.documents.corpus.ingest_corpus import ingest_corpus, main
from lifesciences_platform.documents.corpus.ingestion_report import load_stats
from lifesciences_platform.documents.corpus.manifest import (
    Manifest,
    Paper,
    article_url_for,
    pdf_url_for,
)
from lifesciences_platform.documents.models import Document, DocumentPage

pytestmark = pytest.mark.db

MakePdf = Callable[..., bytes]  # the `make_pdf` fixture in tests/conftest.py
TEXT = "Gene expression was quantified by sequencing of leaf tissue in three replicates. " * 2


def paper_for(number: int, content: bytes, **changes: Any) -> Paper:
    pmcid = f"PMC99910{number:04d}"
    fields: dict[str, Any] = {
        "pmcid": pmcid,
        "version": 1,
        "doi": f"10.5555/ingest.{number}",
        "title": "Synthetic study",
        "authors": ["Ada Example"],
        "journal": "Synthetic Journal",
        "year": 2023,
        "topic": "synthetic-topic",
        "licence": "CC BY 4.0",
        "licence_url": "https://creativecommons.org/licenses/by/4.0/",
        "crossref_licence": "cc-by",
        "licence_checked_on": date(2026, 1, 5),
        "article_url": article_url_for(pmcid),
        "pdf_url": pdf_url_for(pmcid, 1),
        "pdf_md5": hashlib.md5(content, usedforsecurity=False).hexdigest(),
        "sha256": hashlib.sha256(content).hexdigest(),
        "size_bytes": len(content),
        "pinned_on": date(2026, 1, 5),
    }
    return Paper(**(fields | changes))


@pytest.fixture
def sessions(db_connection: Connection) -> sessionmaker[Session]:
    return sessionmaker(bind=db_connection, join_transaction_mode="create_savepoint")


def count(session: Session, model: type[Document] | type[DocumentPage]) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def test_verified_files_are_ingested_and_rerunning_changes_nothing(
    sessions: sessionmaker[Session], make_pdf: MakePdf, tmp_path: Path
) -> None:
    contents = [make_pdf([f"Paper {n}. {TEXT}", TEXT]) for n in (1, 2)]
    papers = [paper_for(n, content) for n, content in enumerate(contents, start=1)]
    for paper, content in zip(papers, contents, strict=True):
        (tmp_path / paper.filename).write_bytes(content)
    manifest = Manifest(papers=papers)
    with sessions() as session:
        documents_before, pages_before = count(session, Document), count(session, DocumentPage)

    first = ingest_corpus(manifest, tmp_path, sessions)
    second = ingest_corpus(manifest, tmp_path, sessions)

    assert [(o.status, o.detail) for o in first] == [("ingested", "2 pages, 0 need OCR")] * 2
    assert [o.status for o in second] == ["already ingested"] * 2
    with sessions() as session:
        assert count(session, Document) == documents_before + 2
        assert count(session, DocumentPage) == pages_before + 4
        stored = session.scalars(
            select(Document).where(Document.pmcid.in_([p.pmcid for p in papers]))
        ).all()
        assert {(d.source, d.filename) for d in stored} == {
            ("corpus", paper.filename) for paper in papers
        }


def test_file_with_the_wrong_checksum_is_not_ingested(
    sessions: sessionmaker[Session], make_pdf: MakePdf, tmp_path: Path
) -> None:
    pinned = make_pdf([TEXT])
    paper = paper_for(3, pinned)
    (tmp_path / paper.filename).write_bytes(make_pdf(["A different file. " + TEXT]))

    [outcome] = ingest_corpus(Manifest(papers=[paper]), tmp_path, sessions)

    assert outcome.status == "not verified"
    assert "checksum" in outcome.detail
    assert outcome.is_problem
    with sessions() as session:
        assert (
            session.scalars(select(Document).where(Document.pmcid == paper.pmcid)).first() is None
        )


def test_missing_file_is_reported_and_does_not_stop_the_others(
    sessions: sessionmaker[Session], make_pdf: MakePdf, tmp_path: Path
) -> None:
    present, absent = make_pdf([TEXT]), make_pdf(["Never downloaded. " + TEXT])
    papers = [paper_for(4, absent), paper_for(5, present)]
    (tmp_path / papers[1].filename).write_bytes(present)

    outcomes = ingest_corpus(Manifest(papers=papers), tmp_path, sessions)

    assert [o.status for o in outcomes] == ["not verified", "ingested"]
    assert "cannot read" in outcomes[0].detail


def test_pinned_file_that_is_not_a_readable_pdf_is_reported_as_failed(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    content = b"%PDF-1.7 matches the manifest but is not a document"
    paper = paper_for(6, content)
    (tmp_path / paper.filename).write_bytes(content)

    [outcome] = ingest_corpus(Manifest(papers=[paper]), tmp_path, sessions)

    assert outcome.status == "failed"
    assert outcome.is_problem


def test_a_scanned_paper_is_reported_as_unsupported(
    sessions: sessionmaker[Session], make_pdf: MakePdf, tmp_path: Path
) -> None:
    content = make_pdf(["", "", ""])
    paper = paper_for(7, content)
    (tmp_path / paper.filename).write_bytes(content)

    [outcome] = ingest_corpus(Manifest(papers=[paper]), tmp_path, sessions)

    assert outcome.status == "unsupported"
    assert outcome.is_problem


def test_command_exits_2_when_the_manifest_cannot_be_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--manifest", str(tmp_path / "missing.json"), "--dir", str(tmp_path)])

    assert code == 2
    assert "error:" in capsys.readouterr().err


def test_report_statistics_come_from_the_stored_pages(
    session: Session, sessions: sessionmaker[Session], make_pdf: MakePdf, tmp_path: Path
) -> None:
    content = make_pdf([TEXT, ""])
    paper = paper_for(8, content)
    (tmp_path / paper.filename).write_bytes(content)
    ingest_corpus(Manifest(papers=[paper]), tmp_path, sessions)
    # A ligature cannot be drawn with the built-in test font, so one is stored directly.
    stored = session.scalars(select(Document).where(Document.pmcid == paper.pmcid)).one()
    page = stored.pages[0]
    page.text = "ofﬁce ﬂow"
    page.char_count = len(page.text)
    session.flush()

    [stat] = [s for s in load_stats(session) if s.pmcid == paper.pmcid]

    assert (stat.status, stat.filename) == ("ingested", paper.filename)
    assert [(p.number, p.needs_ocr) for p in stat.pages] == [(1, False), (2, True)]
    assert stat.pages[0].char_count == len("ofﬁce ﬂow")
    assert stat.ligature_chars == 2
