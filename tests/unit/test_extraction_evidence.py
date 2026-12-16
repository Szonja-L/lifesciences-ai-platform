"""The evidence check v1-whitespace (ADR 0016). Synthetic page text only."""

import pytest

from lifesciences_platform.documents.extraction.evidence import (
    EVIDENCE_CHECK_VERSION,
    MAX_QUOTE_CHARS,
    PageIndex,
    loose_normalise,
    normalise_whitespace,
    summarise,
    verify_record,
)
from lifesciences_platform.documents.schema import PaperRecord

PAGES = {
    1: "A synthetic title about leaves\nA. Author and B. Author\nPublished 2022",
    2: "We grew Arabidopsis\nthaliana plants and\tmeasured  chlorophyll.\u00a0Done.",
    3: "Reads were deposited under PRJNA000001. The ﬁnal photo-\nsynthesis rate rose.",
}


def test_whitespace_rule() -> None:
    assert normalise_whitespace("  a\n b\t\tc\u00a0 d  ") == "a b c d"


def test_exact_quote_on_its_page_is_verified() -> None:
    assert PageIndex(PAGES).check(3, "deposited under PRJNA000001").reason is None


def test_quote_matches_after_whitespace_normalisation() -> None:
    # Page has a newline, a tab, a double space and a no-break space inside the quote.
    result = PageIndex(PAGES).check(
        2, "Arabidopsis thaliana plants and measured chlorophyll. Done."
    )
    assert result.reason is None


def test_quote_on_the_wrong_page_is_unverified_and_never_corrected() -> None:
    result = PageIndex(PAGES).check(1, "PRJNA000001")
    assert result.reason == "quote_not_on_stated_page"
    assert result.found_on_pages == [3]


def test_quote_found_nowhere() -> None:
    result = PageIndex(PAGES).check(2, "measured photosynthesis")
    assert result.reason == "quote_not_found"
    assert result.found_on_pages == []
    assert result.loose_match is False


@pytest.mark.parametrize("page", [0, -1, 4])
def test_page_out_of_range(page: int) -> None:
    result = PageIndex(PAGES).check(page, "PRJNA000001")
    assert result.reason == "page_out_of_range"
    assert result.found_on_pages == [3]


@pytest.mark.parametrize("quote", ["", "   \n "])
def test_empty_quote(quote: str) -> None:
    assert PageIndex(PAGES).check(1, quote).reason == "empty_quote"


def test_quote_too_long() -> None:
    long_page = {1: "word " * 200}
    quote = ("word " * 200).strip()[: MAX_QUOTE_CHARS + 1]
    assert PageIndex(long_page).check(1, quote).reason == "quote_too_long"


def test_match_is_case_sensitive() -> None:
    assert PageIndex(PAGES).check(2, "arabidopsis thaliana").reason == "quote_not_found"


def test_ligature_and_hyphen_are_not_normalised_but_reported_as_loose_matches() -> None:
    index = PageIndex(PAGES)
    ligature = index.check(3, "The final photosynthesis rate rose.")
    assert ligature.reason == "quote_not_found"  # v1 does not forgive "ﬁ" -> "fi"
    assert ligature.loose_match is True  # but the diagnostic shows why


def test_loose_normalise() -> None:
    assert loose_normalise("ﬁnal photo-\nsynthesis") == "final photosynthesis"


def make_record() -> PaperRecord:
    def found(*items: tuple[object, int, str]) -> dict[str, object]:
        return {
            "status": "found",
            "items": [{"value": v, "page": p, "evidence": e} for v, p, e in items],
        }

    return PaperRecord.model_validate(
        {
            "title": found(("A synthetic title about leaves", 1, "A synthetic title about leaves")),
            "authors": found(("A. Author", 1, "A. Author"), ("B. Author", 1, "B. Author")),
            "year": found((2022, 1, "Published 2022")),
            "organisms": found(("Arabidopsis thaliana", 2, "Arabidopsis thaliana")),
            "techniques": found(("chlorophyll measurement", 3, "measured chlorophyll")),
            "data_accessions": found(("PRJNA000001", 9, "PRJNA000001")),
            "key_findings": {"status": "unknown", "items": []},
        }
    )


def test_verify_record_keeps_values_and_marks_each_item() -> None:
    verified = verify_record(make_record(), PAGES)
    assert verified.evidence_check_version == EVIDENCE_CHECK_VERSION
    technique = verified.techniques.items[0]
    assert technique.value == "chlorophyll measurement"  # value kept as returned
    assert technique.verification == "unverified"
    assert technique.reason == "quote_not_on_stated_page"
    assert technique.found_on_pages == [2]
    assert verified.data_accessions.items[0].reason == "page_out_of_range"
    assert verified.key_findings.status == "unknown"
    assert verified.year.items[0].value == 2022


def test_summary_counts_items_and_unknown_fields() -> None:
    summary = summarise(verify_record(make_record(), PAGES))
    assert summary.verified_items == 5  # title, two authors, year, organism
    assert summary.unverified_items == 2
    assert summary.unknown_fields == 1
    assert summary.by_reason["quote_not_on_stated_page"] == 1
    assert summary.by_reason["page_out_of_range"] == 1
    assert summary.by_reason["quote_not_found"] == 0
