"""Configuration settings for PromptIQ."""
from __future__ import annotations
import os

from typing import Optional

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings."""

    # Server settings
    proxy_host: str = "0.0.0.0"
    proxy_port: int = 8000

    # Trend Micro endpoint
    trend_micro_endpoint: str = "https://api.rdsec.trendmicro.com/prod/aiendpoint"

    # Intelligence layer settings
    classification_confidence_threshold: float = 0.7
    classification_cache_size: int = 1000
    classification_cache_ttl: int = 3600

    #Auth
    promptiq_token: str  = os.getenv("PROMPTIQ_TOKEN", "")
    promptiq_api_key: str = ""

    # Default provider
    default_provider: str = "anthropic"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


_settings: Optional[Settings] = None


def get_settings() -> Settings:
    """Get cached settings instance."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
