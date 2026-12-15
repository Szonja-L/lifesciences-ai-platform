"""Page text and refusals, on small synthetic PDFs. No database, no corpus file."""

from collections.abc import Callable

import pymupdf
import pytest

from lifesciences_platform.documents.pdf_text import (
    NEEDS_OCR_BELOW_CHARS,
    ExtractedPdf,
    Refusal,
    clean_for_postgres,
    extract_pdf,
)

MakePdf = Callable[..., bytes]  # the `make_pdf` fixture in tests/conftest.py

TEXT = "Rubisco activity was measured in leaves of wheat grown under two light regimes. " * 2


def extracted(result: ExtractedPdf | Refusal) -> ExtractedPdf:
    assert isinstance(result, ExtractedPdf), result
    return result


def refusal(result: ExtractedPdf | Refusal) -> str:
    assert isinstance(result, Refusal), result
    return result.reason


def test_each_page_is_stored_in_order_from_page_one(make_pdf: MakePdf) -> None:
    result = extracted(extract_pdf(make_pdf([f"Page {n} marker. " + TEXT for n in (1, 2, 3)])))

    assert [page.number for page in result.pages] == [1, 2, 3]
    for page in result.pages:
        assert f"Page {page.number} marker." in page.text
        assert page.char_count == len(page.text)
        assert not page.needs_ocr
    assert result.extractor.startswith("pymupdf ")
    assert result.needs_ocr_pages == 0
    assert not result.is_unsupported


def test_page_without_text_is_flagged_but_document_is_still_supported(
    make_pdf: MakePdf,
) -> None:
    result = extracted(extract_pdf(make_pdf([TEXT, "", TEXT])))

    assert [page.needs_ocr for page in result.pages] == [False, True, False]
    assert result.pages[1].text == ""  # empty, not missing
    assert result.needs_ocr_pages == 1
    assert not result.is_unsupported


def test_document_is_unsupported_only_when_more_than_half_the_pages_need_ocr(
    make_pdf: MakePdf,
) -> None:
    exactly_half = extracted(extract_pdf(make_pdf([TEXT, "", TEXT, ""])))
    more_than_half = extracted(extract_pdf(make_pdf([TEXT, "", "", ""])))

    assert exactly_half.needs_ocr_pages == 2
    assert not exactly_half.is_unsupported
    assert more_than_half.is_unsupported


def test_ocr_threshold_counts_visible_characters_only(make_pdf: MakePdf) -> None:
    just_below = "x" * (NEEDS_OCR_BELOW_CHARS - 1)
    at_threshold = "x" * NEEDS_OCR_BELOW_CHARS
    # Many spaces and a line break add characters but no visible ones.
    padded_below = "x" * (NEEDS_OCR_BELOW_CHARS - 1) + " " * 40

    result = extracted(extract_pdf(make_pdf([just_below, at_threshold, padded_below])))

    assert [page.needs_ocr for page in result.pages] == [True, False, True]


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b"", "empty"),
        (b"just some text, not a PDF", "not a PDF"),
        (b"%PDF-1.7\nthis header is followed by nothing usable", "could not be opened"),
    ],
)
def test_files_that_are_not_pdfs_are_refused_with_a_reason(content: bytes, expected: str) -> None:
    assert expected in refusal(extract_pdf(content))


def test_file_above_the_size_limit_is_refused(make_pdf: MakePdf) -> None:
    content = make_pdf([TEXT])

    assert "larger than the limit" in refusal(extract_pdf(content, max_bytes=len(content) - 1))
    assert isinstance(extract_pdf(content, max_bytes=len(content)), ExtractedPdf)


def test_password_protected_pdf_is_refused(make_pdf: MakePdf) -> None:
    assert "encrypted" in refusal(extract_pdf(make_pdf([TEXT], password="secret")))


def test_pdf_with_only_an_owner_password_is_refused_too(make_pdf: MakePdf) -> None:
    # It opens without a password, so `is_encrypted` is already False; the metadata says.
    content = make_pdf([TEXT], owner_password="owner")

    assert "encrypted" in refusal(extract_pdf(content))


@pytest.mark.parametrize("kept", [0.3, 0.5, 0.7, 0.9, 0.99])
def test_truncated_pdf_is_never_accepted_as_a_scanned_document(
    make_pdf: MakePdf, kept: float
) -> None:
    # Depending on where the cut falls, MuPDF either cannot open the file or "repairs" it
    # into pages with no text. Both must end as a refusal, not as `needs_ocr` pages.
    content = make_pdf([TEXT, TEXT, TEXT])

    reason = refusal(extract_pdf(content[: int(len(content) * kept)]))

    assert "damaged" in reason or "could not be opened" in reason


def test_pdf_with_no_pages_is_refused() -> None:
    content = (
        b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\n"
        b"trailer<</Root 1 0 R/Size 3>>\n%%EOF\n"
    )

    assert isinstance(extract_pdf(content), Refusal)


def test_unreadable_page_refuses_the_document_without_quoting_it(
    make_pdf: MakePdf, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(self: pymupdf.Page, *args: object, **kwargs: object) -> str:
        raise RuntimeError("SECRET PAGE CONTENT")

    monkeypatch.setattr(pymupdf.Page, "get_text", fail)

    reason = refusal(extract_pdf(make_pdf([TEXT, TEXT])))

    assert reason == "page 1 could not be read (RuntimeError)"
    assert "SECRET" not in reason


def test_clean_for_postgres_removes_nul_and_replaces_lone_surrogates() -> None:
    cleaned = clean_for_postgres("ab\x00c\ud800d")

    assert cleaned.startswith("abc")
    assert cleaned.endswith("d")
    assert "\x00" not in cleaned
    cleaned.encode("utf-8")  # raises if a surrogate is left


def test_clean_for_postgres_keeps_scientific_characters_as_they_are() -> None:
    text = "CO\u2082 at 25 \u00b0C, \u212b, m\u00b2, \ufb01nal \u03b1-helix"

    assert clean_for_postgres(text) == text
