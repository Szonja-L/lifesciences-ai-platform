"""Price table and cost calculation (ADR 0014). Prices pinned to the docs page of 2026-12-03."""

from decimal import Decimal

import pytest

from lifesciences_platform.common.llm.errors import UnknownModelPriceError
from lifesciences_platform.common.llm.pricing import (
    BATCH_DISCOUNT,
    BATCH_PRICES_CHECKED_ON,
    PRICES,
    PRICES_CHECKED_ON,
    TokenUsage,
    cost_usd,
    price_for,
)


def test_prices_match_the_official_page_as_checked() -> None:
    """A change to this table must be deliberate: re-check the page, update the date."""
    assert str(PRICES_CHECKED_ON) == "2026-12-03"
    opus = PRICES["claude-opus-5-5"].standard
    assert (opus.input, opus.cache_write_5m, opus.cache_write_1h, opus.cache_read, opus.output) == (
        Decimal("4"),
        Decimal("5"),
        Decimal("8"),
        Decimal("0.20"),
        Decimal("20"),
    )
    haiku = PRICES["claude-haiku-5-5"]
    assert haiku.standard.input == Decimal("0.10")
    assert haiku.standard.output == Decimal("0.50")
    assert haiku.long_prompt is not None
    assert haiku.long_prompt.input == Decimal("0.50")
    assert haiku.long_prompt.output == Decimal("2.50")
    assert haiku.long_prompt_threshold == 100_000


def test_opus_cost_counts_every_token_kind() -> None:
    usage = TokenUsage(
        input_tokens=10_000,
        output_tokens=2_000,  # thinking included
        cache_read_input_tokens=1_000_000,
        cache_write_5m_input_tokens=1_000_000,
        cache_write_1h_input_tokens=1_000_000,
        thinking_tokens=1_500,
    )
    # 0.04 input + 0.04 output + 0.20 read + 5 write-5m + 8 write-1h
    assert cost_usd("claude-opus-5-5", usage) == Decimal("13.28")


def test_thinking_tokens_are_not_billed_twice() -> None:
    with_thinking = TokenUsage(input_tokens=0, output_tokens=1_000, thinking_tokens=900)
    without = TokenUsage(input_tokens=0, output_tokens=1_000)
    assert cost_usd("claude-opus-5-5", with_thinking) == cost_usd("claude-opus-5-5", without)


@pytest.mark.parametrize(
    ("input_tokens", "cache_read", "expected"),
    [
        (100_000, 0, Decimal("0.0105")),  # exactly 100K: standard tier
        (100_001, 0, Decimal("0.0525005")),  # over 100K: long-prompt tier
        # Cache reads count toward prompt length: 50,000 x 0.50 + 50,001 x 0.05 + 1,000 x 2.50
        (50_000, 50_001, Decimal("0.03000005")),
    ],
)
def test_haiku_long_prompt_tier(input_tokens: int, cache_read: int, expected: Decimal) -> None:
    usage = TokenUsage(
        input_tokens=input_tokens, output_tokens=1_000, cache_read_input_tokens=cache_read
    )
    assert cost_usd("claude-haiku-5-5", usage) == expected


def test_unknown_model_is_refused() -> None:
    with pytest.raises(UnknownModelPriceError, match="claude-imaginary"):
        price_for("claude-imaginary")


# ---- Message Batches: 50 % of standard, read from the pricing page on 2026-12-17 ----


def test_batch_prices_match_the_official_page_as_checked() -> None:
    """Opus 5.5 batch 2 / 10; Haiku 5.5 batch 0.05 / 0.25 and 0.25 / 1.25 above 100,000 tokens."""
    assert str(BATCH_PRICES_CHECKED_ON) == "2026-12-17"
    assert Decimal("0.5") == BATCH_DISCOUNT
    million = TokenUsage(input_tokens=1_000_000, output_tokens=1_000_000)
    assert cost_usd("claude-opus-5-5", million, batch=True) == Decimal("2") + Decimal("10")
    small = TokenUsage(input_tokens=1_000_000 - 1, output_tokens=0)
    assert cost_usd("claude-haiku-5-5", TokenUsage(100_000, 0), batch=True) == Decimal("0.005")
    assert cost_usd("claude-haiku-5-5", TokenUsage(0, 1_000_000), batch=True) == Decimal("0.25")
    long_prompt = TokenUsage(input_tokens=100_001, output_tokens=1_000_000)
    expected = Decimal(100_001) * Decimal("0.25") / 1_000_000 + Decimal("1.25")
    assert cost_usd("claude-haiku-5-5", long_prompt, batch=True) == expected
    assert small.prompt_tokens > 100_000  # the tier is chosen first, then halved


def test_batch_cost_is_exactly_half_of_the_standard_cost() -> None:
    usage = TokenUsage(input_tokens=37_000, output_tokens=2_300, cache_read_input_tokens=500)
    for model in ("claude-opus-5-5", "claude-haiku-5-5"):
        assert cost_usd(model, usage, batch=True) * 2 == cost_usd(model, usage)
        assert cost_usd(model, usage, batch=False) == cost_usd(model, usage)
