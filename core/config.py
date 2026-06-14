"""
core/config.py
──────────────
Single source of truth for all configuration.
Uses pydantic-settings: reads from .env, environment variables, or defaults.
Every part of the system imports from here — no scattered os.getenv() calls.
"""

from __future__ import annotations
from functools import lru_cache
from pydantic_settings import BaseSettings
from pydantic import Field, field_validator


class Settings(BaseSettings):
    # ── API Keys ──────────────────────────────────────────────────────────────
    anthropic_api_key: str = Field(..., env="ANTHROPIC_API_KEY")
    fred_api_key: str      = Field("", env="FRED_API_KEY")

    # ── Model config ──────────────────────────────────────────────────────────
    claude_model: str      = "claude-sonnet-4-20250514"  # Most capable model
    claude_max_tokens: int = 2048
    claude_temperature: float = 0.1     # Low temp for consistent structured output

    # ── Platform ──────────────────────────────────────────────────────────────
    platform_name: str     = "QuantIntel Pro"
    platform_version: str  = "2.0.0"
    environment: str       = Field("development", env="ENVIRONMENT")

    # ── Watchlist ──────────────────────────────────────────────────────────────
    watchlist: str         = Field("NVDA,AAPL,MSFT,GOOGL,AMZN,TSLA,META,JPM", env="WATCHLIST")

    @property
    def default_tickers(self) -> list[str]:
        return [t.strip().upper() for t in self.watchlist.split(",") if t.strip()]

    # ── Vector DB ─────────────────────────────────────────────────────────────
    qdrant_host: str       = Field("localhost", env="QDRANT_HOST")
    qdrant_port: int       = Field(6333, env="QDRANT_PORT")
    qdrant_in_memory: bool = Field(True, env="QDRANT_IN_MEMORY")
    embedding_model: str   = "all-MiniLM-L6-v2"
    vector_dim: int        = 384

    # ── Server ────────────────────────────────────────────────────────────────
    api_host: str          = Field("0.0.0.0", env="API_HOST")
    api_port: int          = Field(8000, env="API_PORT")
    api_reload: bool       = Field(True, env="API_RELOAD")
    cors_origins: list[str] = ["*"]

    # ── Risk parameters ───────────────────────────────────────────────────────
    portfolio_value: float = 100_000.0
    max_position_pct: float = 0.40          # No single position > 40%
    min_position_pct: float = 0.05          # Minimum 5% per holding
    risk_free_rate: float   = 0.05          # Annual, used in Sharpe calc
    max_portfolio_risk_pct: float = 0.02    # 2% VaR limit per trade

    # ── Backtest ──────────────────────────────────────────────────────────────
    backtest_start: str    = "2019-01-01"
    backtest_end: str      = "2024-12-31"
    rsi_period: int        = 14
    rsi_oversold: float    = 40.0
    rsi_overbought: float  = 68.0

    # ── Rate limiting ─────────────────────────────────────────────────────────
    agent_pause_seconds: float = 0.1       # Minimal pause between Claude API calls
    max_concurrent_tickers: int = 3        # Parallel ticker analysis cap

    # ── Paths ─────────────────────────────────────────────────────────────────
    reports_dir: str       = "reports"
    log_level: str         = Field("INFO", env="LOG_LEVEL")

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


@lru_cache()
def get_settings() -> Settings:
    """Cached settings instance — loaded once, reused everywhere."""
    return Settings()


# Convenience alias
cfg = get_settings
