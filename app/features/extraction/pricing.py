"""Decimal token-cost estimation helpers for Anthropic extraction models."""

from decimal import Decimal

from app.features.extraction.protocol import TokenUsage

# Dec 2026 published pricing per 1M tokens (USD) for standard <=100K prompts.
_PRICING_PER_M: dict[str, tuple[Decimal, Decimal, Decimal, Decimal]] = {
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50"), Decimal("0.01"), Decimal("0.125")),
    "claude-sonnet-5-6": (Decimal("2.00"), Decimal("10.00"), Decimal("0.10"), Decimal("2.50")),
    "claude-sonnet-5-5": (Decimal("2.00"), Decimal("10.00"), Decimal("0.10"), Decimal("2.50")),
    "claude-haiku-4-5-20251001": (
        Decimal("1.00"),
        Decimal("5.00"),
        Decimal("0.10"),
        Decimal("1.25"),
    ),
}
_DEFAULT_PRICE = (Decimal("0.10"), Decimal("0.50"), Decimal("0.01"), Decimal("0.125"))


def estimate_cost_usd(model_id: str, usage: TokenUsage) -> Decimal:
    """Compute exact estimated API cost in USD using Decimal (never float)."""
    inp_rate, out_rate, cache_read_rate, cache_write_rate = _PRICING_PER_M.get(
        model_id, _DEFAULT_PRICE
    )
    million = Decimal("1000000")
    cost = (
        Decimal(usage.input_tokens) * inp_rate
        + Decimal(usage.output_tokens) * out_rate
        + Decimal(usage.cache_read_tokens) * cache_read_rate
        + Decimal(usage.cache_creation_tokens) * cache_write_rate
    ) / million
    return cost.quantize(Decimal("0.000001"))
