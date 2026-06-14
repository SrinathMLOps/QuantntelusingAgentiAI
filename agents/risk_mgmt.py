"""
agents/risk_mgmt.py  —  Quantitative Risk Management Agent
Real VaR, CVaR, Sharpe, drawdown, beta calculations via NumPy.
Claude interprets the numbers — math is done in Python.
"""
from __future__ import annotations
import numpy as np
import yfinance as yf
from typing import Optional
from agents.base import BaseAgent
from core.config import get_settings
from core.logger import get_logger

cfg = get_settings()
log = get_logger(__name__)


def compute_risk_metrics(ticker: str) -> dict:
    try:
        hist   = yf.Ticker(ticker).history(period="1y")
        prices = hist["Close"].values
        if len(prices) < 30:
            return {"error": "Insufficient data"}
        rets   = np.diff(prices) / prices[:-1]
        dv     = float(np.std(rets))
        av     = dv * np.sqrt(252)
        var95  = float(np.percentile(rets, 5))
        cvar95 = float(np.mean(rets[rets <= var95])) if (rets <= var95).any() else var95
        rf     = cfg.risk_free_rate / 252
        sharpe = float((rets.mean() - rf) / dv * np.sqrt(252)) if dv > 0 else 0
        cum    = np.cumprod(1 + rets)
        mxrun  = np.maximum.accumulate(cum)
        mxdd   = float(np.min((cum - mxrun) / mxrun))
        tot    = float((prices[-1] - prices[0]) / prices[0])
        # Beta vs SPY
        try:
            spy_h  = yf.Ticker("SPY").history(period="1y")
            spy_r  = np.diff(spy_h["Close"].values) / spy_h["Close"].values[:-1]
            n      = min(len(rets), len(spy_r))
            cov    = np.cov(rets[-n:], spy_r[-n:])
            beta   = float(cov[0,1] / cov[1,1]) if cov[1,1] > 0 else 1.0
        except Exception:
            beta = 1.0
        return {
            "ticker":              ticker,
            "annual_vol_pct":      round(av * 100, 2),
            "daily_vol_pct":       round(dv * 100, 2),
            "var_95_pct":          round(var95 * 100, 2),
            "var_95_dollar":       round(var95 * prices[-1], 2),
            "cvar_95_pct":         round(cvar95 * 100, 2),
            "sharpe_ratio":        round(sharpe, 2),
            "max_drawdown_pct":    round(mxdd * 100, 2),
            "total_return_1y_pct": round(tot * 100, 2),
            "beta":                round(beta, 2),
        }
    except Exception as e:
        return {"error": str(e)}


class RiskMgmtAgent(BaseAgent):
    name = "Risk Management Agent"
    system_prompt = """
You are Chief Risk Officer at a quantitative fund with 20 years experience.
Interpret risk metrics and protect capital above all else.
Provide clear, actionable risk assessment with position-sizing guidance.
Respond with valid JSON only.
"""

    def _build_prompt(self, ctx: dict, ticker: Optional[str]) -> str:
        snap    = ctx.get("market", {}).get(ticker, {}) if ticker else {}
        price   = snap.get("price", {}).get("current", 100)
        sig     = ctx.get("agent_outputs", {}).get("signals", {}).get(ticker, {})
        signal  = sig.get("signal", "HOLD")
        target  = sig.get("target_price", price * 1.1)
        stop    = sig.get("stop_loss",    price * 0.95)
        conf    = sig.get("confidence", 50)

        m = compute_risk_metrics(ticker)
        ctx.setdefault("risk_metrics", {})[ticker] = m

        pv    = cfg.portfolio_value
        risk  = pv * cfg.max_portfolio_risk_pct
        dist  = abs(price - stop) if stop < price else price * 0.05
        mxshr = int(risk / dist) if dist > 0 else 0
        mxusd = round(mxshr * price, 2)

        return f"""
Risk assessment for {signal} on {ticker}:

POSITION: price=${price} | target=${target} | stop=${stop} | confidence={conf}%
MAX POSITION (2% portfolio risk rule): {mxshr} shares = ${mxusd:,.0f} ({round(mxusd/pv*100,1)}% of portfolio)

QUANTITATIVE METRICS:
Annual vol:    {m.get('annual_vol_pct','?')}%
VaR 95%:       {m.get('var_95_pct','?')}% per day (${abs(m.get('var_95_dollar',0) * mxshr):.0f} on position)
CVaR 95%:      {m.get('cvar_95_pct','?')}%
Sharpe (1Y):   {m.get('sharpe_ratio','?')}
Max Drawdown:  {m.get('max_drawdown_pct','?')}%
Beta vs SPY:   {m.get('beta','?')}
1Y Return:     {m.get('total_return_1y_pct','?')}%

Return JSON:
{{
  "ticker": "{ticker}",
  "overall_risk_level": "<Low|Medium|Medium-High|High|Very High>",
  "risk_score": <1-10>,
  "var_assessment": "<plain English VaR interpretation>",
  "sharpe_assessment": "<plain English Sharpe interpretation>",
  "drawdown_assessment": "<plain English drawdown interpretation>",
  "volatility_regime": "<Low Vol|Normal|Elevated|High Vol>",
  "position_recommendation": {{
    "max_shares": {mxshr},
    "max_position_usd": {mxusd},
    "portfolio_pct": {round(mxusd/pv*100,1)},
    "sizing_rationale": "<why>"
  }},
  "key_risks": ["<risk1>","<risk2>","<risk3>"],
  "risk_mitigation": ["<mit1>","<mit2>"],
  "risk_summary": "<2-3 sentence assessment>"
}}"""
