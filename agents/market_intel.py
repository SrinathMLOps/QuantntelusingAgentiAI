"""
agents/market_intel.py  —  Quantitative Technical Analysis Agent
"""
from __future__ import annotations
from typing import Optional
from agents.base import BaseAgent


class MarketIntelAgent(BaseAgent):
    name = "Market Intelligence Agent"
    system_prompt = """
You are a quantitative technical analyst at a systematic hedge fund (15+ years).
You interpret RSI, MACD, moving averages, Bollinger Bands, volume, and ATR.
You identify market regimes and provide precise entry quality assessments.
Respond with valid JSON only.
"""

    def _build_prompt(self, ctx: dict, ticker: Optional[str]) -> str:
        snap  = ctx.get("market", {}).get(ticker, {}) if ticker else {}
        price = snap.get("price", {})
        tech  = snap.get("technicals", {}) or {}

        cur = price.get("current", 0)
        vol_r = round(price.get("volume_today",1) / max(price.get("volume_avg",1),1), 2)
        h52 = price.get("high_52w", cur)
        l52 = price.get("low_52w", cur)
        range_pct = round((cur - l52) / max(h52 - l52, 0.01) * 100, 1)

        return f"""
Technical analysis for {ticker}:

PRICE: ${cur:.2f} | 1d:{price.get('change_1d',0):+.2f}% 1m:{price.get('change_1m',0):+.2f}% 3m:{price.get('change_3m',0):+.2f}%
52W: H=${h52} L=${l52} | Position in range: {range_pct}%
VOLUME: {vol_r}x 30d avg {"→ institutional activity" if vol_r > 1.5 else ""}

RSI(14):      {tech.get('rsi',50):.1f} {"[OVERBOUGHT]" if tech.get('rsi',50)>70 else "[OVERSOLD]" if tech.get('rsi',50)<30 else ""}
MACD hist:    {tech.get('macd_histogram',0):.4f}
vs SMA50:     {tech.get('price_vs_sma50',0):+.1f}%
vs SMA200:    {tech.get('price_vs_sma200',0):+.1f}%
Bollinger:    U=${tech.get('bb_upper',0)} M=${tech.get('bb_mid',0)} L=${tech.get('bb_lower',0)}
ATR:          ${tech.get('atr',0):.2f}

SIGNALS: {" | ".join(tech.get('technical_signals', []))}

Return JSON:
{{
  "ticker": "{ticker}",
  "market_regime": "<Trending Up|Trending Down|Ranging|Breakout|Topping|Bottoming>",
  "trend_strength": "<Strong|Moderate|Weak>",
  "momentum": "<Accelerating Up|Slowing Up|Neutral|Slowing Down|Accelerating Down>",
  "volume_signal": "<Institutional Buying|Institutional Selling|Normal|Low Conviction>",
  "key_support_levels": [<f1>,<f2>,<f3>],
  "key_resistance_levels": [<f1>,<f2>,<f3>],
  "volatility_assessment": "<Low|Normal|Elevated|High>",
  "entry_quality": "<Excellent|Good|Fair|Poor>",
  "technical_score": <1-10>,
  "key_observations": ["<obs>","<obs>","<obs>"],
  "risk_reward_comment": "<1-2 sentences>"
}}"""
