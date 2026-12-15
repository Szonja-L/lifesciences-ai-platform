"""Versioned prompt files (plan section 5.4, ADR 0014).

A prompt lives at `prompts/<name>/<version>.md`, for example `prompts/smoke_test/v1.md`.
The file's whole text is the system prompt. A prompt file is never edited in place once
it has been used: a change is a new version file, so every stored result can name the
exact text that produced it. As a safety net the file's SHA-256 is part of the cache key
and of every log row, so an accidental in-place edit can never return a stale answer.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from lifesciences_platform.common.llm.errors import PromptNotFoundError

PROMPTS_DIR = Path(__file__).parent / "prompts"

# Strict patterns, so a name can never point outside PROMPTS_DIR ("../", absolute paths).
_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_VERSION_PATTERN = re.compile(r"^v[1-9][0-9]{0,3}$")


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    text: str
    sha256: str  # of the file's UTF-8 text

    @property
    def ref(self) -> str:
        """Human-readable id, for example "smoke_test@v1"."""
        return f"{self.name}@{self.version}"


def load_prompt(name: str, version: str, prompts_dir: Path = PROMPTS_DIR) -> Prompt:
    """Read one prompt version. Raises PromptNotFoundError if it does not exist."""
    if not _NAME_PATTERN.fullmatch(name):
        raise PromptNotFoundError(f"Invalid prompt name {name!r} (lowercase, digits, _).")
    if not _VERSION_PATTERN.fullmatch(version):
        raise PromptNotFoundError(f"Invalid prompt version {version!r} (expected v1, v2, ...).")
    path = prompts_dir / name / f"{version}.md"
    if not path.is_file():
        raise PromptNotFoundError(f"No prompt file for {name}@{version}.")
    # Bytes, then decode: line endings stay exactly as committed (.gitattributes keeps LF).
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    if not text.strip():
        raise PromptNotFoundError(f"Prompt file for {name}@{version} is empty.")
    return Prompt(name=name, version=version, text=text, sha256=hashlib.sha256(raw).hexdigest())
