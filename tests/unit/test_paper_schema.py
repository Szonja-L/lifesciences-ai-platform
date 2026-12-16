"""PaperRecord: explicit unknown, no blank values, schema limits (ADR 0016)."""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from lifesciences_platform.common.llm.transport import structured_output_format
from lifesciences_platform.documents.schema import FIELD_NAMES, PaperRecord


def item(value: object = "x", page: int = 1, evidence: str = "x") -> dict[str, Any]:
    return {"value": value, "page": page, "evidence": evidence}


def found(*items: dict[str, Any]) -> dict[str, Any]:
    return {"status": "found", "items": list(items)}


UNKNOWN: dict[str, Any] = {"status": "unknown", "items": []}


def record(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "title": found(item("A title")),
        "authors": found(item("A. Author"), item("B. Author")),
        "year": found(item(2022)),
        "organisms": found(item("Arabidopsis thaliana")),
        "techniques": found(item("RNA-seq")),
        "data_accessions": UNKNOWN,
        "key_findings": found(item("Something was found.")),
    }
    values.update(overrides)
    return values


def test_a_valid_record_with_an_unknown_field() -> None:
    parsed = PaperRecord.model_validate(record())
    assert parsed.data_accessions.status == "unknown"
    assert parsed.data_accessions.items == []
    assert [name for name, _ in parsed] == list(FIELD_NAMES)


def test_a_missing_field_is_rejected() -> None:
    values = record()
    del values["techniques"]
    with pytest.raises(ValidationError, match="techniques"):
        PaperRecord.model_validate(values)


def test_unknown_with_items_is_rejected() -> None:
    with pytest.raises(ValidationError, match="unknown must have no items"):
        PaperRecord.model_validate(
            record(organisms={"status": "unknown", "items": [item("Zea mays")]})
        )


def test_found_without_items_is_rejected() -> None:
    with pytest.raises(ValidationError, match="at least one item"):
        PaperRecord.model_validate(record(organisms={"status": "found", "items": []}))


@pytest.mark.parametrize("blank", ["", "   ", "\n"])
def test_a_blank_value_is_rejected_never_stored_as_unknown(blank: str) -> None:
    with pytest.raises(ValidationError, match="never blank"):
        PaperRecord.model_validate(record(techniques=found(item(blank))))


@pytest.mark.parametrize("placeholder", ["unknown", "Unknown ", "N/A", "none", "Not stated"])
def test_a_placeholder_value_is_rejected(placeholder: str) -> None:
    # "unknown" is a status, never a value.
    with pytest.raises(ValidationError, match="placeholder"):
        PaperRecord.model_validate(record(data_accessions=found(item(placeholder))))


def test_title_and_year_take_one_item() -> None:
    with pytest.raises(ValidationError, match="at most 1"):
        PaperRecord.model_validate(record(title=found(item("One"), item("Two"))))
    with pytest.raises(ValidationError, match="at most 1"):
        PaperRecord.model_validate(record(year=found(item(2020), item(2021))))


@pytest.mark.parametrize("year", [1899, 2101])
def test_implausible_year_is_rejected(year: int) -> None:
    with pytest.raises(ValidationError, match="year must be"):
        PaperRecord.model_validate(record(year=found(item(year))))


def test_page_is_not_range_checked_by_the_schema() -> None:
    # An impossible page is an evidence problem (page_out_of_range), not a schema error.
    parsed = PaperRecord.model_validate(record(techniques=found(item("PCR", page=0))))
    assert parsed.techniques.items[0].page == 0


def test_an_empty_quote_is_left_to_the_evidence_check() -> None:
    parsed = PaperRecord.model_validate(record(techniques=found(item("PCR", evidence=""))))
    assert parsed.techniques.items[0].evidence == ""


def test_extra_keys_are_rejected() -> None:
    values = record()
    values["title"]["items"][0]["confidence"] = 0.9
    with pytest.raises(ValidationError):
        PaperRecord.model_validate(values)


def test_schema_has_no_optional_or_union_parameters() -> None:
    schema = structured_output_format(PaperRecord)["schema"]
    text = json.dumps(schema)
    assert "anyOf" not in text
    assert "oneOf" not in text
    for definition in [schema, *schema["$defs"].values()]:
        assert set(definition.get("required", [])) == set(definition.get("properties", {}))
