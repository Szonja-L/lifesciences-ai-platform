"""Page text for the label tools, read from the real `document_pages` table (task 2.5).

The documents are synthetic and written straight into the tables, inside the rolled-back
transaction from tests/conftest.py. The check that matters: page numbers and text come back
exactly as stored, so offsets in the labels refer to what the database holds.
"""

import hashlib

import pytest
from sqlalchemy.orm import Session

from lifesciences_platform.documents.labelling.build import check_paper
from lifesciences_platform.documents.labelling.pages import DbPageSource, PageSourceError
from lifesciences_platform.documents.labelling.template import write_template
from lifesciences_platform.documents.models import Document, DocumentPage

pytestmark = pytest.mark.db

PAGES = [
    "Synthetic page one\nwith  two spaces and \N{LATIN SMALL LIGATURE FI} a ligature",
    "",
    "Synthetic page three",
]


def add_document(
    session: Session,
    pmcid: str | None = "PMC0000007",
    pages: list[str] = PAGES,
    status: str = "ingested",
    salt: str = "",
) -> None:
    session.add(
        Document(
            source="corpus",
            pmcid=pmcid,
            filename=f"{pmcid}.pdf",
            sha256=hashlib.sha256(repr((pmcid, pages, status, salt)).encode()).hexdigest(),
            size_bytes=1000,
            page_count=len(pages),
            status=status,
            ingestion_error=None if status == "ingested" else "synthetic reason",
            extractor="test",
            pages=[
                DocumentPage(page_number=n, text=text, char_count=len(text))
                for n, text in enumerate(pages, start=1)
            ],
        )
    )
    session.commit()


def test_pages_come_back_in_order_exactly_as_stored(session: Session) -> None:
    add_document(session)
    assert DbPageSource(session).page_texts("PMC0000007") == PAGES


def test_an_unknown_paper_gives_none(session: Session) -> None:
    assert DbPageSource(session).page_texts("PMC404") is None


def test_a_paper_that_was_not_ingested_gives_none(session: Session) -> None:
    add_document(session, pmcid="PMC0000008", status="failed", pages=[])
    assert DbPageSource(session).page_texts("PMC0000008") is None


def test_two_documents_with_one_pmcid_are_refused(session: Session) -> None:
    add_document(session, salt="a")
    add_document(session, salt="b")
    with pytest.raises(PageSourceError, match="expected one"):
        DbPageSource(session).page_texts("PMC0000007")


def test_the_template_holds_page_one_exactly_as_the_database_does(
    session: Session, tmp_path_factory: pytest.TempPathFactory
) -> None:
    add_document(session)
    pages = DbPageSource(session).page_texts("PMC0000007")
    assert pages is not None
    folder = tmp_path_factory.mktemp("labels") / "PMC0000007"
    write_template(folder, pages)
    assert (folder / "abstract_page.txt").read_bytes() == PAGES[0].encode("utf-8")


def test_a_paper_checked_against_the_database_reports_its_problems(
    session: Session, tmp_path_factory: pytest.TempPathFactory
) -> None:
    add_document(session)
    folder = tmp_path_factory.mktemp("labels") / "PMC0000007"
    pages = DbPageSource(session).page_texts("PMC0000007")
    assert pages is not None
    write_template(folder, pages)
    outcome = check_paper("PMC0000007", folder, DbPageSource(session))
    assert outcome.state == "problems"
    assert {problem.code for _, problem in outcome.problems} >= {"bad_status", "no_rows"}
