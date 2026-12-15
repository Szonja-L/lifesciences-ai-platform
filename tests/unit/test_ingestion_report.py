"""The ingestion report is computed from page statistics; no database needed here."""

from datetime import date

from lifesciences_platform.documents.corpus.ingestion_report import (
    DocumentStat,
    PageStat,
    render_report,
)

DAY = date(2026, 12, 15)


def stat(pmcid: str, counts: list[int], *, status: str = "ingested", ocr: int = 50) -> DocumentStat:
    return DocumentStat(
        pmcid=pmcid,
        filename=f"{pmcid}.1.pdf",
        status=status,
        extractor="pymupdf test",
        ligature_chars=3 if pmcid == "PMC1" else 0,
        pages=tuple(PageStat(n, chars, chars < ocr) for n, chars in enumerate(counts, start=1)),
    )


def test_report_states_the_measured_numbers() -> None:
    report = render_report(
        [stat("PMC1", [1000, 3000, 5000]), stat("PMC2", [2000, 4000])],
        DAY,
    )

    assert "| Corpus documents stored | 2 |" in report
    assert "| Status `ingested` | 2 |" in report
    assert "| Pages stored | 5 |" in report
    assert "| Pages per paper: min / median / mean / max | 2 / 2 / 2.5 / 3 |" in report
    assert "1,000 / 1,200 / 3,000 / 4,800 / 5,000 |" in report
    assert "| Pages flagged `needs_ocr` | 0 |" in report
    assert (
        "| Papers with ligature characters (ff, fi, fl, ffi, ffl) in the text | 1 (3 characters) |"
        in report
    )
    assert "| PMC1 | ingested | 3 | 9,000 | 1,000 (1) | 0 |" in report
    assert "2026-12-15" in report


def test_flagged_pages_and_failed_documents_are_shown() -> None:
    failed = DocumentStat("PMC3", "PMC3.1.pdf", "failed", "pymupdf test", 0, ())

    report = render_report([stat("PMC1", [10, 4000]), failed], DAY)

    assert "| Pages flagged `needs_ocr` | 1 |" in report
    assert "| PMC1 | 1 | 10 | yes |" in report  # least text first
    assert "| PMC1 | ingested | 2 | 4,010 | 10 (1) | 1 |" in report
    assert "| PMC3 | failed | 0 | 0 | n/a | 0 |" in report
    assert "| Status `failed` | 1 |" in report


def test_report_with_no_pages_does_not_fail() -> None:
    report = render_report([DocumentStat("PMC3", "PMC3.1.pdf", "failed", "x", 0, ())], DAY)

    assert "| Pages stored | 0 |" in report
    assert "n/a" in report
