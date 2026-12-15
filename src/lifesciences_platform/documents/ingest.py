"""Store a PDF as a `documents` row plus one `document_pages` row per page (ADR 0015).

Idempotent: the SHA-256 of the bytes identifies a document, so ingesting the same bytes again
returns the stored result and changes nothing. A document and its pages are written in one
transaction, so there are no half-ingested documents.
"""

import hashlib
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from lifesciences_platform.documents.models import (
    Document,
    DocumentPage,
    DocumentSource,
    DocumentStatus,
)
from lifesciences_platform.documents.pdf_text import (
    MAX_PDF_BYTES,
    ExtractedPdf,
    Refusal,
    extract_pdf,
    extractor_name,
)


@dataclass(frozen=True)
class IngestOutcome:
    document_id: uuid.UUID
    status: DocumentStatus
    created: bool  # False: these bytes were already stored, nothing was written
    page_count: int | None
    needs_ocr_pages: int
    error: str | None


def ingest_pdf(
    session: Session,
    content: bytes,
    *,
    source: DocumentSource,
    filename: str,
    pmcid: str | None = None,
    max_bytes: int = MAX_PDF_BYTES,
) -> IngestOutcome:
    """Commit the document and its pages, or return what is already stored for these bytes."""
    sha256 = hashlib.sha256(content).hexdigest()
    if (existing := _find(session, sha256)) is not None:
        return _outcome(session, existing, created=False)

    document = _build_document(content, sha256, source, filename, pmcid, max_bytes)
    session.add(document)
    try:
        session.commit()
    except IntegrityError:
        # Another process stored the same bytes between the lookup and the insert.
        session.rollback()
        if (existing := _find(session, sha256)) is None:
            raise
        return _outcome(session, existing, created=False)
    return _outcome(session, document, created=True)


def _find(session: Session, sha256: str) -> Document | None:
    return session.scalars(select(Document).where(Document.sha256 == sha256)).one_or_none()


def _build_document(
    content: bytes,
    sha256: str,
    source: DocumentSource,
    filename: str,
    pmcid: str | None,
    max_bytes: int,
) -> Document:
    result = extract_pdf(content, max_bytes=max_bytes)
    document = Document(
        source=source.value,
        pmcid=pmcid,
        filename=filename,
        sha256=sha256,
        size_bytes=len(content),
        extractor=extractor_name(),
    )
    if isinstance(result, Refusal):
        document.status = DocumentStatus.FAILED.value
        document.ingestion_error = result.reason
        return document
    _fill_from_extraction(document, result)
    return document


def _fill_from_extraction(document: Document, result: ExtractedPdf) -> None:
    document.page_count = len(result.pages)
    document.pages = [
        DocumentPage(
            page_number=page.number,
            text=page.text,
            char_count=page.char_count,
            needs_ocr=page.needs_ocr,
        )
        for page in result.pages
    ]
    if result.is_unsupported:
        document.status = DocumentStatus.UNSUPPORTED.value
        document.ingestion_error = (
            f"{result.needs_ocr_pages} of {len(result.pages)} pages have almost no text; "
            "scanned documents need OCR, which is not supported"
        )
    else:
        document.status = DocumentStatus.INGESTED.value


def _outcome(session: Session, document: Document, *, created: bool) -> IngestOutcome:
    flagged = session.scalar(
        select(func.count())
        .select_from(DocumentPage)
        .where(DocumentPage.document_id == document.id, DocumentPage.needs_ocr.is_(True))
    )
    return IngestOutcome(
        document_id=document.id,
        status=DocumentStatus(document.status),
        created=created,
        page_count=document.page_count,
        needs_ocr_pages=flagged or 0,
        error=document.ingestion_error,
    )
