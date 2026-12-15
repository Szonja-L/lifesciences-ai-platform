"""Text of a PDF, one string per page, or a stated reason why the file was refused.

No database here: bytes in, pages or a `Refusal` out (ADR 0015). Nothing in a refusal reason
quotes the document, so reasons are safe to store and log.

Rules:
- Only PDF is parsed: the PDF type is forced, so MuPDF does not guess other formats
  (EPUB, XPS, images) from the content.
- An encrypted file is refused, even one that opens without a password.
- A file MuPDF had to repair (for example a truncated download) is refused as damaged.
- A page that cannot be read refuses the whole document. An error is never turned into an
  empty page, because an empty page is what a scanned page looks like.
- Page text is kept as extracted: no re-ordering, no Unicode normalisation (that would turn
  "CO₂" into "CO2"). Only characters PostgreSQL cannot store are touched.
"""

from dataclasses import dataclass

import pymupdf

MAX_PDF_BYTES = 20 * 1024 * 1024  # the corpus manifest's limit per file

# A page with fewer non-whitespace characters than this is flagged `needs_ocr`. A judgement:
# the 45 corpus papers have no page below 132, so no real scanned page has tested it.
NEEDS_OCR_BELOW_CHARS = 50
# A document is unsupported when MORE than this share of its pages needs OCR.
UNSUPPORTED_ABOVE_SHARE = 0.5

PDF_MAGIC = b"%PDF-"
MAGIC_SEARCH_BYTES = 1024  # the header may follow a few bytes of junk, as in many real files


@dataclass(frozen=True)
class ExtractedPage:
    number: int  # 1-indexed position in the file
    text: str
    needs_ocr: bool

    @property
    def char_count(self) -> int:
        return len(self.text)


@dataclass(frozen=True)
class ExtractedPdf:
    pages: tuple[ExtractedPage, ...]
    extractor: str

    @property
    def needs_ocr_pages(self) -> int:
        return sum(page.needs_ocr for page in self.pages)

    @property
    def is_unsupported(self) -> bool:
        return self.needs_ocr_pages / len(self.pages) > UNSUPPORTED_ABOVE_SHARE


@dataclass(frozen=True)
class Refusal:
    reason: str


def extractor_name() -> str:
    return f"pymupdf {pymupdf.__version__}"


def clean_for_postgres(text: str) -> str:
    """Drop NUL characters and replace lone surrogates; PostgreSQL text cannot hold either."""
    without_nul = text.replace("\x00", "")
    return without_nul.encode("utf-8", errors="replace").decode("utf-8")


def _is_encrypted(document: pymupdf.Document) -> bool:
    """True also for a file with only an owner password: it opens, but `is_encrypted` is then
    already False, so the encryption entry in the metadata is checked as well."""
    return bool(document.is_encrypted or (document.metadata or {}).get("encryption"))


def needs_ocr(text: str) -> bool:
    visible = sum(1 for character in text if not character.isspace())
    return visible < NEEDS_OCR_BELOW_CHARS


def extract_pdf(content: bytes, max_bytes: int = MAX_PDF_BYTES) -> ExtractedPdf | Refusal:
    if not content:
        return Refusal("the file is empty")
    if len(content) > max_bytes:
        return Refusal(f"the file is larger than the limit of {max_bytes} bytes")
    if PDF_MAGIC not in content[:MAGIC_SEARCH_BYTES]:
        return Refusal("the file is not a PDF (no PDF header)")

    try:
        document = pymupdf.open(stream=content, filetype="pdf")  # type: ignore[no-untyped-call]
    except Exception as error:  # untrusted input: the parser may raise several types
        return Refusal(f"the file could not be opened as a PDF ({type(error).__name__})")

    with document:
        if _is_encrypted(document):
            return Refusal("the PDF is encrypted; encrypted files are not supported")
        if document.is_repaired:
            # A truncated file is "repaired" into pages that are empty, which would look
            # like scanned pages. Better to say the file is damaged.
            return Refusal("the PDF is damaged (its structure had to be repaired)")
        if document.page_count == 0:
            return Refusal("the PDF has no pages")
        pages = []
        for index in range(document.page_count):
            try:
                raw_text = document.load_page(index).get_text("text")  # type: ignore[no-untyped-call]
            except Exception as error:  # see above
                return Refusal(f"page {index + 1} could not be read ({type(error).__name__})")
            text = clean_for_postgres(raw_text)
            pages.append(ExtractedPage(number=index + 1, text=text, needs_ocr=needs_ocr(text)))
    return ExtractedPdf(pages=tuple(pages), extractor=extractor_name())
