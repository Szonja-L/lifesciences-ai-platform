"""Checks on the committed corpus files. No network, and no paper needs to be downloaded."""

import shutil
import subprocess
from pathlib import Path

import pytest

from lifesciences_platform.documents.corpus.attribution import replace_table
from lifesciences_platform.documents.corpus.manifest import Manifest, load_manifest
from lifesciences_platform.documents.corpus.pin import read_selection

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "data" / "corpus"


@pytest.fixture(scope="module")
def committed() -> Manifest:
    # Loading validates licence, addresses, checksums and uniqueness for every paper.
    return load_manifest(CORPUS / "manifest.json")


def test_the_corpus_has_40_to_50_papers(committed: Manifest) -> None:
    assert 40 <= len(committed.papers) <= 50


def test_the_manifest_matches_the_selection_list(committed: Manifest) -> None:
    selected = {(item.pmcid, item.topic) for item in read_selection(CORPUS / "selection.csv")}

    assert {(paper.pmcid, paper.topic) for paper in committed.papers} == selected


def test_the_attribution_table_matches_the_manifest(committed: Manifest) -> None:
    readme = (ROOT / "data" / "README.md").read_text(encoding="utf-8")

    assert replace_table(readme, committed) == readme


def git(*arguments: str) -> subprocess.CompletedProcess[str]:
    executable = shutil.which("git")
    if executable is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    return subprocess.run(
        [executable, "-C", str(ROOT), *arguments], capture_output=True, text=True, check=False
    )


def test_no_pdf_is_committed_or_about_to_be() -> None:
    listed = git("ls-files", "--cached", "--others", "--exclude-standard")
    assert listed.returncode == 0, listed.stderr

    pdfs = [
        name
        for name in listed.stdout.splitlines()
        if name.lower().endswith(".pdf") and not name.startswith("tests/fixtures/")
    ]
    assert pdfs == []


def test_the_download_folder_is_ignored_by_git() -> None:
    assert git("check-ignore", "-q", "data/raw/corpus/retrieval_log.json").returncode == 0
