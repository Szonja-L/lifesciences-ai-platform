"""Evidence check in code: is each quote really on the page the model named? (ADR 0016)

Citations cannot be combined with structured outputs (the API returns 400), and the model
must not grade itself, so this check is what makes a field `verified`.

Rule (version `v1-whitespace`): in both the quote and the page text, every run of
whitespace (Python's `str.split()`, which includes newlines, tabs and no-break spaces)
becomes one space and the ends are stripped. The quote must then occur in its stated page
as an exact, case-sensitive substring. Nothing else is normalised: no Unicode NFKC, no
joining of hyphenated line breaks, no case folding. Known consequence: a quote that writes
"fi" where the PDF text has the ligature "ﬁ", or that joins "photo-\\nsynthesis", is
`unverified`. That is a false negative the report counts, not a reason to loosen the rule
quietly; `loose_match` records how often it happens.

Changing this rule means a new EVIDENCE_CHECK_VERSION, stored on every record.
"""

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field

from lifesciences_platform.documents.schema import (
    UNVERIFIED_REASONS,
    CheckedField,
    CheckedItem,
    PaperRecord,
    TextItem,
    UnverifiedReason,
    VerifiedPaperRecord,
    YearItem,
)

EVIDENCE_CHECK_VERSION = "v1-whitespace"

# "A short verbatim quote": longer quotes (after whitespace normalisation) are unverified.
MAX_QUOTE_CHARS = 300

_HYPHEN_LINE_BREAK = re.compile(r"(\w)[-­]\s*\n\s*(\w)")


def normalise_whitespace(text: str) -> str:
    """The v1 rule: collapse whitespace runs to one space, strip the ends."""
    return " ".join(text.split())


def loose_normalise(text: str) -> str:
    """Diagnostic only: also join hyphenated line breaks, drop soft hyphens, apply NFKC."""
    joined = _HYPHEN_LINE_BREAK.sub(r"\1\2", text).replace("­", "")
    return normalise_whitespace(unicodedata.normalize("NFKC", joined))


@dataclass(frozen=True)
class ItemCheck:
    reason: UnverifiedReason | None  # None = verified
    found_on_pages: list[int] = field(default_factory=list)
    loose_match: bool | None = None


class PageIndex:
    """The stored page texts, normalised once, keyed by PDF page number."""

    def __init__(self, pages: Mapping[int, str]):
        self._strict = {number: normalise_whitespace(text) for number, text in pages.items()}
        self._loose = {number: loose_normalise(text) for number, text in pages.items()}

    def check(self, page: int, quote: str) -> ItemCheck:
        normalised = normalise_whitespace(quote)
        if not normalised:
            return ItemCheck("empty_quote")
        if len(normalised) > MAX_QUOTE_CHARS:
            return ItemCheck("quote_too_long")
        elsewhere = [
            n for n, text in sorted(self._strict.items()) if n != page and normalised in text
        ]
        if page not in self._strict:
            return ItemCheck("page_out_of_range", found_on_pages=elsewhere)
        if normalised in self._strict[page]:
            return ItemCheck(None)
        loose = loose_normalise(quote) in self._loose[page]
        reason: UnverifiedReason = "quote_not_on_stated_page" if elsewhere else "quote_not_found"
        return ItemCheck(reason, found_on_pages=elsewhere, loose_match=loose)


def _checked(item: TextItem | YearItem, index: PageIndex) -> CheckedItem:
    result = index.check(item.page, item.evidence)
    return CheckedItem(
        value=item.value,
        page=item.page,
        evidence=item.evidence,
        verification="verified" if result.reason is None else "unverified",
        reason=result.reason,
        found_on_pages=result.found_on_pages,
        loose_match=result.loose_match,
    )


def verify_record(record: PaperRecord, pages: Mapping[int, str]) -> VerifiedPaperRecord:
    """Check every item's quote against its stated page. Values are never changed."""
    index = PageIndex(pages)
    fields = {
        name: CheckedField(
            status=value.status, items=[_checked(item, index) for item in value.items]
        )
        for name, value in record
    }
    return VerifiedPaperRecord(evidence_check_version=EVIDENCE_CHECK_VERSION, **fields)


@dataclass(frozen=True)
class VerificationSummary:
    verified_items: int
    unverified_items: int
    unknown_fields: int
    by_reason: dict[str, int]  # every reason, zero included, so tables line up
    loose_matches: int  # unverified items that the loose diagnostic would have matched

    def as_json(self) -> dict[str, object]:
        return {
            "evidence_check_version": EVIDENCE_CHECK_VERSION,
            "verified_items": self.verified_items,
            "unverified_items": self.unverified_items,
            "unknown_fields": self.unknown_fields,
            "by_reason": self.by_reason,
            "loose_matches": self.loose_matches,
        }


def summarise(record: VerifiedPaperRecord) -> VerificationSummary:
    by_reason: dict[str, int] = dict.fromkeys(UNVERIFIED_REASONS, 0)
    verified = unverified = unknown = loose = 0
    for _, checked in record.fields():
        if checked.status == "unknown":
            unknown += 1
        for item in checked.items:
            if item.reason is None:
                verified += 1
            else:
                unverified += 1
                by_reason[item.reason] += 1
                loose += item.loose_match is True
    return VerificationSummary(verified, unverified, unknown, by_reason, loose)
