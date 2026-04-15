import pytest
from backend.routing.model_costs import get_cost_for_tokens, MODEL_COSTS


def test_known_model_returns_cost():
    cost = get_cost_for_tokens("claude-haiku-4-5", input_tokens=1000, output_tokens=500)
    # input: 1000 * 0.001 / 1000 = 0.001, output: 500 * 0.005 / 1000 = 0.0025
    assert cost == pytest.approx(0.001 * 1 + 0.005 * 0.5)


def test_alias_resolves_correctly():
    cost_alias = get_cost_for_tokens("claude-4.5-haiku", 1000, 500)
    cost_full = get_cost_for_tokens("claude-haiku-4-5", 1000, 500)
    assert cost_alias == cost_full


def test_unknown_model_returns_none():
    assert get_cost_for_tokens("gpt-4-turbo", 1000, 500) is None
    assert get_cost_for_tokens("", 1000, 500) is None


def test_zero_tokens_returns_zero():
    assert get_cost_for_tokens("claude-sonnet-4-6", 0, 0) == pytest.approx(0.0)


def test_model_costs_has_required_models():
    required = [
        "claude-opus-4-6", "claude-sonnet-4-6",
        "claude-haiku-4-5", "claude-sonnet-4-5", "claude-opus-4-5",
        "claude-opus-4-1", "claude-sonnet-4", "claude-opus-4",
        "claude-4.5-haiku", "claude-4.5-sonnet", "claude-4.6-sonnet", "claude-4.6-opus",
    ]
    for model in required:
        assert model in MODEL_COSTS, f"Missing model: {model}"


def test_negative_tokens_raises_value_error():
    with pytest.raises(ValueError, match="non-negative"):
        get_cost_for_tokens("claude-haiku-4-5", -1, 100)
    with pytest.raises(ValueError, match="non-negative"):
        get_cost_for_tokens("claude-haiku-4-5", 100, -1)
