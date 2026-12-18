"""Author suggestions from the corpus manifest (task 2.5 follow-up, ADR 0028 amendment 1)."""

import ast
import csv
import json
import shutil
from pathlib import Path

import pytest

from lifesciences_platform.documents.labelling import columns, suggest
from lifesciences_platform.documents.labelling.__main__ import main
from lifesciences_platform.documents.labelling.split import pmcids_in_test_set, read_split
from lifesciences_platform.documents.labelling.suggest import (
    SUGGESTION_FILE,
    SuggestError,
    render_author_rows,
    write_author_suggestions,
)

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "evaluation" / "papers" / "example"
MANIFEST = ROOT / "data" / "corpus" / "manifest.json"
SPLIT = ROOT / "evaluation" / "papers" / "split.csv"
PMCID = "SYNTHETIC-001"


def imported_modules(path: Path) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def manifest_authors() -> dict[str, list[str]]:
    papers = json.loads(MANIFEST.read_text(encoding="utf-8"))["papers"]
    return {paper["pmcid"]: paper["authors"] for paper in papers}


def test_rows_have_the_fields_layout_no_header_and_quote_commas() -> None:
    text = render_author_rows(["Ada Example", "Example, Ben", "  Cleo Specimen "])
    rows = list(csv.reader(text.splitlines()))
    assert rows == [
        ["authors", "found", "Ada Example", "1", ""],
        ["authors", "found", "Example, Ben", "1", ""],
        ["authors", "found", "Cleo Specimen", "1", ""],
    ]
    assert all(len(row) == len(columns.FIELD_COLUMNS) for row in rows)


@pytest.mark.parametrize("authors", [[], [""], ["Ada Example", "   "]])
def test_an_empty_author_list_or_a_blank_name_is_refused(authors: list[str]) -> None:
    with pytest.raises(SuggestError):
        render_author_rows(authors)


def test_a_suggestion_file_is_never_overwritten(tmp_path: Path) -> None:
    folder = tmp_path / "PMC1"
    path = write_author_suggestions(folder, ["Ada Example"])
    assert path.name == SUGGESTION_FILE and "UNVERIFIED" in path.name
    path.write_text("edited\n", encoding="utf-8")
    with pytest.raises(SuggestError):
        write_author_suggestions(folder, ["Ada Example"])
    assert path.read_text(encoding="utf-8") == "edited\n"


def test_suggested_rows_pasted_into_fields_csv_are_accepted(tmp_path: Path) -> None:
    """The rows are the right shape: swapped in for the authors rows, the example validates."""
    lines = (EXAMPLE / "labelling" / PMCID / "fields.csv").read_text(encoding="utf-8").splitlines()
    kept = [line for line in lines if not line.startswith("authors,")]
    rows = render_author_rows(["Ada Example", "Ben Sample", "Cleo Specimen"])
    labelling = tmp_path / "labelling"
    shutil.copytree(EXAMPLE / "labelling", labelling)
    (labelling / PMCID / "fields.csv").write_text(
        "\n".join([*kept, rows.rstrip("\n")]) + "\n", encoding="utf-8"
    )
    arguments = [
        "--split",
        str(EXAMPLE / "split.csv"),
        "--pages-json",
        str(EXAMPLE / "pages.json"),
        "--labelling-dir",
        str(labelling),
    ]
    assert main(["validate", "--require-all", *arguments]) == 0


def test_the_command_writes_one_file_per_test_paper_with_the_manifest_authors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    labelling = tmp_path / "labelling"
    arguments = ["suggest-authors", "--all", "--labelling-dir", str(labelling)]
    assert main(arguments) == 0
    output = capsys.readouterr().out
    assert "30 of 30 files written" in output

    authors = manifest_authors()
    test_ids = pmcids_in_test_set(read_split(SPLIT))
    assert {p.name for p in labelling.iterdir()} == set(test_ids)
    for pmcid in test_ids:
        rows = list(
            csv.reader((labelling / pmcid / SUGGESTION_FILE).read_text("utf-8").splitlines())
        )
        assert [row[2] for row in rows] == authors[pmcid]
        assert {(row[0], row[1], row[3], row[4]) for row in rows} == {("authors", "found", "1", "")}
        assert {p.name for p in (labelling / pmcid).iterdir()} == {SUGGESTION_FILE}
    # The command prints PMCIDs and counts, never a name.
    assert all(name not in output for names in authors.values() for name in names)


def test_a_second_run_overwrites_nothing_and_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    labelling = tmp_path / "labelling"
    arguments = ["suggest-authors", "--all", "--labelling-dir", str(labelling)]
    assert main(arguments) == 0
    capsys.readouterr()
    assert main(arguments) == 1
    assert "0 of 30 files written" in capsys.readouterr().out


def test_suggestions_do_not_disturb_the_template_or_validate(tmp_path: Path) -> None:
    """The suggestion file sits beside the label files and is read by none of them."""
    labelling = tmp_path / "labelling"
    write_author_suggestions(labelling / PMCID, ["Ada Example"])
    arguments = [
        "--split",
        str(EXAMPLE / "split.csv"),
        "--pages-json",
        str(EXAMPLE / "pages.json"),
        "--labelling-dir",
        str(labelling),
    ]
    assert main(["template", "--all", *arguments]) == 0
    assert main(["validate", *arguments]) == 1  # the template is still empty


def test_a_development_paper_gets_no_suggestions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    development = next(
        pmcid for pmcid in manifest_authors() if pmcid not in pmcids_in_test_set(read_split(SPLIT))
    )
    labelling = tmp_path / "labelling"
    arguments = ["suggest-authors", "--pmcid", development, "--labelling-dir", str(labelling)]
    assert main(arguments) == 1
    assert "not a test paper" in capsys.readouterr().out
    assert not labelling.exists()


def test_a_paper_missing_from_the_manifest_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = [
        "suggest-authors",
        "--pmcid",
        PMCID,
        "--split",
        str(EXAMPLE / "split.csv"),
        "--labelling-dir",
        str(tmp_path / "labelling"),
    ]
    assert main(arguments) == 1
    assert "not in the manifest" in capsys.readouterr().out


def test_all_and_pmcid_together_or_neither_is_a_setup_error(tmp_path: Path) -> None:
    labelling = ["--labelling-dir", str(tmp_path)]
    assert main(["suggest-authors", *labelling]) == 2
    assert main(["suggest-authors", "--all", "--pmcid", "PMC1", *labelling]) == 2


def test_an_unreadable_manifest_is_a_setup_error(tmp_path: Path) -> None:
    bad = tmp_path / "manifest.json"
    bad.write_text("{}", encoding="utf-8")
    arguments = [
        "suggest-authors",
        "--all",
        "--manifest",
        str(bad),
        "--labelling-dir",
        str(tmp_path),
    ]
    assert main(arguments) == 2


def test_suggest_code_imports_only_constants_and_the_standard_library() -> None:
    allowed = {
        "csv",
        "io",
        "collections.abc",
        "pathlib",
        "lifesciences_platform.documents.labelling.columns",
    }
    assert imported_modules(Path(suggest.__file__)) <= allowed
