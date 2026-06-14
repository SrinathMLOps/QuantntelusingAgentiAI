"""
agents/signal_gen.py  —  Signal Generation Agent
Synthesises research + technical inputs into BUY/SELL/HOLD with confidence.
"""
from __future__ import annotations
from typing import Optional
from agents.base import BaseAgent


class SignalGenAgent(BaseAgent):
    name = "Signal Generation Agent"
    system_prompt = """
You are Head of Quantitative Strategy at a $2B systematic hedge fund.
Synthesise research, technical, and macro inputs into a decisive trading signal.
Weighting: Technical 40% | Fundamental/News 35% | Macro 25%.
Always give BUY, SELL, or HOLD — never be ambiguous.
Respond with valid JSON only.
"""

    def _build_prompt(self, ctx: dict, ticker: Optional[str]) -> str:
        snap    = ctx.get("market", {}).get(ticker, {}) if ticker else {}
        price   = snap.get("price", {})
        tech    = snap.get("technicals", {}) or {}
        macro   = ctx.get("economic", {}).get("interpretation", "")
        outputs = ctx.get("agent_outputs", {})
        res     = outputs.get("research", {}).get(ticker, {})
        mkt     = outputs.get("market_intel", {}).get(ticker, {})

        cur  = price.get("current", 0)
        atr  = tech.get("atr", cur * 0.02)
        tgt  = round(cur + atr * 5, 2)
        stop = round(cur - atr * 2, 2)

        return f"""
Generate trading signal for {ticker}:

PRICE: ${cur:.2f} | 1m:{price.get('change_1m',0):+.2f}% | 3m:{price.get('change_3m',0):+.2f}%
RSI: {tech.get('rsi',50):.1f} | MACD hist: {tech.get('macd_histogram',0):.4f}
ATR: ${atr:.2f} | Suggested target: ${tgt} | Suggested stop: ${stop}

RESEARCH: sentiment={res.get('sentiment_score',0):.2f} ({res.get('sentiment_label','Neutral')})
Bullish: {res.get('bullish_catalysts',[])}
Bearish: {res.get('bearish_risks',[])}

TECHNICALS: score={mkt.get('technical_score',5)}/10 | regime={mkt.get('market_regime','?')} | entry={mkt.get('entry_quality','Fair')}
Support: {mkt.get('key_support_levels',[])} | Resistance: {mkt.get('key_resistance_levels',[])}

MACRO: {macro}

Return JSON:
{{
  "ticker": "{ticker}",
  "signal": "<BUY|SELL|HOLD>",
  "confidence": <0-100>,
  "time_horizon": "<Short (1-5 days)|Medium (2-6 weeks)|Long (3-12 months)>",
  "entry_price": {cur},
  "target_price": <float>,
  "stop_loss": <float>,
  "risk_reward_ratio": <float>,
  "position_sizing_note": "<Full|Starter|Avoid>",
  "signal_drivers": ["<driver1>","<driver2>","<driver3>"],
  "invalidation_triggers": ["<trigger1>","<trigger2>"],
  "summary": "<2-3 sentence trade thesis>"
}}"""
