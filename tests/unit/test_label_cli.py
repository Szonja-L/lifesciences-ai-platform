"""The label workflow end to end on the synthetic example (task 2.5, ADR 0028).

`evaluation/papers/example/` holds one invented paper (SYNTHETIC-001): its pages, a split
file, the filled CSVs and the two JSONL files the tool wrote from them. These tests run the
whole route (template, validate, build) and compare the output byte for byte.
"""

import shutil
from pathlib import Path

import pytest

from lifesciences_platform.documents.labelling.__main__ import main

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "evaluation" / "papers" / "example"
PAGES_JSON = EXAMPLE / "pages.json"
SPLIT = EXAMPLE / "split.csv"
PMCID = "SYNTHETIC-001"


def common(labelling_dir: Path) -> list[str]:
    return [
        "--split",
        str(SPLIT),
        "--pages-json",
        str(PAGES_JSON),
        "--labelling-dir",
        str(labelling_dir),
    ]


def lf(path: Path) -> str:
    return path.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")


def test_the_committed_split_is_up_to_date(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["split", "--check"]) == 0
    assert "up to date" in capsys.readouterr().out


def test_split_writes_the_same_file_as_the_committed_one(tmp_path: Path) -> None:
    out = tmp_path / "split.csv"
    assert main(["split", "--out", str(out)]) == 0
    assert lf(out) == lf(ROOT / "evaluation" / "papers" / "split.csv")


def test_the_dry_run_goes_from_template_to_jsonl(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    labelling = tmp_path / "labelling"

    # 1. Template: empty, and not valid yet.
    assert main(["template", "--all", *common(labelling)]) == 0
    assert {p.name for p in (labelling / PMCID).iterdir()} == {
        "fields.csv",
        "entities.csv",
        "abstract_page.txt",
    }
    assert main(["validate", *common(labelling)]) == 1
    assert "bad_status" in capsys.readouterr().out

    # 2. A second template run must not overwrite anything.
    assert main(["template", "--all", *common(labelling)]) == 1

    # 3. Fill in (the committed synthetic labels), validate, build.
    filled = EXAMPLE / "labelling" / PMCID
    for name in ("fields.csv", "entities.csv"):
        shutil.copyfile(filled / name, labelling / PMCID / name)
    out_dir = tmp_path / "out"
    assert main(["build", "--require-all", "--out-dir", str(out_dir), *common(labelling)]) == 0
    assert "1 of 1 papers valid" in capsys.readouterr().out

    # 4. The output is exactly what is committed for the example.
    assert lf(out_dir / "labels.jsonl") == lf(EXAMPLE / "labels.jsonl")
    assert lf(out_dir / "entity_labels.jsonl") == lf(EXAMPLE / "entity_labels.jsonl")


def test_the_committed_example_validates(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["validate", "--require-all", *common(EXAMPLE / "labelling")]) == 0
    assert f"{PMCID}: ok" in capsys.readouterr().out


def test_the_example_output_is_marked_synthetic_and_has_the_documented_shape() -> None:
    import json

    paper = json.loads(lf(EXAMPLE / "labels.jsonl").splitlines()[0])
    entity = json.loads(lf(EXAMPLE / "entity_labels.jsonl").splitlines()[0])
    assert paper["pmcid"] == entity["pmcid"] == PMCID
    assert paper["label_format"] == "paper-labels-v1"
    assert entity["label_format"] == "entity-labels-v1"
    assert paper["page_count"] == 3 and entity["page"] == 1
    assert set(paper["labels"]) == {
        "title",
        "authors",
        "year",
        "organisms",
        "techniques",
        "data_accessions",
        "key_findings",
    }
    pages = json.loads(PAGES_JSON.read_text(encoding="utf-8"))[PMCID]
    for span in entity["entities"]:
        assert pages[0][span["start"] : span["end"]] == span["text"]
    assert "SYNTHETIC" in pages[0]


def test_a_missing_paper_is_not_started_and_require_all_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["validate", *common(tmp_path / "nothing")]) == 0
    assert "not started" in capsys.readouterr().out
    assert main(["validate", "--require-all", *common(tmp_path / "nothing")]) == 1


def test_a_failing_paper_writes_nothing_and_the_output_has_no_label_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "labelling" / PMCID
    folder.mkdir(parents=True)
    shutil.copyfile(EXAMPLE / "labelling" / PMCID / "entities.csv", folder / "entities.csv")
    secret = "ZZSECRETZZ"
    (folder / "fields.csv").write_text(
        f"field,status,value,page,quote\ntitle,found,{secret},99,{secret}\n", encoding="utf-8"
    )
    out_dir = tmp_path / "out"
    assert main(["build", "--out-dir", str(out_dir), *common(tmp_path / "labelling")]) == 1
    output = capsys.readouterr().out
    assert "page_out_of_range" in output and "missing_field" in output
    assert secret not in output
    assert not out_dir.exists()


def test_a_development_paper_cannot_get_a_template_or_a_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    split = tmp_path / "split.csv"
    split.write_text(
        "pmcid,topic,set,forced\nSYNTHETIC-001,synthetic,test,no\nPMC1,synthetic,development,yes\n",
        encoding="utf-8",
    )
    arguments = ["--split", str(split), "--pages-json", str(PAGES_JSON)]
    labelling = tmp_path / "labelling"
    assert main(["template", "--pmcid", "PMC1", *arguments, "--labelling-dir", str(labelling)]) == 1
    assert "not a test paper" in capsys.readouterr().out
    (labelling / "PMC1").mkdir(parents=True)
    assert main(["validate", *arguments, "--labelling-dir", str(labelling)]) == 1
    assert "development papers are not labelled" in capsys.readouterr().out


def test_template_needs_all_or_a_pmcid(tmp_path: Path) -> None:
    assert main(["template", *common(tmp_path)]) == 2
    assert main(["template", "--all", "--pmcid", PMCID, *common(tmp_path)]) == 2


def test_a_paper_that_is_not_ingested_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "labelling" / PMCID).mkdir(parents=True)
    other = tmp_path / "pages.json"
    other.write_text('{"OTHER": ["text"]}', encoding="utf-8")
    arguments = ["--split", str(SPLIT), "--pages-json", str(other)]
    assert main(["validate", *arguments, "--labelling-dir", str(tmp_path / "labelling")]) == 1
    assert "document_not_available" in capsys.readouterr().out


def test_a_missing_split_file_is_a_setup_error(tmp_path: Path) -> None:
    assert main(["validate", "--split", str(tmp_path / "none.csv")]) == 2
