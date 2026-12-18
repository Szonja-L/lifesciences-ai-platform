"""Monthly budget rules (ADR 0014). Pure functions: no database, no network.

The rule: before a live call, the client works out the most the call could cost. It
refuses the call if this month's committed spend plus that worst case would exceed
LLM_MONTHLY_BUDGET_EUR. "Committed" means real costs of finished calls plus the
worst-case reservations of calls still in flight (or that crashed mid-call).

The worst case is an upper bound, not an estimate:
- Input tokens: at most one token per UTF-8 byte of the text we send (a token always
  covers at least one byte), plus a fixed allowance for message framing and the
  system prompt the API adds for structured outputs. The JSON schema is counted by
  its bytes too.
- Output tokens: at most `max_tokens`, which includes thinking.
- Prices: the tier the upper-bound prompt length falls in, so a long-prompt surcharge
  is never missed.
The bound is deliberately loose (roughly 3-4x a real call); it only bites near the cap.
"""

from datetime import UTC, datetime
from decimal import Decimal

from lifesciences_platform.common.llm.errors import BudgetExceededError, BudgetNotConfiguredError
from lifesciences_platform.common.llm.pricing import BATCH_DISCOUNT, ONE_MILLION, price_for

# Message framing plus the API's own structured-output system prompt. The pricing page
# lists comparable fixed overheads (for example 286 tokens for the tool-use prompt on
# Opus 5.5); 2,000 leaves a wide margin. An assumption, recorded in ADR 0014.
FIXED_INPUT_ALLOWANCE_TOKENS = 2_000


def worst_case_input_tokens(*texts: str) -> int:
    """Upper bound on billed input tokens for a request made of these texts."""
    return sum(len(text.encode("utf-8")) for text in texts) + FIXED_INPUT_ALLOWANCE_TOKENS


def worst_case_cost_usd(
    model: str, *, input_tokens: int, max_tokens: int, batch: bool = False
) -> Decimal:
    """Most a call could cost in USD. Raises UnknownModelPriceError for an unpriced model.

    With `batch`, the same bound at batch prices (half), because that is what is billed.
    """
    tier = price_for(model).tier_for(input_tokens)
    cost = (input_tokens * tier.input + max_tokens * tier.output) / ONE_MILLION
    return cost * BATCH_DISCOUNT if batch else cost


def usd_to_eur(amount_usd: Decimal, eur_per_usd: Decimal) -> Decimal:
    return amount_usd * eur_per_usd


def require_budget_settings(
    cap_eur: float | None, eur_per_usd: float | None
) -> tuple[Decimal, Decimal]:
    """Both settings as Decimals, or BudgetNotConfiguredError (fail closed)."""
    missing = [
        name
        for name, value in (
            ("LLM_MONTHLY_BUDGET_EUR", cap_eur),
            ("LLM_EUR_PER_USD", eur_per_usd),
        )
        if value is None
    ]
    if missing:
        raise BudgetNotConfiguredError(
            f"Live LLM calls are refused because {' and '.join(missing)} "
            "is not set (see .env.example)."
        )
    assert cap_eur is not None and eur_per_usd is not None  # narrowed above
    # str() first, so 0.1 becomes Decimal("0.1") rather than its binary approximation.
    return Decimal(str(cap_eur)), Decimal(str(eur_per_usd))


def ensure_within_budget(
    *, cap_eur: Decimal, committed_eur: Decimal, worst_case_eur: Decimal
) -> None:
    """Raise BudgetExceededError unless committed + worst case stays within the cap.

    A cap of 0 therefore refuses every live call.
    """
    if committed_eur + worst_case_eur > cap_eur or cap_eur == 0:
        raise BudgetExceededError(
            cap_eur=cap_eur, committed_eur=committed_eur, worst_case_eur=worst_case_eur
        )


def month_start(now: datetime) -> datetime:
    """Start of the calendar month (UTC) that `now` falls in. Budgets reset on the 1st."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    utc_now = now.astimezone(UTC)
    return utc_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
