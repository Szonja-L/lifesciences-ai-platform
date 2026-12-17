"""The field-label validator (task 2.5, ADR 0028): one test per rule, and no text echoed."""

from pathlib import Path

import pytest

from lifesciences_platform.documents.labelling.fields import validate_fields, validate_fields_file
from lifesciences_platform.documents.labelling.problems import LabelProblem
from lifesciences_platform.documents.schema import PaperRecord

PAGES = [
    "A Synthetic Title About Leaves\nAda Example and Ben Sample\nPublished: 12 March 2022\n"
    "We grew Fictus exemplaris and measured chlorophyll fluorescence.",
    "Methods. Reads were made with PacBio HiFi sequencing and then\nassembled. "
    "A ligature \N{LATIN SMALL LIGATURE FI}ne point.",
    "Reads were deposited under PRJNA000001. Leaves were greener than roots.",
]

Row = tuple[str, str, str, str, str]

VALID: list[Row] = [
    ("title", "found", "A Synthetic Title About Leaves", "1", "A Synthetic Title About Leaves"),
    ("authors", "found", "Ada Example", "1", ""),
    ("authors", "found", "Ben Sample", "1", ""),
    ("year", "found", "2022", "1", "Published: 12 March 2022"),
    ("organisms", "found", "Fictus exemplaris", "1", "We grew Fictus exemplaris"),
    ("techniques", "found", "PacBio HiFi sequencing", "2", "made with PacBio HiFi sequencing"),
    ("data_accessions", "found", "PRJNA000001", "3", "deposited under PRJNA000001"),
    (
        "key_findings",
        "found",
        "Leaves were greener than roots.",
        "3",
        "Leaves were greener than roots.",
    ),
]


def as_rows(rows: list[Row]) -> list[tuple[int, dict[str, str]]]:
    names = ("field", "status", "value", "page", "quote")
    return [
        (number, dict(zip(names, row, strict=True))) for number, row in enumerate(rows, start=2)
    ]


def without(field: str) -> list[Row]:
    return [row for row in VALID if row[0] != field]


def replace(field: str, *new: Row) -> list[Row]:
    return [*without(field), *new]


def codes(problems: list[LabelProblem]) -> list[str]:
    return [problem.code for problem in problems]


def run(rows: list[Row]) -> tuple[PaperRecord | None, list[LabelProblem]]:
    return validate_fields(as_rows(rows), PAGES)


def test_a_complete_valid_label_becomes_a_paper_record() -> None:
    record, problems = run(VALID)
    assert problems == []
    assert record is not None
    dumped = record.model_dump()
    assert dumped["year"] == {
        "status": "found",
        "items": [{"value": 2022, "page": 1, "evidence": "Published: 12 March 2022"}],
    }
    assert [i["value"] for i in dumped["authors"]["items"]] == ["Ada Example", "Ben Sample"]
    assert dumped["authors"]["items"][0]["evidence"] == ""


def test_a_missing_field_is_reported() -> None:
    record, problems = run(without("organisms"))
    assert record is None
    assert codes(problems) == ["missing_field"]
    assert "organisms" in problems[0].message


@pytest.mark.parametrize("page", ["0", "4", "99", "-1"])
def test_a_page_outside_the_document_is_reported(page: str) -> None:
    rows = replace("organisms", ("organisms", "found", "Fictus exemplaris", page, "We grew Fictus"))
    record, problems = run(rows)
    assert record is None
    assert codes(problems) in (["page_out_of_range"], ["bad_page"])
    if page != "-1":
        assert "1..3" in problems[0].message


def test_a_page_that_is_not_a_number_is_reported() -> None:
    record, problems = run(replace("organisms", ("organisms", "found", "Fictus", "one", "We grew")))
    assert record is None and codes(problems) == ["bad_page"]


def test_a_quote_that_is_on_no_page_is_reported() -> None:
    rows = replace("organisms", ("organisms", "found", "Fictus exemplaris", "1", "Fictus rubra"))
    _, problems = run(rows)
    assert codes(problems) == ["quote_not_found"]


def test_a_quote_on_another_page_names_that_page() -> None:
    rows = replace(
        "organisms", ("organisms", "found", "Fictus exemplaris", "2", "We grew Fictus exemplaris")
    )
    _, problems = run(rows)
    assert codes(problems) == ["quote_not_on_stated_page"]
    assert "1" in problems[0].message


def test_a_quote_copied_with_a_ligature_difference_is_accepted() -> None:
    # The stored page has the ligature U+FB01; a PDF viewer may copy it as "fi".
    rows = replace(
        "techniques", ("techniques", "found", "fine point", "2", "A ligature fine point")
    )
    record, problems = run(rows)
    assert problems == [] and record is not None


def test_a_quote_is_required_except_for_authors() -> None:
    rows = replace("organisms", ("organisms", "found", "Fictus exemplaris", "1", ""))
    _, problems = run(rows)
    assert codes(problems) == ["missing_quote"]


def test_a_quote_over_300_characters_is_reported() -> None:
    long_page = "word " * 100
    rows = as_rows([("title", "found", "word", "1", long_page.strip())])
    _, problems = validate_fields(rows, [long_page])
    assert "quote_too_long" in codes(problems)


def test_unknown_is_one_empty_row() -> None:
    record, problems = run(replace("data_accessions", ("data_accessions", "unknown", "", "", "")))
    assert problems == [] and record is not None
    assert record.model_dump()["data_accessions"] == {"status": "unknown", "items": []}


def test_unknown_with_a_value_is_reported() -> None:
    _, problems = run(replace("organisms", ("organisms", "unknown", "Fictus", "", "")))
    assert codes(problems) == ["unknown_with_content"]


def test_unknown_with_several_rows_is_reported() -> None:
    rows = replace(
        "organisms", ("organisms", "unknown", "", "", ""), ("organisms", "unknown", "", "", "")
    )
    assert "unknown_has_several_rows" in codes(run(rows)[1])


def test_found_and_unknown_rows_cannot_be_mixed() -> None:
    rows = replace(
        "organisms",
        ("organisms", "found", "Fictus exemplaris", "1", "We grew Fictus exemplaris"),
        ("organisms", "unknown", "", "", ""),
    )
    assert codes(run(rows)[1]) == ["mixed_status"]


def test_an_unfilled_status_is_reported() -> None:
    _, problems = run(replace("organisms", ("organisms", "", "", "", "")))
    assert codes(problems) == ["bad_status"]


@pytest.mark.parametrize("value", ["", "n/a", "None", "unknown", "-"])
def test_a_blank_or_placeholder_value_is_reported(value: str) -> None:
    rows = replace("organisms", ("organisms", "found", value, "1", "We grew Fictus exemplaris"))
    _, problems = run(rows)
    assert codes(problems) in (["missing_value"], ["placeholder_value"])


@pytest.mark.parametrize("year", ["twenty", "1850", "2101", "2022.0"])
def test_a_bad_year_is_reported(year: str) -> None:
    rows = replace("year", ("year", "found", year, "1", "Published: 12 March 2022"))
    assert codes(run(rows)[1]) == ["bad_year"]


def test_title_and_year_take_one_item() -> None:
    two_years = replace(
        "year",
        ("year", "found", "2022", "1", "Published: 12 March 2022"),
        ("year", "found", "2023", "1", "Published: 12 March 2022"),
    )
    assert "too_many_items" in codes(run(two_years)[1])


def test_key_findings_take_at_most_five() -> None:
    findings: list[Row] = [
        (
            "key_findings",
            "found",
            f"Leaves were greener than roots{i}.",
            "3",
            "Leaves were greener than roots.",
        )
        for i in range(6)
    ]
    problems = run(replace("key_findings", *findings))[1]
    assert "too_many_items" in codes(problems)


def test_a_repeated_value_in_a_field_is_reported() -> None:
    again = ("authors", "found", "ada example", "1", "")
    assert codes(run([*VALID, again])[1]) == ["duplicate_item"]


def test_the_quote_must_contain_the_whole_value() -> None:
    rows = replace(
        "techniques",
        (
            "techniques",
            "found",
            "PacBio HiFi sequencing assembly",
            "2",
            "made with PacBio HiFi sequencing",
        ),
    )
    assert codes(run(rows)[1]) == ["value_not_in_quote"]


def test_an_unknown_field_name_is_reported() -> None:
    assert "unknown_field" in codes(run([*VALID, ("funding", "found", "x", "1", "x")])[1])


def test_problems_never_repeat_what_was_typed() -> None:
    secret = "ZZSECRETZZ"
    rows = replace("organisms", ("organisms", "found", secret, "99", secret))
    _, problems = run(rows)
    assert problems
    assert all(secret not in str(problem) for problem in problems)


# ---------------------------------------------------------------- files


def write(tmp_path: Path, text: str, name: str = "fields.csv") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8", newline="")
    return path


# The sample values contain no commas, so rows can be joined without CSV quoting.
def csv_text(rows: list[Row], header: str = "field,status,value,page,quote") -> str:
    return header + "\n" + "\n".join(",".join(cell for cell in row) for row in rows) + "\n"


def test_a_valid_file_is_read(tmp_path: Path) -> None:
    record, problems = validate_fields_file(write(tmp_path, csv_text(VALID)), PAGES)
    assert problems == [] and record is not None


def test_a_semicolon_file_with_a_byte_order_mark_is_read(tmp_path: Path) -> None:
    text = "﻿" + csv_text(VALID, header="field;status;value;page;quote").replace(",", ";")
    record, problems = validate_fields_file(write(tmp_path, text), PAGES)
    assert problems == [] and record is not None


def test_a_template_with_a_model_shaped_column_is_refused(tmp_path: Path) -> None:
    header = "field,status,value,page,quote,verification,reason,found_on_pages,loose_match"
    path = write(tmp_path, csv_text(VALID, header=header))
    record, problems = validate_fields_file(path, PAGES)
    assert record is None
    assert codes(problems) == ["model_shaped_column"]


@pytest.mark.parametrize(
    "column", ["evidence_check_version", "evidence", "confidence", "prompt_version", "llm_call_id"]
)
def test_each_model_shaped_header_name_is_refused(tmp_path: Path, column: str) -> None:
    path = write(tmp_path, f"field,status,value,page,quote,{column}\n")
    assert "model_shaped_column" in codes(validate_fields_file(path, PAGES)[1])


def test_an_extra_or_missing_column_is_refused(tmp_path: Path) -> None:
    extra = write(tmp_path, "field,status,value,page,quote,notes\n", "extra.csv")
    missing = write(tmp_path, "field,status,value,page\n", "missing.csv")
    assert codes(validate_fields_file(extra, PAGES)[1]) == ["unexpected_column"]
    assert codes(validate_fields_file(missing, PAGES)[1]) == ["missing_column"]


def test_an_empty_or_non_utf8_file_is_refused(tmp_path: Path) -> None:
    empty = write(tmp_path, "", "empty.csv")
    binary = tmp_path / "binary.csv"
    binary.write_bytes(b"field,status\n\xff\xfe\x00")
    assert codes(validate_fields_file(empty, PAGES)[1]) == ["empty_file"]
    assert codes(validate_fields_file(binary, PAGES)[1]) == ["not_utf8"]


def test_a_header_only_file_has_no_rows(tmp_path: Path) -> None:
    path = write(tmp_path, "field,status,value,page,quote\n")
    assert codes(validate_fields_file(path, PAGES)[1]) == ["no_rows"]
