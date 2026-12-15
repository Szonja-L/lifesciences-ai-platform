"""ORM models for ingested PDFs: one `documents` row, one `document_pages` row per page (ADR 0015).

Design notes:
- `sha256` is unique, so the same bytes are never stored twice and re-running an ingest
  changes nothing.
- A refused file (encrypted, not a PDF, ...) still gets a `documents` row with status
  `failed` and the reason, but no pages. A mostly scanned file is `unsupported` and keeps
  its pages, with `needs_ocr` set on the pages that have almost no text.
- `page_number` is the 1-indexed position of the page in the PDF file, not the page label
  printed by the journal.
- The PDF itself is not stored in the database. `filename` is how a later task finds it
  again (data/raw/corpus/ for the corpus).
"""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import CHAR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from lifesciences_platform.common.db import Base


class DocumentSource(StrEnum):
    CORPUS = "corpus"
    UPLOAD = "upload"


class DocumentStatus(StrEnum):
    INGESTED = "ingested"
    UNSUPPORTED = "unsupported"  # mostly scanned: no OCR in this project
    FAILED = "failed"  # refused: see ingestion_error


def _in_list_sql(column: str, values: list[str]) -> str:
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


class Document(Base):
    """One PDF, identified by the SHA-256 of its bytes."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            _in_list_sql("source", [s.value for s in DocumentSource]), name="source_allowed"
        ),
        CheckConstraint(
            _in_list_sql("status", [s.value for s in DocumentStatus]), name="status_allowed"
        ),
        CheckConstraint("size_bytes >= 0", name="size_bytes_non_negative"),
        CheckConstraint("page_count IS NULL OR page_count >= 0", name="page_count_non_negative"),
        # A reason is stored exactly when the file was not fully ingested.
        CheckConstraint(
            "(status = 'ingested') = (ingestion_error IS NULL)", name="error_matches_status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    source: Mapped[str] = mapped_column(String(16))
    pmcid: Mapped[str | None] = mapped_column(String(16), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(CHAR(64), unique=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    # Null when the file could not be read far enough to count its pages.
    page_count: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
    ingestion_error: Mapped[str | None] = mapped_column(Text)
    # Which parser and version produced the page text (provenance, for example "pymupdf 2.2").
    extractor: Mapped[str] = mapped_column(String(64))

    pages: Mapped[list["DocumentPage"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="DocumentPage.page_number",
    )


class DocumentPage(Base):
    """The text of one page, as extracted. Never edited afterwards."""

    __tablename__ = "document_pages"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "page_number", name="uq_document_pages_document_id_page_number"
        ),
        CheckConstraint("page_number >= 1", name="page_number_one_indexed"),
        # Postgres counts characters the way Python's len() does, so the two always agree.
        CheckConstraint("char_count = char_length(text)", name="char_count_matches_text"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    page_number: Mapped[int] = mapped_column(Integer)
    # Empty string when the page has no text layer; never null, never filled in.
    text: Mapped[str] = mapped_column(Text)
    char_count: Mapped[int] = mapped_column(Integer)
    needs_ocr: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    document: Mapped[Document] = relationship(back_populates="pages")
