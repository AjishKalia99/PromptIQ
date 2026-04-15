"""Model tier configuration mapping."""
from __future__ import annotations

from enum import Enum
from typing import TypedDict, Dict


class ModelTier(str, Enum):
    """Model tier levels."""
    BUDGET = "budget"
    MID = "mid"
    PREMIUM = "premium"


class ModelProvider(str, Enum):
    """AI model providers."""
    ANTHROPIC = "anthropic"
    OPENAI = "openai"


class ModelConfig(TypedDict):
    """Model configuration details."""
    name: str
    provider: ModelProvider
    max_tokens: int
    cost_per_1k_input: float
    cost_per_1k_output: float


# Model tier mappings
MODEL_TIERS: Dict[ModelTier, Dict[ModelProvider, ModelConfig]] = {
    ModelTier.BUDGET: {
        ModelProvider.ANTHROPIC: {
            "name": "claude-haiku-4-5",
            "provider": ModelProvider.ANTHROPIC,
            "max_tokens": 8192,
            "cost_per_1k_input": 0.0008,
            "cost_per_1k_output": 0.0040,
        },
        ModelProvider.OPENAI: {
            "name": "gpt-3-5-turbo",
            "provider": ModelProvider.OPENAI,
            "max_tokens": 4096,
            "cost_per_1k_input": 0.0005,
            "cost_per_1k_output": 0.0015,
        },
    },
    ModelTier.MID: {
        ModelProvider.ANTHROPIC: {
            "name": "claude-sonnet-4-6",
            "provider": ModelProvider.ANTHROPIC,
            "max_tokens": 8192,
            "cost_per_1k_input": 0.003,
            "cost_per_1k_output": 0.015,
        },
        ModelProvider.OPENAI: {
            "name": "gpt-4",
            "provider": ModelProvider.OPENAI,
            "max_tokens": 8192,
            "cost_per_1k_input": 0.030,
            "cost_per_1k_output": 0.060,
        },
    },
    ModelTier.PREMIUM: {
        ModelProvider.ANTHROPIC: {
            "name": "claude-opus-4-6",
            "provider": ModelProvider.ANTHROPIC,
            "max_tokens": 8192,
            "cost_per_1k_input": 0.015,
            "cost_per_1k_output": 0.075,
        },
        ModelProvider.OPENAI: {
            "name": "gpt-4-turbo",
            "provider": ModelProvider.OPENAI,
            "max_tokens": 8192,
            "cost_per_1k_input": 0.010,
            "cost_per_1k_output": 0.030,
        },
    },
}


def get_model_config(tier: ModelTier, provider: ModelProvider) -> ModelConfig:
    """Get model configuration for a tier and provider."""
    return MODEL_TIERS[tier][provider]


def get_available_providers(tier: ModelTier) -> list[ModelProvider]:
    """Get available providers for a tier."""
    return list(MODEL_TIERS[tier].keys())
