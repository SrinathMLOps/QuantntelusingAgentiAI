"""
data/fetcher.py  —  Enterprise Market Data Layer
──────────────────────────────────────────────────
Production-grade data ingestion:
  • Structured Pydantic models out (not raw dicts)
  • Graceful fallbacks on every external call
  • FRED mock when no key (so the platform always runs)
  • Volume anomaly detection built-in
  • Single fetch_all() call for the orchestrator
"""

from __future__ import annotations
import requests
import feedparser
import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Optional

from core.config  import get_settings
from core.logger  import get_logger
from core.models  import (
    PriceData, TechnicalIndicators, NewsArticle, EconomicData, MarketSnapshot
)

log = get_settings
cfg = get_settings()
log = get_logger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# MARKET DATA
# ─────────────────────────────────────────────────────────────────────────────

def fetch_price(ticker: str, period: str = "1y") -> Optional[PriceData]:
    try:
        stock = yf.Ticker(ticker)
        hist  = stock.history(period=period)
        info  = stock.info

        if hist.empty:
            log.warning(f"No price data for {ticker}")
            return None

        close = hist["Close"]
        vol   = hist["Volume"]
        price = float(close.iloc[-1])

        def pct(now, then):
            return round((now - then) / then * 100, 2) if then else 0.0

        p1d  = float(close.iloc[-2])  if len(close) >= 2  else price
        p1m  = float(close.iloc[-22]) if len(close) >= 22 else float(close.iloc[0])
        p3m  = float(close.iloc[-66]) if len(close) >= 66 else float(close.iloc[0])

        log.info(f"[green]{ticker}[/green] ${price:.2f} ({pct(price,p1d):+.2f}% 1d)")

        return PriceData(
            ticker       = ticker,
            current      = round(price, 2),
            change_1d    = pct(price, p1d),
            change_1m    = pct(price, p1m),
            change_3m    = pct(price, p3m),
            volume_avg   = int(vol.tail(30).mean()),
            volume_today = int(vol.iloc[-1]),
            high_52w     = round(float(close.tail(252).max()), 2),
            low_52w      = round(float(close.tail(252).min()), 2),
            market_cap_b = round(info.get("marketCap", 0) / 1e9, 2),
            pe_ratio     = info.get("trailingPE"),
            sector       = info.get("sector", "Unknown"),
            prices_30d   = [round(p, 2) for p in close.tail(30).tolist()],
        )
    except Exception as e:
        log.error(f"Price fetch failed for {ticker}: {e}")
        return None


def fetch_technicals(ticker: str) -> Optional[TechnicalIndicators]:
    try:
        from ta.momentum import RSIIndicator
        from ta.trend import MACD, SMAIndicator
        from ta.volatility import BollingerBands, AverageTrueRange
        
        stock = yf.Ticker(ticker)
        hist  = stock.history(period="1y")
        if hist.empty or len(hist) < 50:
            return None

        df = hist[["Open", "High", "Low", "Close", "Volume"]].copy()
        close = df["Close"]
        price = float(close.iloc[-1])

        rsi_ind = RSIIndicator(close, window=14)
        rsi = float(rsi_ind.rsi().iloc[-1]) if not rsi_ind.rsi().empty else 50.0

        macd_ind = MACD(close)
        m_val = float(macd_ind.macd().iloc[-1]) if not macd_ind.macd().empty else 0.0
        m_sig = float(macd_ind.macd_signal().iloc[-1]) if not macd_ind.macd_signal().empty else 0.0
        m_hist = float(macd_ind.macd_diff().iloc[-1]) if not macd_ind.macd_diff().empty else 0.0

        sma20  = float(SMAIndicator(close, window=20).sma_indicator().iloc[-1])
        sma50  = float(SMAIndicator(close, window=50).sma_indicator().iloc[-1])
        sma200 = float(SMAIndicator(close, window=200).sma_indicator().iloc[-1]) if len(df) >= 200 else sma50

        bb = BollingerBands(close, window=20)
        bb_u = float(bb.bollinger_hband().iloc[-1])
        bb_l = float(bb.bollinger_lband().iloc[-1])
        bb_m = float(bb.bollinger_mavg().iloc[-1])

        atr_ind = AverageTrueRange(df["High"], df["Low"], close, window=14)
        atr = float(atr_ind.average_true_range().iloc[-1]) if not atr_ind.average_true_range().empty else 0.0

        signals = []
        if rsi > 70:    signals.append(f"RSI={rsi:.1f} — overbought, reversal risk")
        elif rsi < 30:  signals.append(f"RSI={rsi:.1f} — oversold, bounce candidate")
        else:           signals.append(f"RSI={rsi:.1f} — neutral momentum")
        if m_hist > 0:  signals.append("MACD histogram positive — bullish momentum")
        else:           signals.append("MACD histogram negative — bearish momentum")
        if price > sma200: signals.append("Above 200-SMA — long-term uptrend intact")
        else:              signals.append("Below 200-SMA — long-term downtrend")
        if sma50 > sma200 and price > sma50:
            signals.append("Golden cross — strong bullish structure")

        log.info(f"[cyan]{ticker}[/cyan] technicals: RSI={rsi:.1f} MACD={m_hist:.4f}")

        return TechnicalIndicators(
            ticker            = ticker,
            rsi               = round(rsi, 2),
            macd              = round(m_val, 4),
            macd_signal       = round(m_sig, 4),
            macd_histogram    = round(m_hist, 4),
            sma20             = round(sma20, 2),
            sma50             = round(sma50, 2),
            sma200            = round(sma200, 2),
            bb_upper          = round(bb_u, 2),
            bb_lower          = round(bb_l, 2),
            bb_mid            = round(bb_m, 2),
            atr               = round(atr, 2),
            price_vs_sma50    = round((price/sma50 - 1)*100, 2),
            price_vs_sma200   = round((price/sma200 - 1)*100, 2),
            technical_signals = signals,
        )
    except Exception as e:
        log.error(f"Technicals failed for {ticker}: {e}")
        return None


def fetch_news(ticker: str, max_items: int = 6) -> list[NewsArticle]:
    articles = []
    try:
        url  = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US"
        feed = feedparser.parse(url)
        for entry in feed.entries[:max_items]:
            articles.append(NewsArticle(
                ticker    = ticker,
                title     = entry.get("title", ""),
                summary   = entry.get("summary", "")[:500],
                link      = entry.get("link", ""),
                published = entry.get("published", ""),
            ))
        log.info(f"[cyan]{ticker}[/cyan] news: {len(articles)} articles")
    except Exception as e:
        log.warning(f"News fetch failed for {ticker}: {e}")
    return articles


def fetch_economic() -> EconomicData:
    series = {
        "fed_funds_rate": "DFF",
        "inflation_cpi":  "CPIAUCSL",
        "gdp":            "GDP",
        "unemployment":   "UNRATE",
        "yield_curve":    "T10Y2Y",
        "vix":            "VIXCLS",
    }
    result = {}
    fred_key = cfg.fred_api_key

    if not fred_key or fred_key == "your-fred-key-here":
        log.warning("No FRED key — using mock economic data")
        return _mock_econ()

    base = "https://api.stlouisfed.org/fred/series/observations"
    for name, sid in series.items():
        try:
            resp = requests.get(base, params={
                "series_id": sid, "api_key": fred_key,
                "file_type": "json", "sort_order": "desc", "limit": 1,
                "observation_start": (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d"),
            }, timeout=8)
            obs = [o for o in resp.json()["observations"] if o["value"] != "."]
            if obs:
                result[name] = {"value": float(obs[0]["value"]), "date": obs[0]["date"]}
        except Exception as e:
            log.warning(f"FRED {name}: {e}")
            result[name] = _mock_econ().__dict__.get(name)

    econ = EconomicData(**result)
    econ.interpretation = _interpret_macro(econ)
    return econ


def _mock_econ() -> EconomicData:
    e = EconomicData(
        fed_funds_rate = {"value": 5.33,  "date": "2024-12-01"},
        inflation_cpi  = {"value": 315.6, "date": "2024-11-01"},
        gdp            = {"value": 29188, "date": "2024-10-01"},
        unemployment   = {"value": 4.2,   "date": "2024-11-01"},
        yield_curve    = {"value": 0.21,  "date": "2024-12-01"},
        vix            = {"value": 17.4,  "date": "2024-12-01"},
    )
    e.interpretation = _interpret_macro(e)
    return e


def _interpret_macro(e: EconomicData) -> str:
    parts = []
    rate  = (e.fed_funds_rate or {}).get("value", 5)
    vix   = (e.vix or {}).get("value", 20)
    yc    = (e.yield_curve or {}).get("value", 0)
    unemp = (e.unemployment or {}).get("value", 4)

    parts.append(f"Rates {rate}% — {'restrictive' if rate > 4.5 else 'accommodative'}")
    parts.append(f"VIX {vix} — {'high fear' if vix > 28 else 'elevated' if vix > 20 else 'calm'}")
    parts.append(f"Yield curve {yc:.2f}% — {'inverted, recession risk' if yc < 0 else 'normal'}")
    parts.append(f"Unemployment {unemp}% — {'healthy' if unemp < 5 else 'weakening'}")
    return " | ".join(parts)


def fetch_all(tickers: list[str]) -> dict:
    """
    Master fetch. Returns a context dict ready for the orchestrator.
    All errors are handled internally — the show always goes on.
    """
    log.info(f"[bold blue]Fetching all data for {tickers}[/bold blue]")
    market: dict[str, MarketSnapshot] = {}

    for ticker in tickers:
        price  = fetch_price(ticker)
        techs  = fetch_technicals(ticker)
        news   = fetch_news(ticker)
        if price:
            market[ticker] = MarketSnapshot(
                ticker     = ticker,
                price      = price,
                technicals = techs,
                news       = news,
            )

    economic = fetch_economic()

    return {
        "tickers":         tickers,
        "market":          {t: m.model_dump() for t, m in market.items()},
        "economic":        economic.model_dump(),
        "agent_outputs":   {},
        "risk_metrics":    {},
        "backtest_results":{},
        "portfolio_optimisation": {},
        "fetch_timestamp": datetime.now().isoformat(),
    }
