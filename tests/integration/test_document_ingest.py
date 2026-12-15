"""Ingesting synthetic PDFs into the real database, and the constraints on the new tables.

Each test is rolled back (tests/conftest.py). The database may already hold the real corpus,
so tests compare counts before and after instead of expecting empty tables.
"""

import hashlib
from collections.abc import Callable

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from lifesciences_platform.documents import ingest as ingest_module
from lifesciences_platform.documents.ingest import ingest_pdf
from lifesciences_platform.documents.models import (
    Document,
    DocumentPage,
    DocumentSource,
    DocumentStatus,
)

pytestmark = pytest.mark.db

MakePdf = Callable[..., bytes]  # the `make_pdf` fixture in tests/conftest.py
TEXT = "Chlorophyll fluorescence was recorded after dark adaptation of the leaves. " * 2


def count(session: Session, model: type[Document] | type[DocumentPage]) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def test_text_pdf_is_stored_with_one_row_per_page(session: Session, make_pdf: MakePdf) -> None:
    content = make_pdf([f"First page. {TEXT}", f"Second page. {TEXT}"])

    outcome = ingest_pdf(
        session,
        content,
        source=DocumentSource.CORPUS,
        filename="PMC999000001.1.pdf",
        pmcid="PMC999000001",
    )

    assert outcome.created
    assert (outcome.status, outcome.page_count, outcome.needs_ocr_pages, outcome.error) == (
        DocumentStatus.INGESTED,
        2,
        0,
        None,
    )
    session.expire_all()
    document = session.get(Document, outcome.document_id)
    assert document is not None
    assert document.sha256 == hashlib.sha256(content).hexdigest()
    assert (document.source, document.pmcid, document.filename) == (
        "corpus",
        "PMC999000001",
        "PMC999000001.1.pdf",
    )
    assert document.size_bytes == len(content)
    assert document.extractor.startswith("pymupdf ")
    assert document.created_at.tzinfo is not None
    assert [page.page_number for page in document.pages] == [1, 2]
    assert document.pages[0].text.startswith("First page.")
    assert document.pages[1].text.startswith("Second page.")
    assert all(page.char_count == len(page.text) for page in document.pages)


def test_ingesting_the_same_bytes_again_changes_nothing(
    session: Session, make_pdf: MakePdf
) -> None:
    content = make_pdf([TEXT, TEXT])
    first = ingest_pdf(session, content, source=DocumentSource.UPLOAD, filename="a.pdf")
    documents_before = count(session, Document)
    pages_before = count(session, DocumentPage)

    # Even under another name and source: the bytes identify the document.
    second = ingest_pdf(session, content, source=DocumentSource.CORPUS, filename="b.pdf")

    assert not second.created
    assert second.document_id == first.document_id
    assert second.page_count == 2
    assert count(session, Document) == documents_before
    assert count(session, DocumentPage) == pages_before


def test_encrypted_pdf_is_stored_as_failed_with_the_reason_and_no_pages(
    session: Session, make_pdf: MakePdf
) -> None:
    content = make_pdf([TEXT], password="secret")
    pages_before = count(session, DocumentPage)

    outcome = ingest_pdf(session, content, source=DocumentSource.UPLOAD, filename="locked.pdf")

    assert outcome.created
    assert outcome.status is DocumentStatus.FAILED
    assert outcome.error is not None
    assert "encrypted" in outcome.error
    assert outcome.page_count is None
    assert count(session, DocumentPage) == pages_before
    again = ingest_pdf(session, content, source=DocumentSource.UPLOAD, filename="locked.pdf")
    assert not again.created
    assert again.status is DocumentStatus.FAILED


def test_file_that_is_not_a_pdf_is_stored_as_failed(session: Session) -> None:
    outcome = ingest_pdf(
        session, b"<html>not a pdf</html>", source=DocumentSource.UPLOAD, filename="x.pdf"
    )

    assert outcome.status is DocumentStatus.FAILED
    assert outcome.error is not None
    assert "not a PDF" in outcome.error


def test_file_above_the_size_limit_is_stored_as_failed(session: Session, make_pdf: MakePdf) -> None:
    content = make_pdf([TEXT])

    outcome = ingest_pdf(
        session,
        content,
        source=DocumentSource.UPLOAD,
        filename="big.pdf",
        max_bytes=len(content) - 1,
    )

    assert outcome.status is DocumentStatus.FAILED
    assert outcome.error is not None
    assert "larger than the limit" in outcome.error


def test_mostly_scanned_pdf_is_unsupported_but_keeps_its_pages(
    session: Session, make_pdf: MakePdf
) -> None:
    content = make_pdf(["", "", TEXT])

    outcome = ingest_pdf(session, content, source=DocumentSource.UPLOAD, filename="scan.pdf")

    assert outcome.status is DocumentStatus.UNSUPPORTED
    assert outcome.page_count == 3
    assert outcome.needs_ocr_pages == 2
    assert outcome.error is not None
    assert "2 of 3 pages" in outcome.error
    session.expire_all()
    document = session.get(Document, outcome.document_id)
    assert document is not None
    assert [(page.page_number, page.needs_ocr) for page in document.pages] == [
        (1, True),
        (2, True),
        (3, False),
    ]
    assert document.pages[0].text == ""
    assert document.pages[0].char_count == 0


def test_a_lost_race_returns_the_stored_document(
    session: Session, make_pdf: MakePdf, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another process stored the same bytes between the lookup and the insert."""
    content = make_pdf([TEXT])
    stored = ingest_pdf(session, content, source=DocumentSource.UPLOAD, filename="a.pdf")
    real_find = ingest_module._find
    calls: list[str] = []

    def blind_the_first_time(db_session: Session, sha256: str) -> Document | None:
        calls.append(sha256)
        return None if len(calls) == 1 else real_find(db_session, sha256)

    monkeypatch.setattr(ingest_module, "_find", blind_the_first_time)
    documents_before = count(session, Document)

    outcome = ingest_pdf(session, content, source=DocumentSource.UPLOAD, filename="a.pdf")

    assert len(calls) == 2
    assert not outcome.created
    assert outcome.document_id == stored.document_id
    assert count(session, Document) == documents_before


# ---------------------------------------------------------------- constraints


def make_document(**changes: object) -> Document:
    fields: dict[str, object] = {
        "source": "upload",
        "filename": "x.pdf",
        "sha256": hashlib.sha256(b"constraint test").hexdigest(),
        "size_bytes": 10,
        "page_count": 1,
        "status": "ingested",
        "extractor": "pymupdf test",
    }
    return Document(**(fields | changes))


def test_document_status_and_error_must_agree(session: Session) -> None:
    session.add(make_document(status="ingested", ingestion_error="but there is a reason"))
    with pytest.raises(IntegrityError, match="ck_documents_error_matches_status"):
        session.flush()


def test_a_failed_document_must_say_why(session: Session) -> None:
    session.add(make_document(status="failed", ingestion_error=None))
    with pytest.raises(IntegrityError, match="ck_documents_error_matches_status"):
        session.flush()


def test_unknown_status_and_source_are_rejected(session: Session) -> None:
    session.add(make_document(status="pending", ingestion_error="x"))
    with pytest.raises(IntegrityError, match="ck_documents_status_allowed"):
        session.flush()
    session.rollback()
    session.add(make_document(source="email"))
    with pytest.raises(IntegrityError, match="ck_documents_source_allowed"):
        session.flush()


def test_same_checksum_cannot_be_stored_twice(session: Session) -> None:
    session.add(make_document())
    session.flush()
    session.add(make_document(filename="other.pdf"))
    with pytest.raises(IntegrityError, match="uq_documents_sha256"):
        session.flush()


def test_page_number_is_unique_per_document_and_one_indexed(session: Session) -> None:
    document = make_document()
    document.pages = [DocumentPage(page_number=1, text="a", char_count=1)]
    session.add(document)
    session.flush()
    session.add(DocumentPage(document_id=document.id, page_number=1, text="b", char_count=1))
    with pytest.raises(IntegrityError, match="uq_document_pages_document_id_page_number"):
        session.flush()
    session.rollback()
    document = make_document()
    document.pages = [DocumentPage(page_number=0, text="a", char_count=1)]
    session.add(document)
    with pytest.raises(IntegrityError, match="ck_document_pages_page_number_one_indexed"):
        session.flush()


def test_char_count_must_match_the_text(session: Session) -> None:
    document = make_document()
    document.pages = [DocumentPage(page_number=1, text="four", char_count=5)]
    session.add(document)
    with pytest.raises(IntegrityError, match="ck_document_pages_char_count_matches_text"):
        session.flush()


def test_char_count_counts_characters_not_bytes(session: Session) -> None:
    document = make_document()
    text = "CO₂ °C α"  # noqa: RUF001  (multi-byte characters)
    document.pages = [DocumentPage(page_number=1, text=text, char_count=len(text))]
    session.add(document)

    session.flush()  # no error: Python len() and Postgres char_length() agree


def test_deleting_a_document_deletes_its_pages(session: Session) -> None:
    document = make_document()
    document.pages = [DocumentPage(page_number=1, text="a", char_count=1)]
    session.add(document)
    session.flush()
    document_id = document.id

    session.execute(delete(Document).where(Document.id == document_id))

    remaining = session.scalar(
        select(func.count())
        .select_from(DocumentPage)
        .where(DocumentPage.document_id == document_id)
    )
    assert remaining == 0
