"""Static cost lookup table for Claude models (source: Anthropic pricing, March 2026)."""

from typing import Optional

# USD per 1K tokens (converted from Anthropic per-1M pricing)
MODEL_COSTS: dict[str, dict[str, float]] = {
    # Claude 4.6
    "claude-opus-4-6":              {"input": 0.005000, "output": 0.025000},
    "claude-sonnet-4-6":            {"input": 0.003000, "output": 0.015000},
    # Claude 4.5
    "claude-haiku-4-5":             {"input": 0.001000, "output": 0.005000},
    "claude-haiku-4-5-20251001":    {"input": 0.001000, "output": 0.005000},
    "claude-sonnet-4-5":            {"input": 0.003000, "output": 0.015000},
    "claude-sonnet-4-5-20250929":   {"input": 0.003000, "output": 0.015000},
    "claude-opus-4-5":              {"input": 0.005000, "output": 0.025000},
    "claude-opus-4-5-20251101":     {"input": 0.005000, "output": 0.025000},
    # Claude 4.1
    "claude-opus-4-1":              {"input": 0.015000, "output": 0.075000},
    "claude-opus-4-1-20250805":     {"input": 0.015000, "output": 0.075000},
    # Claude 4
    "claude-sonnet-4":              {"input": 0.003000, "output": 0.015000},
    "claude-sonnet-4-20250514":     {"input": 0.003000, "output": 0.015000},
    "claude-opus-4":                {"input": 0.015000, "output": 0.075000},
    "claude-opus-4-20250514":       {"input": 0.015000, "output": 0.075000},
    # User-facing aliases (as seen in Claude Code request bodies)
    "claude-4.5-haiku":             {"input": 0.001000, "output": 0.005000},
    "claude-4.5-sonnet":            {"input": 0.003000, "output": 0.015000},
    "claude-4.6-sonnet":            {"input": 0.003000, "output": 0.015000},
    "claude-4.6-opus":              {"input": 0.005000, "output": 0.025000},
}


def get_cost_for_tokens(
    model: str,
    input_tokens: int,
    output_tokens: int,
) -> Optional[float]:
    """
    Calculate USD cost for the given model and token counts.

    Model name matching is case-insensitive.
    Returns None if the model is not in the lookup table.
    Cost = (input_tokens * input_rate + output_tokens * output_rate) / 1000

    Raises:
        ValueError: If input_tokens or output_tokens is negative.
    """
    if input_tokens < 0 or output_tokens < 0:
        raise ValueError("input_tokens and output_tokens must be non-negative")
    if not model:
        return None
    rates = MODEL_COSTS.get(model.lower())
    if rates is None:
        return None
    return (input_tokens * rates["input"] + output_tokens * rates["output"]) / 1000
