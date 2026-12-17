"""Templates carry no model output of any kind (task 2.5, ADR 0028)."""

import ast
import csv
from pathlib import Path

import pytest

from lifesciences_platform.documents import schema
from lifesciences_platform.documents.labelling import columns, template
from lifesciences_platform.documents.labelling.entities import validate_entities_file
from lifesciences_platform.documents.labelling.fields import validate_fields_file
from lifesciences_platform.documents.labelling.template import (
    TemplateError,
    render_entities_template,
    render_fields_template,
    write_template,
)

PAGES = ["Page one text\nsecond line", "Page two"]
PACKAGE = Path(template.__file__).parent


def imported_modules(path: Path) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def test_the_guide_states_the_guide_version_the_code_records() -> None:
    guide = (PACKAGE.parents[3] / "evaluation" / "papers" / "GUIDE.md").read_text(encoding="utf-8")
    assert f"Guide version: {columns.GUIDE_VERSION}\n" in guide


def test_field_names_equal_those_of_the_paper_schema() -> None:
    assert columns.FIELD_NAMES == schema.FIELD_NAMES


def test_the_fields_template_is_only_header_and_field_names() -> None:
    rows = list(csv.reader(render_fields_template().splitlines()))
    assert rows[0] == list(columns.FIELD_COLUMNS)
    assert [row[0] for row in rows[1:]] == list(columns.FIELD_NAMES)
    assert all(cell == "" for row in rows[1:] for cell in row[1:])


def test_the_entities_template_is_only_a_header() -> None:
    assert render_entities_template().splitlines() == [",".join(columns.ENTITY_COLUMNS)]


def test_the_template_has_no_model_shaped_column() -> None:
    names = {name.casefold() for name in (*columns.FIELD_COLUMNS, *columns.ENTITY_COLUMNS)}
    assert not names & columns.MODEL_SHAPED_COLUMNS
    assert not any(name.startswith(columns.MODEL_SHAPED_PREFIXES) for name in names)


def test_template_code_imports_nothing_that_could_read_model_output() -> None:
    allowed = {
        "csv",
        "io",
        "collections.abc",
        "pathlib",
        "lifesciences_platform.documents.labelling.columns",
    }
    assert imported_modules(PACKAGE / "template.py") <= allowed


def test_no_label_code_imports_the_cost_log_the_client_or_stored_records() -> None:
    forbidden_parts = ("common.llm", "extraction.models", "extraction.extract", "extraction.run")
    for path in PACKAGE.glob("*.py"):
        for module in imported_modules(path):
            assert not any(part in module for part in forbidden_parts), (path.name, module)


def test_the_only_extraction_module_used_is_the_pure_evidence_rule() -> None:
    used = {
        module
        for path in PACKAGE.glob("*.py")
        for module in imported_modules(path)
        if "documents.extraction" in module
    }
    assert used <= {"lifesciences_platform.documents.extraction.evidence"}


def test_write_template_writes_three_files_and_page_one_exactly(tmp_path: Path) -> None:
    folder = tmp_path / "PMC1"
    written = write_template(folder, PAGES)
    assert {path.name for path in written} == {"fields.csv", "entities.csv", "abstract_page.txt"}
    assert (folder / "abstract_page.txt").read_bytes() == PAGES[0].encode("utf-8")
    assert b"\r" not in (folder / "fields.csv").read_bytes()


def test_write_template_never_overwrites_label_files(tmp_path: Path) -> None:
    folder = tmp_path / "PMC1"
    write_template(folder, PAGES)
    (folder / "fields.csv").write_text("my labels", encoding="utf-8")
    with pytest.raises(TemplateError, match="already exist"):
        write_template(folder, PAGES)
    assert (folder / "fields.csv").read_text(encoding="utf-8") == "my labels"


@pytest.mark.parametrize("pages", [[], ["   \n"]])
def test_a_paper_without_page_one_text_gets_no_template(tmp_path: Path, pages: list[str]) -> None:
    with pytest.raises(TemplateError, match="page 1"):
        write_template(tmp_path / "PMC1", pages)
    assert not (tmp_path / "PMC1").exists()


def test_an_unfilled_template_is_not_valid_labels(tmp_path: Path) -> None:
    folder = tmp_path / "PMC1"
    write_template(folder, PAGES)
    record, field_problems = validate_fields_file(folder / "fields.csv", PAGES)
    spans, entity_problems = validate_entities_file(folder / "entities.csv", PAGES[0])
    assert record is None and {p.code for p in field_problems} == {"bad_status"}
    assert len(field_problems) == len(columns.FIELD_NAMES)
    assert spans is None and [p.code for p in entity_problems] == ["no_rows"]
