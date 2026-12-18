"""Token prices and cost calculation (ADR 0014).

Prices are copied from the official pricing page on the date below, never from memory.
They are in USD per million tokens (MTok), as Anthropic bills. Re-check the page and
update this table (and the date) when a model is added or prices change; a test pins
the values so a change is always deliberate.

First-party Claude API pricing is modelled, standard and Message Batches (task 2.6): no
fast mode, no `inference_geo: "us"` multiplier. The client never sends the parameters
that turn those on.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from lifesciences_platform.common.llm.errors import UnknownModelPriceError

PRICES_SOURCE_URL = "https://platform.claude.com/docs/en/about-claude/pricing"
PRICES_CHECKED_ON = date(2026, 12, 3)

# Message Batches: "All usage is charged at 50 percent of the standard API prices", input and
# output. The tier (Haiku's long-prompt tier) is chosen first, then halved: the pricing page
# lists Opus 5.5 at 2 / 10 and Haiku 5.5 at 0.05 / 0.25 (0.25 / 1.25 above 100,000 prompt
# tokens) USD per MTok. Read on 2026-12-17 (batch page and pricing page); a test pins them.
BATCH_DISCOUNT = Decimal("0.5")
BATCH_PRICES_CHECKED_ON = date(2026, 12, 17)

ONE_MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class PriceTier:
    """USD per million tokens for each kind of token."""

    input: Decimal
    cache_write_5m: Decimal
    cache_write_1h: Decimal
    cache_read: Decimal
    output: Decimal  # thinking tokens are output tokens


@dataclass(frozen=True)
class ModelPrice:
    """A model's prices. Some models charge more above a prompt-length threshold."""

    standard: PriceTier
    long_prompt: PriceTier | None = None
    # Prompts with MORE than this many tokens use `long_prompt`.
    long_prompt_threshold: int | None = None

    def tier_for(self, prompt_tokens: int) -> PriceTier:
        if (
            self.long_prompt is not None
            and self.long_prompt_threshold is not None
            and prompt_tokens > self.long_prompt_threshold
        ):
            return self.long_prompt
        return self.standard


def _tier(input_: str, write_5m: str, write_1h: str, read: str, output: str) -> PriceTier:
    return PriceTier(
        input=Decimal(input_),
        cache_write_5m=Decimal(write_5m),
        cache_write_1h=Decimal(write_1h),
        cache_read=Decimal(read),
        output=Decimal(output),
    )


# Keyed by model id. These ids are price data, not a choice of model: which model runs
# comes from Settings (LLM_DEFAULT_MODEL, LLM_COMPARISON_MODEL).
PRICES: dict[str, ModelPrice] = {
    "claude-opus-5-5": ModelPrice(standard=_tier("4", "5", "8", "0.20", "20")),
    # "for prompts up to 100,000 tokens" / "for prompts over 100,000 tokens"; prompt
    # length counts input, cache reads and cache writes.
    "claude-haiku-5-5": ModelPrice(
        standard=_tier("0.10", "0.125", "0.20", "0.01", "0.50"),
        long_prompt=_tier("0.50", "0.625", "1", "0.05", "2.50"),
        long_prompt_threshold=100_000,
    ),
}


def price_for(model: str) -> ModelPrice:
    """The model's prices, or an error: an unpriced model cannot be kept under the cap."""
    try:
        return PRICES[model]
    except KeyError:
        raise UnknownModelPriceError(
            f"No price recorded for model {model!r}. Add it to "
            f"common/llm/pricing.py from {PRICES_SOURCE_URL} before using it."
        ) from None


@dataclass(frozen=True)
class TokenUsage:
    """The billable token counts of one response (from the API's `usage` object)."""

    input_tokens: int
    output_tokens: int  # authoritative billed total, thinking included
    cache_read_input_tokens: int = 0
    cache_write_5m_input_tokens: int = 0
    cache_write_1h_input_tokens: int = 0
    thinking_tokens: int = 0  # part of output_tokens; recorded for observability only

    @property
    def prompt_tokens(self) -> int:
        """What the pricing page calls prompt length."""
        return (
            self.input_tokens
            + self.cache_read_input_tokens
            + self.cache_write_5m_input_tokens
            + self.cache_write_1h_input_tokens
        )


def cost_usd(model: str, usage: TokenUsage, *, batch: bool = False) -> Decimal:
    """Exact cost of one response in USD, from the price table (`batch`: at batch prices)."""
    tier = price_for(model).tier_for(usage.prompt_tokens)
    total = (
        usage.input_tokens * tier.input
        + usage.cache_read_input_tokens * tier.cache_read
        + usage.cache_write_5m_input_tokens * tier.cache_write_5m
        + usage.cache_write_1h_input_tokens * tier.cache_write_1h
        + usage.output_tokens * tier.output
    )
    cost = total / ONE_MILLION
    return cost * BATCH_DISCOUNT if batch else cost
