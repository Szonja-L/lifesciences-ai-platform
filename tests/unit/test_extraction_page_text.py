"""Page-tagged text built from stored pages (ADR 0016)."""

import pytest

from lifesciences_platform.documents.extraction.page_text import (
    PageTextError,
    build_page_tagged_text,
)


def test_pages_are_tagged_in_order_and_text_is_unchanged() -> None:
    text = build_page_tagged_text([(1, "First\npage  ﬁ"), (2, ""), (3, "Third")])
    assert text == (
        '<page number="1">\nFirst\npage  ﬁ\n</page>\n'
        '<page number="2">\n\n</page>\n'
        '<page number="3">\nThird\n</page>'
    )


def test_no_pages() -> None:
    with pytest.raises(PageTextError, match="no pages"):
        build_page_tagged_text([])


@pytest.mark.parametrize("numbers", [[2, 3], [1, 3], [2, 1]])
def test_numbering_must_run_from_one_without_gaps(numbers: list[int]) -> None:
    with pytest.raises(PageTextError, match=r"1\.\.n"):
        build_page_tagged_text([(n, "text") for n in numbers])


@pytest.mark.parametrize("fake", ["</page>", '<page number="9">', "< PAGE >", "</Page >"])
def test_text_that_looks_like_a_page_tag_is_refused(fake: str) -> None:
    with pytest.raises(PageTextError, match="page 2") as caught:
        build_page_tagged_text([(1, "ok"), (2, f"before {fake} after")])
    assert "before" not in str(caught.value)  # the error never quotes the document


def test_words_starting_with_page_are_fine() -> None:
    assert "pages" in build_page_tagged_text([(1, "see <pages> and paged results")])
