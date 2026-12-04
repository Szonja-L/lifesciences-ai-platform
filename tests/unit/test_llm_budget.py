"""Budget rules without a database (ADR 0014)."""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from lifesciences_platform.common.llm.budget import (
    FIXED_INPUT_ALLOWANCE_TOKENS,
    ensure_within_budget,
    month_start,
    require_budget_settings,
    worst_case_cost_usd,
    worst_case_input_tokens,
)
from lifesciences_platform.common.llm.errors import (
    BudgetExceededError,
    BudgetNotConfiguredError,
    UnknownModelPriceError,
)


def test_worst_case_input_counts_utf8_bytes_plus_allowance() -> None:
    # "é" is two bytes in UTF-8, so it counts as two possible tokens.
    assert worst_case_input_tokens("abc", "é") == 5 + FIXED_INPUT_ALLOWANCE_TOKENS


def test_worst_case_cost_uses_max_tokens_for_output() -> None:
    # Opus 5.5: 10,000 x $4/M + 16,000 x $20/M
    cost = worst_case_cost_usd("claude-opus-5-5", input_tokens=10_000, max_tokens=16_000)
    assert cost == Decimal("0.36")


def test_worst_case_cost_uses_long_prompt_tier_when_bound_crosses_it() -> None:
    cost = worst_case_cost_usd("claude-haiku-5-5", input_tokens=200_000, max_tokens=0)
    assert cost == Decimal("0.1")  # 200,000 x $0.50/M, not $0.10/M


def test_worst_case_cost_refuses_unpriced_model() -> None:
    with pytest.raises(UnknownModelPriceError):
        worst_case_cost_usd("claude-imaginary", input_tokens=1, max_tokens=1)


@pytest.mark.parametrize(
    ("cap", "rate", "missing"),
    [
        (None, 0.9, "LLM_MONTHLY_BUDGET_EUR"),
        (30.0, None, "LLM_EUR_PER_USD"),
        (None, None, "LLM_MONTHLY_BUDGET_EUR and LLM_EUR_PER_USD"),
    ],
)
def test_missing_budget_settings_fail_closed(
    cap: float | None, rate: float | None, missing: str
) -> None:
    with pytest.raises(BudgetNotConfiguredError, match=missing):
        require_budget_settings(cap, rate)


def test_budget_settings_become_exact_decimals() -> None:
    assert require_budget_settings(30.1, 0.92) == (Decimal("30.1"), Decimal("0.92"))


def test_call_that_fits_exactly_is_allowed() -> None:
    ensure_within_budget(
        cap_eur=Decimal("10"), committed_eur=Decimal("9.5"), worst_case_eur=Decimal("0.5")
    )


def test_call_that_could_pass_the_cap_is_refused() -> None:
    with pytest.raises(BudgetExceededError) as caught:
        ensure_within_budget(
            cap_eur=Decimal("10"), committed_eur=Decimal("9.5"), worst_case_eur=Decimal("0.51")
        )
    assert caught.value.committed_eur == Decimal("9.5")
    assert "LLM_MONTHLY_BUDGET_EUR" in str(caught.value)


def test_zero_cap_refuses_even_a_free_call() -> None:
    with pytest.raises(BudgetExceededError):
        ensure_within_budget(
            cap_eur=Decimal(0), committed_eur=Decimal(0), worst_case_eur=Decimal(0)
        )


def test_month_start_is_utc() -> None:
    # 00:30 on 1 December in UTC+2 is still 30 November in UTC.
    local = datetime(2026, 12, 1, 0, 30, tzinfo=timezone(timedelta(hours=2)))
    assert month_start(local) == datetime(2026, 11, 1, tzinfo=UTC)


def test_month_start_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        month_start(datetime(2026, 12, 3))
