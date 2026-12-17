"""The entity-span validator (task 2.5, ADR 0028): offsets, text matching and overlaps."""

from pathlib import Path

import pytest

from lifesciences_platform.documents.labelling.entities import (
    EntitySpan,
    find_matches,
    validate_entities,
    validate_entities_file,
)
from lifesciences_platform.documents.labelling.problems import LabelProblem

PAGE = (
    "We assembled Fictus exemplaris using Hi-C\nscaffolding. SYN1 and SYN10 were expressed in "
    "Fictus exemplaris leaves; SYN1 raised yield."
)
Row = tuple[str, str, str, str, str]


def as_rows(*rows: Row) -> list[tuple[int, dict[str, str]]]:
    names = ("entity_type", "text", "which", "start", "end")
    return [(n, dict(zip(names, row, strict=True))) for n, row in enumerate(rows, start=2)]


def run(*rows: Row) -> tuple[list[EntitySpan] | None, list[LabelProblem]]:
    return validate_entities(as_rows(*rows), PAGE)


def codes(problems: list[LabelProblem]) -> list[str]:
    return [problem.code for problem in problems]


def offsets_of(text: str, nth: int = 0) -> tuple[int, int]:
    start = -1
    for _ in range(nth + 1):
        start = PAGE.index(text, start + 1)
    return start, start + len(text)


def test_a_single_occurrence_is_found_without_which() -> None:
    spans, problems = run(("technique", "Hi-C scaffolding", "", "", ""))
    assert problems == [] and spans is not None
    start, end = offsets_of("Hi-C\nscaffolding")
    assert spans == [EntitySpan("technique", start, end, "Hi-C\nscaffolding")]
    assert PAGE[spans[0].start : spans[0].end] == spans[0].text


def test_which_all_finds_every_whole_token_match_and_not_longer_tokens() -> None:
    spans, problems = run(("gene", "SYN1", "all", "", ""))
    assert problems == [] and spans is not None
    assert [(s.start, s.end) for s in spans] == [offsets_of("SYN1", 0), offsets_of("SYN1", 2)]


def test_which_number_picks_one_occurrence() -> None:
    spans, _ = run(("organism", "Fictus exemplaris", "2", "", ""))
    assert spans is not None
    assert [(s.start, s.end) for s in spans] == [offsets_of("Fictus exemplaris", 1)]


def test_a_text_that_occurs_twice_needs_which() -> None:
    spans, problems = run(("organism", "Fictus exemplaris", "", "", ""))
    assert spans is None and codes(problems) == ["ambiguous_text"]
    assert "2" in problems[0].message


@pytest.mark.parametrize("which", ["3", "0", "first"])
def test_a_bad_which_is_reported(which: str) -> None:
    _, problems = run(("organism", "Fictus exemplaris", which, "", ""))
    assert codes(problems) == ["bad_which"]


def test_a_text_that_is_not_on_the_page_is_reported() -> None:
    assert codes(run(("gene", "SYN2", "", "", ""))[1]) == ["text_not_on_page"]
    assert codes(run(("gene", "syn1", "", "", ""))[1]) == ["text_not_on_page"]  # case matters


def test_whitespace_in_the_text_matches_any_whitespace_on_the_page() -> None:
    assert find_matches(PAGE, "Hi-C   scaffolding") == [offsets_of("Hi-C\nscaffolding")]


def test_offsets_that_match_the_text_are_accepted() -> None:
    start, end = offsets_of("SYN10")
    spans, problems = run(("gene", "SYN10", "", str(start), str(end)))
    assert problems == [] and spans == [EntitySpan("gene", start, end, "SYN10")]


def test_offsets_across_a_line_break_match_the_text_typed_with_a_space() -> None:
    start, end = offsets_of("Hi-C\nscaffolding")
    spans, problems = run(("technique", "Hi-C scaffolding", "", str(start), str(end)))
    assert problems == [] and spans is not None and spans[0].text == "Hi-C\nscaffolding"


@pytest.mark.parametrize(
    ("start", "end"),
    [("0", "100000"), ("-1", "5"), (str(len(PAGE)), str(len(PAGE) + 3)), ("5", "5"), ("9", "4")],
)
def test_offsets_outside_the_page_text_are_reported(start: str, end: str) -> None:
    spans, problems = run(("gene", "SYN1", "", start, end))
    assert spans is None and codes(problems) == ["offsets_outside_page"]


def test_offsets_that_do_not_match_the_text_are_reported() -> None:
    start, end = offsets_of("SYN10")
    spans, problems = run(("gene", "SYN1", "", str(start), str(end)))
    assert spans is None and codes(problems) == ["offsets_do_not_match_text"]


def test_offsets_that_cut_off_a_letter_do_not_match() -> None:
    start, end = offsets_of("SYN10")
    assert codes(run(("gene", "SYN10", "", str(start + 1), str(end)))[1]) == [
        "offsets_do_not_match_text"
    ]


def test_a_span_cannot_start_or_end_on_whitespace() -> None:
    start, _ = offsets_of("SYN10")
    spans, problems = run(("gene", "SYN10", "", str(start - 1), str(start + 5)))
    assert spans is None and codes(problems) == ["span_edge_whitespace"]


def test_one_offset_alone_or_offsets_with_which_are_reported() -> None:
    assert codes(run(("gene", "SYN1", "", "5", ""))[1]) == ["offsets_incomplete"]
    assert codes(run(("gene", "SYN1", "all", "5", "9"))[1]) == ["which_with_offsets"]
    assert codes(run(("gene", "SYN1", "", "five", "nine"))[1]) == ["bad_offsets"]


def test_a_bad_type_or_blank_text_is_reported() -> None:
    assert codes(run(("protein", "SYN1", "", "", ""))[1]) == ["bad_entity_type"]
    assert codes(run(("gene", "  ", "", "", ""))[1]) == ["missing_text"]


def test_overlapping_and_duplicate_spans_are_reported() -> None:
    start, end = offsets_of("Fictus exemplaris")
    overlap = run(
        ("organism", "Fictus exemplaris", "", str(start), str(end)),
        ("organism", "exemplaris", "", str(start + 7), str(end)),
    )
    assert codes(overlap[1]) == ["overlapping_spans"]
    duplicate = run(("gene", "SYN10", "", "", ""), ("gene", "SYN10", "all", "", ""))
    assert codes(duplicate[1]) == ["duplicate_span"]


def test_spans_come_back_sorted_by_position() -> None:
    spans, _ = run(("gene", "SYN10", "", "", ""), ("technique", "Hi-C scaffolding", "", "", ""))
    assert spans is not None
    assert [s.entity_type for s in spans] == ["technique", "gene"]


def test_one_none_row_says_there_are_no_entities() -> None:
    assert run(("none", "", "", "", "")) == ([], [])


def test_a_none_row_cannot_be_combined() -> None:
    assert codes(run(("none", "", "", "", ""), ("gene", "SYN10", "", "", ""))[1]) == [
        "none_not_alone"
    ]
    assert codes(run(("none", "SYN10", "", "", ""))[1]) == ["none_not_alone"]


def test_problems_never_repeat_what_was_typed() -> None:
    secret = "ZZSECRETZZ"
    _, problems = run(("gene", secret, "", "", ""))
    assert problems and all(secret not in str(problem) for problem in problems)


def test_a_file_without_rows_is_refused_so_forgetting_is_not_none(tmp_path: Path) -> None:
    path = tmp_path / "entities.csv"
    path.write_text("entity_type,text,which,start,end\n", encoding="utf-8")
    spans, problems = validate_entities_file(path, PAGE)
    assert spans is None and codes(problems) == ["no_rows"]


def test_a_file_with_a_model_shaped_column_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "entities.csv"
    path.write_text(
        "entity_type,text,which,start,end,confidence\ngene,SYN1,all,,,0.9\n", encoding="utf-8"
    )
    assert codes(validate_entities_file(path, PAGE)[1]) == ["model_shaped_column"]


def test_a_filled_file_is_read(tmp_path: Path) -> None:
    path = tmp_path / "entities.csv"
    path.write_text(
        "entity_type,text,which,start,end\ngene,SYN10,,,\norganism,Fictus exemplaris,all,,\n",
        encoding="utf-8",
    )
    spans, problems = validate_entities_file(path, PAGE)
    assert problems == [] and spans is not None and len(spans) == 3
