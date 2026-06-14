"""
agents/research.py  —  Fundamental Research Agent
Reads news, earnings context, sentiment. Outputs structured research note.
"""
from __future__ import annotations
from typing import Optional
from agents.base import BaseAgent


class ResearchAgent(BaseAgent):
    name = "Research Agent"
    system_prompt = """
You are a senior equity research analyst at Goldman Sachs.
Analyse financial news and market sentiment to produce a structured research note.
Sentiment: -1.0 (very bearish) to +1.0 (very bullish).
Respond with valid JSON only — no preamble, no markdown.
"""

    def _build_prompt(self, ctx: dict, ticker: Optional[str]) -> str:
        snap   = ctx.get("market", {}).get(ticker, {}) if ticker else {}
        price  = snap.get("price", {})
        news   = snap.get("news", [])
        macro  = ctx.get("economic", {}).get("interpretation", "")

        news_block = ""
        for i, a in enumerate(news[:7], 1):
            news_block += f"\n{i}. {a.get('title','')}\n   {a.get('summary','')[:280]}\n"
        if not news_block:
            news_block = "No recent news available."

        return f"""
Research {ticker}:

PRICE: ${price.get('current',0):.2f} | 1d: {price.get('change_1d',0):+.2f}% | 1m: {price.get('change_1m',0):+.2f}%
MACRO: {macro}

NEWS:
{news_block}

Return JSON:
{{
  "ticker": "{ticker}",
  "sentiment_score": <float -1.0 to 1.0>,
  "sentiment_label": "<Very Bearish|Bearish|Neutral|Bullish|Very Bullish>",
  "key_insights": ["<insight>","<insight>","<insight>"],
  "bullish_catalysts": ["<catalyst>","<catalyst>"],
  "bearish_risks": ["<risk>","<risk>"],
  "earnings_context": "<earnings summary or No recent data>",
  "analyst_consensus": "<upgrade/downgrade summary or None>",
  "recommendation_context": "<1-2 sentence narrative>"
}}"""
