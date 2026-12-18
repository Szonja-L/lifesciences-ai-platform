"""Fields-only validate and build (task 2.5 follow-up, ADR 0028 amendment 1).

All tests use the synthetic example paper (SYNTHETIC-001); no real label is read.
"""

import shutil
from pathlib import Path

import pytest

from lifesciences_platform.documents.labelling.__main__ import main

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "evaluation" / "papers" / "example"
PMCID = "SYNTHETIC-001"


def common(labelling_dir: Path) -> list[str]:
    return [
        "--split",
        str(EXAMPLE / "split.csv"),
        "--pages-json",
        str(EXAMPLE / "pages.json"),
        "--labelling-dir",
        str(labelling_dir),
    ]


def lf(path: Path) -> str:
    return path.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")


def fields_only_folder(tmp_path: Path) -> Path:
    """A labelling directory holding the synthetic fields.csv and no entities.csv."""
    labelling = tmp_path / "labelling"
    (labelling / PMCID).mkdir(parents=True)
    shutil.copyfile(EXAMPLE / "labelling" / PMCID / "fields.csv", labelling / PMCID / "fields.csv")
    return labelling


def test_a_full_validate_needs_entities_csv_but_fields_only_does_not(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    labelling = fields_only_folder(tmp_path)
    assert main(["validate", *common(labelling)]) == 1
    assert "missing_file" in capsys.readouterr().out
    assert main(["validate", "--fields-only", "--require-all", *common(labelling)]) == 0
    output = capsys.readouterr().out
    assert f"{PMCID}: ok" in output
    assert "entities.csv was not checked" in output


def test_fields_only_ignores_an_invalid_entities_file(tmp_path: Path) -> None:
    labelling = fields_only_folder(tmp_path)
    (labelling / PMCID / "entities.csv").write_text(
        "not,a,valid\nheader,at,all\n", encoding="utf-8"
    )
    assert main(["validate", *common(labelling)]) == 1
    assert main(["validate", "--fields-only", "--require-all", *common(labelling)]) == 0


def test_fields_only_build_writes_labels_only_and_the_same_bytes_as_a_full_build(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    labelling = fields_only_folder(tmp_path)
    fields_out = tmp_path / "fields_out"
    arguments = ["build", "--require-all", "--fields-only", "--out-dir", str(fields_out)]
    assert main([*arguments, *common(labelling)]) == 0
    assert "wrote labels.jsonl" in capsys.readouterr().out
    assert [p.name for p in fields_out.iterdir()] == ["labels.jsonl"]

    full = tmp_path / "full"
    shutil.copytree(EXAMPLE / "labelling", full)
    full_out = tmp_path / "full_out"
    assert main(["build", "--require-all", "--out-dir", str(full_out), *common(full)]) == 0
    assert lf(fields_out / "labels.jsonl") == lf(full_out / "labels.jsonl")
    assert lf(fields_out / "labels.jsonl") == lf(EXAMPLE / "labels.jsonl")


def test_fields_only_build_refuses_while_entity_labels_exist(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    labelling = fields_only_folder(tmp_path)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    entity_file = out_dir / "entity_labels.jsonl"
    entity_file.write_text("earlier build\n", encoding="utf-8")
    assert main(["build", "--fields-only", "--out-dir", str(out_dir), *common(labelling)]) == 2
    assert "run a full build" in capsys.readouterr().err
    assert entity_file.read_text(encoding="utf-8") == "earlier build\n"
    assert not (out_dir / "labels.jsonl").exists()


def test_a_full_build_still_replaces_both_files_after_a_fields_only_build(tmp_path: Path) -> None:
    labelling = fields_only_folder(tmp_path)
    out_dir = tmp_path / "out"
    assert main(["build", "--fields-only", "--out-dir", str(out_dir), *common(labelling)]) == 0
    first = lf(out_dir / "labels.jsonl")
    shutil.copyfile(
        EXAMPLE / "labelling" / PMCID / "entities.csv", labelling / PMCID / "entities.csv"
    )
    assert main(["build", "--require-all", "--out-dir", str(out_dir), *common(labelling)]) == 0
    assert lf(out_dir / "labels.jsonl") == first
    assert lf(out_dir / "entity_labels.jsonl") == lf(EXAMPLE / "entity_labels.jsonl")


def test_a_bad_fields_file_still_fails_in_fields_only_mode_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    labelling = fields_only_folder(tmp_path)
    secret = "ZZSECRETZZ"
    (labelling / PMCID / "fields.csv").write_text(
        f"field,status,value,page,quote\ntitle,found,{secret},99,{secret}\n", encoding="utf-8"
    )
    out_dir = tmp_path / "out"
    assert main(["build", "--fields-only", "--out-dir", str(out_dir), *common(labelling)]) == 1
    output = capsys.readouterr().out
    assert "page_out_of_range" in output and secret not in output
    assert not out_dir.exists()


def test_fields_only_require_all_fails_when_a_paper_is_not_started(tmp_path: Path) -> None:
    assert main(["validate", "--fields-only", "--require-all", *common(tmp_path / "none")]) == 1
