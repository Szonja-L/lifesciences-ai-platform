"""The committed classification results: fresh, reproducible and free of corpus text (ADR 0024).

These tests pin that the files in `evaluation/classification/v1/` agree with each other and
with the code. They assert no score: a changed score means regenerating the files and
reading the difference, not editing a number in a test.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from lifesciences_platform.common.db import DatabaseNotConfiguredError
from lifesciences_platform.documents.classification import __main__ as cli
from lifesciences_platform.documents.classification.data import manifest_sha256
from lifesciences_platform.documents.classification.predictions import read_baseline_csv
from lifesciences_platform.documents.classification.report import BASELINE_FILE
from lifesciences_platform.documents.corpus.manifest import load_manifest

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "evaluation" / "classification" / "v1"
MANIFEST = ROOT / "data" / "corpus" / "manifest.json"


def test_the_generated_files_are_up_to_date(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = cli.main(["report", "--check", "--out", str(RESULTS)])

    assert exit_code == 0, capsys.readouterr().out


def test_the_results_name_the_corpus_manifest_they_were_made_from() -> None:
    config = json.loads((RESULTS / "config.json").read_text(encoding="utf-8"))

    assert config["manifest_sha256"] == manifest_sha256(MANIFEST)
    assert config["documents"] == len(load_manifest(MANIFEST).papers)


def test_rerunning_the_baseline_reproduces_the_committed_predictions(tmp_path: Path) -> None:
    assert cli.main(["baseline", "--manifest", str(MANIFEST), "--out", str(tmp_path)]) == 0

    committed_classes, committed = read_baseline_csv(RESULTS / BASELINE_FILE)
    classes, rerun = read_baseline_csv(tmp_path / BASELINE_FILE)

    assert classes == committed_classes
    assert len(rerun) == len(committed)
    for old, new in zip(committed, rerun, strict=True):
        assert (old.condition, old.repeat, old.fold, old.pmcid, old.true_label) == (
            new.condition,
            new.repeat,
            new.fold,
            new.pmcid,
            new.true_label,
        )
        assert old.predicted_label == new.predicted_label
        assert old.probabilities == pytest.approx(new.probabilities, abs=1e-4)
    old_config = json.loads((RESULTS / "config.json").read_text(encoding="utf-8"))
    new_config = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    for key in ("documents", "classes", "class_counts", "baseline", "masked_phrases"):
        assert old_config[key] == new_config[key]


def test_no_corpus_title_is_stored_in_the_results() -> None:
    titles = [paper.title for paper in load_manifest(MANIFEST).papers]
    stored = {
        path: path.read_text(encoding="utf-8")
        for path in RESULTS.rglob("*")
        if path.is_file() and path.suffix in {".csv", ".json", ".md", ".svg"}
    }

    assert stored
    leaks = [path.name for path, text in stored.items() for title in titles if title in text]
    assert leaks == []


def test_the_report_needs_neither_scikit_learn_nor_scipy() -> None:
    script = (
        "import sys; sys.modules['sklearn'] = None; sys.modules['scipy'] = None\n"
        "from pathlib import Path\n"
        "from lifesciences_platform.documents.classification import __main__\n"
        "from lifesciences_platform.documents.classification.report import build_report\n"
        "files = build_report(Path(sys.argv[1]))\n"
        "assert 'results.csv' in files\n"
    )

    done = subprocess.run(
        [sys.executable, "-I", "-c", script, str(RESULTS)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stderr


def test_a_missing_manifest_is_a_clear_message_and_a_failing_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = cli.main(
        ["baseline", "--manifest", str(tmp_path / "none.json"), "--out", str(tmp_path)]
    )

    assert exit_code == 1
    assert "Cannot read the manifest" in capsys.readouterr().err
    assert not (tmp_path / BASELINE_FILE).exists()


def test_report_on_an_empty_folder_fails_cleanly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["report", "--out", str(tmp_path)]) == 1
    assert "PredictionFileError" in capsys.readouterr().err


def test_the_llm_command_needs_an_explicit_ceiling() -> None:
    with pytest.raises(SystemExit) as stop:
        cli.main(["llm"])

    assert stop.value.code == 2


def test_a_live_command_without_a_database_fails_cleanly_and_calls_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_database(args: object) -> object:
        raise DatabaseNotConfiguredError("DATABASE_URL is not set.")

    monkeypatch.setattr(cli, "_live_client", no_database)

    assert cli.main(["smoke"]) == 1
    assert "DatabaseNotConfiguredError" in capsys.readouterr().err
