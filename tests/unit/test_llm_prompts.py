"""Versioned prompt files (ADR 0014)."""

import hashlib
from pathlib import Path

import pytest

from lifesciences_platform.common.llm.errors import PromptNotFoundError
from lifesciences_platform.common.llm.prompts import PROMPTS_DIR, load_prompt


def test_loads_the_committed_smoke_test_prompt() -> None:
    prompt = load_prompt("smoke_test", "v1")
    raw = (PROMPTS_DIR / "smoke_test" / "v1.md").read_bytes()
    assert prompt.ref == "smoke_test@v1"
    assert prompt.text == raw.decode("utf-8")
    assert prompt.sha256 == hashlib.sha256(raw).hexdigest()


def test_committed_prompt_files_use_lf_line_endings() -> None:
    """CRLF on one machine would give a different hash, and so a different cache key."""
    for path in PROMPTS_DIR.rglob("*.md"):
        assert b"\r\n" not in path.read_bytes(), path


@pytest.mark.parametrize(
    ("name", "version"),
    [
        ("../smoke_test", "v1"),
        ("smoke_test", "../v1"),
        ("Smoke", "v1"),
        ("smoke_test", "1"),
        ("smoke_test", "v0"),
    ],
)
def test_malformed_name_or_version_is_rejected(name: str, version: str) -> None:
    with pytest.raises(PromptNotFoundError, match="Invalid"):
        load_prompt(name, version)


def test_missing_version_is_reported(tmp_path: Path) -> None:
    with pytest.raises(PromptNotFoundError, match="No prompt file for smoke_test@v9"):
        load_prompt("smoke_test", "v9", prompts_dir=tmp_path)


def test_empty_prompt_file_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "blank").mkdir()
    (tmp_path / "blank" / "v1.md").write_bytes(b"  \n")
    with pytest.raises(PromptNotFoundError, match="empty"):
        load_prompt("blank", "v1", prompts_dir=tmp_path)
