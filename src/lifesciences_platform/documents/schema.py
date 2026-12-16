"""The paper record: typed fields with a source page and a verbatim quote each (ADR 0016).

Two models:

- `PaperRecord` is what the model is asked to return (the structured-output schema).
- `VerifiedPaperRecord` is what is stored: the same fields, and on every item the verdict
  of the evidence check in code (`documents/extraction/evidence.py`).

Every field has the same shape: a `status` of `found` or `unknown`, and a list of items.
Each item is a value, the PDF page it came from and a short verbatim quote from that page.

- `unknown` is explicit. It never appears as an empty string, a null or a placeholder
  value: `unknown` means no items, `found` means at least one, and a value is never blank.
  Breaking that contract fails the whole record (the client logs `invalid_output`).
- Problems with the evidence (a quote not on its page, a page that does not exist) do not
  fail the record: the item is kept and marked `unverified`, with the reason. One bad
  quote does not throw away a paid call, and nothing is silently corrected.
- `page` is deliberately not range-checked here: a page outside the document is an
  evidence problem (`page_out_of_range`), decided by the check, not a schema error.

The schema has no optional fields and no unions, so it stays well inside the structured-
output limits (24 optional and 16 union-typed parameters per schema, ADR 0014).
"""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

FieldStatus = Literal["found", "unknown"]

# Order used everywhere the fields are listed (prompt, report, tests).
FIELD_NAMES: tuple[str, ...] = (
    "title",
    "authors",
    "year",
    "organisms",
    "techniques",
    "data_accessions",
    "key_findings",
)

# Strings that stand in for "no value". Rejected as values: status unknown says it instead.
PLACEHOLDER_VALUES = frozenset(
    {"unknown", "n/a", "na", "none", "not stated", "not reported", "not available", "-"}
)

YEAR_MIN = 1900
YEAR_MAX = 2100

_PAGE_DESCRIPTION = (
    'The number of the <page number="N"> tag that contains the evidence quote '
    "(a position in the PDF file, starting at 1)."
)
_EVIDENCE_DESCRIPTION = (
    "A short quote copied character for character from that page (at most about 200 "
    "characters) that shows the value. Do not paraphrase, shorten with ellipses or fix typos."
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TextItem(_Strict):
    value: str = Field(description="The value, as stated in the paper.")
    page: int = Field(description=_PAGE_DESCRIPTION)
    evidence: str = Field(description=_EVIDENCE_DESCRIPTION)

    @field_validator("value")
    @classmethod
    def _value_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a value is never blank: use status unknown instead")
        if value.strip().casefold() in PLACEHOLDER_VALUES:
            raise ValueError("a value is never a placeholder: use status unknown instead")
        return value


class YearItem(_Strict):
    value: int = Field(description="The publication year, four digits.")
    page: int = Field(description=_PAGE_DESCRIPTION)
    evidence: str = Field(description=_EVIDENCE_DESCRIPTION)

    @field_validator("value")
    @classmethod
    def _plausible_year(cls, value: int) -> int:
        if not YEAR_MIN <= value <= YEAR_MAX:
            raise ValueError(f"year must be between {YEAR_MIN} and {YEAR_MAX}")
        return value


def _check_status(status: FieldStatus, item_count: int, max_items: int | None) -> None:
    if status == "unknown" and item_count:
        raise ValueError("status unknown must have no items")
    if status == "found" and not item_count:
        raise ValueError("status found needs at least one item")
    if max_items is not None and item_count > max_items:
        raise ValueError(f"at most {max_items} item(s) allowed")


class ListField(_Strict):
    """A field that may have several values (authors, organisms, ...)."""

    status: FieldStatus
    items: list[TextItem]

    @model_validator(mode="after")
    def _status_matches_items(self) -> Self:
        _check_status(self.status, len(self.items), None)
        return self


class SingleTextField(_Strict):
    """A field with at most one value (title)."""

    status: FieldStatus
    items: list[TextItem] = Field(description="Exactly one item when found, none when unknown.")

    @model_validator(mode="after")
    def _status_matches_items(self) -> Self:
        _check_status(self.status, len(self.items), 1)
        return self


class YearField(_Strict):
    status: FieldStatus
    items: list[YearItem] = Field(description="Exactly one item when found, none when unknown.")

    @model_validator(mode="after")
    def _status_matches_items(self) -> Self:
        _check_status(self.status, len(self.items), 1)
        return self


class PaperRecord(_Strict):
    """What the model returns for one paper. Field descriptions are part of the prompt."""

    title: SingleTextField = Field(description="The paper's title.")
    authors: ListField = Field(description="Every author, one item each, in the order given.")
    year: YearField = Field(description="Year of publication of this article.")
    organisms: ListField = Field(
        description="Organisms studied (species or strains), one item each."
    )
    techniques: ListField = Field(
        description="Main experimental or computational techniques used, one item each."
    )
    data_accessions: ListField = Field(
        description=(
            "Accession numbers of data deposited or reused (for example BioProject, SRA, "
            "GEO, ENA, PDB), one item each. unknown when the paper gives none."
        )
    )
    key_findings: ListField = Field(
        description="The main findings, at most five, one sentence each, one item each."
    )


# ---------------------------------------------------------------- after the evidence check

Verification = Literal["verified", "unverified"]
UnverifiedReason = Literal[
    "empty_quote",
    "quote_too_long",
    "page_out_of_range",
    "quote_not_on_stated_page",
    "quote_not_found",
]
UNVERIFIED_REASONS: tuple[UnverifiedReason, ...] = (
    "empty_quote",
    "quote_too_long",
    "page_out_of_range",
    "quote_not_on_stated_page",
    "quote_not_found",
)


class CheckedItem(_Strict):
    value: str | int
    page: int
    evidence: str
    verification: Verification
    reason: UnverifiedReason | None  # None exactly when verified
    # Other pages on which the quote does occur (diagnostic; the page is never corrected).
    found_on_pages: list[int]
    # Diagnostic only, never changes the verdict: for an unverified item, would the quote
    # match its stated page after Unicode NFKC and joining hyphenated line breaks?
    # None for verified items and for quotes that were not checked (empty, too long,
    # page out of range).
    loose_match: bool | None

    @model_validator(mode="after")
    def _reason_matches_verdict(self) -> Self:
        if (self.verification == "verified") != (self.reason is None):
            raise ValueError("reason is set exactly when the item is unverified")
        return self


class CheckedField(_Strict):
    status: FieldStatus
    items: list[CheckedItem]


class VerifiedPaperRecord(_Strict):
    """The stored record: every model value kept, each with its evidence verdict."""

    evidence_check_version: str
    title: CheckedField
    authors: CheckedField
    year: CheckedField
    organisms: CheckedField
    techniques: CheckedField
    data_accessions: CheckedField
    key_findings: CheckedField

    def fields(self) -> list[tuple[str, CheckedField]]:
        return [(name, getattr(self, name)) for name in FIELD_NAMES]
