"""Where the label tools get the stored page text: the database, or a JSON file.

Offsets and page numbers in labels refer to `document_pages` (ADR 0015): 1-based PDF
position, text exactly as extracted. The database is the source of truth. The JSON source
exists so the committed synthetic example and the unit tests run without a database.
"""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from lifesciences_platform.documents.models import Document, DocumentPage, DocumentStatus


class PageSourceError(RuntimeError):
    """The stored pages cannot be used. Never quotes the document."""


class PageSource(Protocol):
    def page_texts(self, pmcid: str) -> list[str] | None:
        """Texts of pages 1..n in order, or None when the paper is not available."""
        ...


class JsonPageSource:
    """`{"<id>": ["text of page 1", "text of page 2", ...]}` read from a file."""

    def __init__(self, path: Path):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise PageSourceError("the pages JSON file cannot be read") from error
        if not isinstance(data, dict) or not all(
            isinstance(pages, list) and all(isinstance(page, str) for page in pages)
            for pages in data.values()
        ):
            raise PageSourceError("the pages JSON must map an id to a list of page texts")
        self._pages: dict[str, list[str]] = data

    def page_texts(self, pmcid: str) -> list[str] | None:
        return self._pages.get(pmcid)


class DbPageSource:
    """Pages of an ingested corpus paper, read from `document_pages`."""

    def __init__(self, session: Session):
        self._session = session

    def page_texts(self, pmcid: str) -> list[str] | None:
        documents: Sequence[Document] = self._session.scalars(
            select(Document).where(Document.pmcid == pmcid)
        ).all()
        if not documents:
            return None
        if len(documents) > 1:
            raise PageSourceError(f"{pmcid} has {len(documents)} documents; expected one")
        document = documents[0]
        if document.status != DocumentStatus.INGESTED:
            return None
        pages = self._session.execute(
            select(DocumentPage.page_number, DocumentPage.text)
            .where(DocumentPage.document_id == document.id)
            .order_by(DocumentPage.page_number)
        ).all()
        if [number for number, _ in pages] != list(range(1, len(pages) + 1)):
            raise PageSourceError(f"{pmcid} has page numbers that are not 1..n")
        return [text for _, text in pages]
