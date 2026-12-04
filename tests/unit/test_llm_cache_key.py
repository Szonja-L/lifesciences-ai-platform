"""The response cache key changes with anything that can change the answer (ADR 0014)."""

import dataclasses

import pytest

from lifesciences_platform.common.llm.client import make_cache_key, sha256_text
from lifesciences_platform.common.llm.prompts import Prompt

PROMPT = Prompt(name="smoke_test", version="v1", text="Be brief.", sha256=sha256_text("Be brief."))
FORMAT: dict[str, object] = {"type": "json_schema", "schema": {"type": "object"}}

BASE = {
    "model": "claude-opus-5-5",
    "prompt": PROMPT,
    "output_format": FORMAT,
    "input_sha256": sha256_text("document"),
    "max_tokens": 16_000,
    "effort": "medium",
}


def key(**changes: object) -> str:
    return make_cache_key(**{**BASE, **changes})  # type: ignore[arg-type]


def test_same_ingredients_same_key() -> None:
    assert key() == key()
    assert len(key()) == 64


@pytest.mark.parametrize(
    "changes",
    [
        {"model": "claude-haiku-5-5"},
        {"prompt": dataclasses.replace(PROMPT, version="v2")},
        # An in-place edit of a prompt file without a version bump still changes the key.
        {"prompt": dataclasses.replace(PROMPT, sha256=sha256_text("Be very brief."))},
        {"output_format": {"type": "json_schema", "schema": {"type": "array"}}},
        {"input_sha256": sha256_text("another document")},
        {"max_tokens": 8_000},
        {"effort": "high"},
    ],
)
def test_each_ingredient_changes_the_key(changes: dict[str, object]) -> None:
    assert key(**changes) != key()
