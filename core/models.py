"""
core/models.py
──────────────
All Pydantic v2 data models used across the platform.
Typed, validated, serialisable to JSON.
One file — no hunting across modules for the right schema.
"""

from __future__ import annotations
from datetime import datetime
from typing import Optional, Any
from enum import Enum
from pydantic import BaseModel, Field


# ─────────────────────────────────────────────────────────────────────────────
# ENUMS
# ─────────────────────────────────────────────────────────────────────────────

class Signal(str, Enum):
    BUY  = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"

class RiskLevel(str, Enum):
    LOW        = "Low"
    MEDIUM     = "Medium"
    MEDIUM_HIGH = "Medium-High"
    HIGH       = "High"
    VERY_HIGH  = "Very High"

class MarketRegime(str, Enum):
    TRENDING_UP   = "Trending Up"
    TRENDING_DOWN = "Trending Down"
    RANGING       = "Ranging"
    BREAKOUT      = "Breakout"
    TOPPING       = "Topping"
    BOTTOMING     = "Bottoming"

class SentimentLabel(str, Enum):
    VERY_BEARISH = "Very Bearish"
    BEARISH      = "Bearish"
    NEUTRAL      = "Neutral"
    BULLISH      = "Bullish"
    VERY_BULLISH = "Very Bullish"

class TimeHorizon(str, Enum):
    SHORT  = "Short (1-5 days)"
    MEDIUM = "Medium (2-6 weeks)"
    LONG   = "Long (3-12 months)"

class Environment(str, Enum):
    RISK_ON  = "Risk-On"
    RISK_OFF = "Risk-Off"
    NEUTRAL  = "Neutral"


# ─────────────────────────────────────────────────────────────────────────────
# MARKET DATA MODELS
# ─────────────────────────────────────────────────────────────────────────────

class PriceData(BaseModel):
    ticker:       str
    current:      float
    change_1d:    float
    change_1m:    float
    change_3m:    float
    volume_avg:   int
    volume_today: int
    high_52w:     float
    low_52w:      float
    market_cap_b: float
    pe_ratio:     Optional[float] = None
    sector:       str = "Unknown"
    prices_30d:   list[float] = Field(default_factory=list)

class TechnicalIndicators(BaseModel):
    ticker:              str
    rsi:                 float
    macd:                float
    macd_signal:         float
    macd_histogram:      float
    sma20:               float
    sma50:               float
    sma200:              float
    bb_upper:            float
    bb_lower:            float
    bb_mid:              float
    atr:                 float
    price_vs_sma50:      float
    price_vs_sma200:     float
    technical_signals:   list[str] = Field(default_factory=list)

class NewsArticle(BaseModel):
    title:     str
    summary:   str = ""
    link:      str = ""
    published: str = ""
    ticker:    str

class EconomicData(BaseModel):
    fed_funds_rate: Optional[dict] = None
    inflation_cpi:  Optional[dict] = None
    gdp:            Optional[dict] = None
    unemployment:   Optional[dict] = None
    yield_curve:    Optional[dict] = None
    vix:            Optional[dict] = None
    interpretation: str = ""

class MarketSnapshot(BaseModel):
    ticker:     str
    price:      PriceData
    technicals: Optional[TechnicalIndicators] = None
    news:       list[NewsArticle] = Field(default_factory=list)


# ─────────────────────────────────────────────────────────────────────────────
# AGENT OUTPUT MODELS
# ─────────────────────────────────────────────────────────────────────────────

class ResearchOutput(BaseModel):
    ticker:                  str
    sentiment_score:         float = Field(ge=-1.0, le=1.0)
    sentiment_label:         SentimentLabel
    key_insights:            list[str]
    bullish_catalysts:       list[str]
    bearish_risks:           list[str]
    earnings_context:        str = ""
    analyst_consensus:       str = ""
    recommendation_context:  str = ""

class MarketIntelOutput(BaseModel):
    ticker:               str
    market_regime:        MarketRegime
    trend_strength:       str
    momentum:             str
    volume_signal:        str
    key_support_levels:   list[float]
    key_resistance_levels: list[float]
    volatility_assessment: str
    entry_quality:        str
    technical_score:      int = Field(ge=1, le=10)
    key_observations:     list[str]
    risk_reward_comment:  str = ""

class SignalOutput(BaseModel):
    ticker:                str
    signal:                Signal
    confidence:            int = Field(ge=0, le=100)
    time_horizon:          TimeHorizon
    entry_price:           float
    target_price:          float
    stop_loss:             float
    risk_reward_ratio:     float
    position_sizing_note:  str = ""
    signal_drivers:        list[str]
    invalidation_triggers: list[str]
    summary:               str

class PositionRecommendation(BaseModel):
    max_shares:       int
    max_position_usd: float
    portfolio_pct:    float
    sizing_rationale: str

class RiskOutput(BaseModel):
    ticker:                  str
    overall_risk_level:      RiskLevel
    risk_score:              int = Field(ge=1, le=10)
    var_assessment:          str
    sharpe_assessment:       str
    drawdown_assessment:     str
    volatility_regime:       str
    position_recommendation: PositionRecommendation
    key_risks:               list[str]
    risk_mitigation:         list[str]
    risk_summary:            str

class BacktestRawMetrics(BaseModel):
    annual_return_pct:  float
    sharpe_ratio:       float
    max_drawdown_pct:   float
    alpha_vs_bh_pct:    float

class BacktestOutput(BaseModel):
    ticker:                   str
    strategy_grade:           str
    beats_buyhold:            bool
    sharpe_interpretation:    str
    drawdown_interpretation:  str
    win_rate_interpretation:  str
    strategy_strengths:       list[str]
    strategy_weaknesses:      list[str]
    reliability_warnings:     list[str]
    performance_summary:      str
    deployment_recommendation: str
    raw_metrics:              BacktestRawMetrics

class PortfolioOutput(BaseModel):
    portfolio_weights:              dict[str, float]
    cash_allocation_pct:            int
    expected_portfolio_return_pct:  float
    expected_portfolio_sharpe:      float
    largest_position:               str
    sector_breakdown:               dict[str, str]
    portfolio_construction_notes:   list[str]
    rebalancing_frequency:          str
    portfolio_summary:              str


# ─────────────────────────────────────────────────────────────────────────────
# REPORT MODELS
# ─────────────────────────────────────────────────────────────────────────────

class Opportunity(BaseModel):
    rank:       int
    ticker:     str
    signal:     Signal
    confidence: int
    thesis:     str
    target:     float
    stop:       float
    catalyst:   str

class MacroAssessment(BaseModel):
    environment:  Environment
    key_themes:   list[str]
    macro_outlook: str

class PortfolioRecommendation(BaseModel):
    allocation:      dict[str, float]
    cash_buffer_pct: int
    expected_return: float
    rationale:       str

class RiskDashboard(BaseModel):
    overall_risk:   str
    biggest_risk:   str
    risk_mitigants: list[str]

class StrategyPerformance(BaseModel):
    headline:          str
    best_ticker:       str
    avg_annual_return: float
    avg_sharpe:        float
    avg_max_drawdown:  float

class InvestmentReport(BaseModel):
    report_title:            str
    report_date:             str
    executive_summary:       str
    macro_assessment:        MacroAssessment
    top_opportunities:       list[Opportunity]
    portfolio_recommendation: PortfolioRecommendation
    risk_dashboard:          RiskDashboard
    strategy_performance:    StrategyPerformance
    watchlist_summary:       dict[str, Any]
    disclaimer:              str
    next_review_date:        str


# ─────────────────────────────────────────────────────────────────────────────
# API REQUEST / RESPONSE MODELS
# ─────────────────────────────────────────────────────────────────────────────

class AnalysisRequest(BaseModel):
    tickers:          list[str] = ["NVDA", "AAPL", "MSFT"]
    include_backtest: bool      = True
    portfolio_value:  float     = 100_000.0

    model_config = {
        "json_schema_extra": {
            "example": {
                "tickers":          ["NVDA", "AAPL", "MSFT", "GOOGL"],
                "include_backtest": True,
                "portfolio_value":  100000.0,
            }
        }
    }

class QuickSignalResponse(BaseModel):
    ticker:       str
    price:        float
    signal:       Signal
    confidence:   int
    target:       float
    stop_loss:    float
    time_horizon: str
    summary:      str
    sentiment:    str
    regime:       str
    timestamp:    str

class PipelineStatus(BaseModel):
    job_id:      str
    status:      str              # queued | running | complete | error
    stage:       str
    progress:    int              # 0-100
    tickers:     list[str]
    started_at:  str
    message:     str = ""

class AnalysisResult(BaseModel):
    job_id:      str
    status:      str
    tickers:     list[str]
    elapsed_sec: float
    report_path: Optional[str] = None
    signals:     dict[str, Any] = Field(default_factory=dict)
    portfolio:   dict[str, Any] = Field(default_factory=dict)
    report:      Optional[dict] = None

class HealthResponse(BaseModel):
    status:      str
    platform:    str
    version:     str
    environment: str
    timestamp:   str
    agents:      list[str]
    uptime_sec:  float
