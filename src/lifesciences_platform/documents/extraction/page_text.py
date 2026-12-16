"""Page-tagged text: how a stored document is shown to the model (ADR 0016).

    <page number="1">
    ...the page text exactly as stored in document_pages...
    </page>
    <page number="2">
    ...

`number` is `document_pages.page_number`, the 1-indexed position in the PDF file (ADR 0015),
so the page the model names is exactly the row the evidence check reads. Text is not
changed in any way; an empty page is still tagged, so numbering never shifts.

Sending stored text instead of the PDF costs no page-image tokens, and the check in code
needs the stored text anyway.
"""

import re
from collections.abc import Sequence

# A page whose text contains something that looks like a page tag would let a document
# fake page boundaries. Refused rather than escaped, so the text stays exactly as stored.
_TAG_LIKE = re.compile(r"</?\s*page\b", re.IGNORECASE)


class PageTextError(ValueError):
    """The pages cannot be turned into page-tagged text. Never quotes the document."""


def build_page_tagged_text(pages: Sequence[tuple[int, str]]) -> str:
    """Join (page_number, text) pairs, which must be numbered 1..n in order."""
    if not pages:
        raise PageTextError("the document has no pages")
    numbers = [number for number, _ in pages]
    if numbers != list(range(1, len(pages) + 1)):
        raise PageTextError("page numbers must run 1..n without gaps, in order")
    for number, text in pages:
        if _TAG_LIKE.search(text):
            raise PageTextError(f"page {number} contains text that looks like a page tag")
    return "\n".join(f'<page number="{number}">\n{text}\n</page>' for number, text in pages)
