"""
agents/portfolio.py  —  Portfolio Optimisation Agent
Mean-variance optimisation (Markowitz) via PyPortfolioOpt.
Maximises Sharpe ratio subject to position constraints.
"""
from __future__ import annotations
import json
import numpy as np
import pandas as pd
import yfinance as yf
from typing import Optional
from agents.base import BaseAgent
from core.config import get_settings
from core.logger import get_logger

cfg = get_settings()
log = get_logger(__name__)


def optimise(tickers: list[str], signals: dict) -> dict:
    try:
        from pypfopt import EfficientFrontier, expected_returns, risk_models
        investable = [t for t in tickers if signals.get(t, {}).get("signal") != "SELL"]
        if not investable:
            investable = tickers[:3]

        prices = {}
        for t in investable:
            try:
                h = yf.Ticker(t).history(period="1y")
                if not h.empty:
                    prices[t] = h["Close"]
            except Exception:
                pass

        if len(prices) < 2:
            w = 1 / len(investable)
            return {"weights": {t: w for t in investable}, "method": "equal_weight",
                    "expected_return_pct": None, "expected_vol_pct": None, "sharpe": None,
                    "excluded": [t for t in tickers if t not in investable]}

        df = pd.DataFrame(prices).dropna()
        mu = expected_returns.mean_historical_return(df)
        S  = risk_models.sample_cov(df)

        ef = EfficientFrontier(mu, S)
        ef.add_constraint(lambda w: w <= cfg.max_position_pct)
        ef.add_constraint(lambda w: w >= cfg.min_position_pct)
        ef.max_sharpe(risk_free_rate=cfg.risk_free_rate)
        weights = dict(ef.clean_weights())

        # Confidence tilt — overweight high-conviction BUYs by up to 5%
        total_tilt = 0
        tilt = {}
        for t in weights:
            c = signals.get(t, {}).get("confidence", 50) / 100
            s = signals.get(t, {}).get("signal", "HOLD")
            tilt[t] = c * 0.05 if s == "BUY" else 0
            total_tilt += tilt[t]
        per_ticker_deduct = total_tilt / len(weights)
        adj = {t: max(0, min(0.45, weights[t] + tilt[t] - per_ticker_deduct)) for t in weights}
        total = sum(adj.values())
        adj   = {t: round(v/total, 4) for t,v in adj.items()}

        perf = ef.portfolio_performance(verbose=False, risk_free_rate=cfg.risk_free_rate)
        log.info(f"Portfolio optimised: E[r]={perf[0]*100:.1f}% Sharpe={perf[2]:.2f}")
        return {
            "weights":              adj,
            "method":               "Max Sharpe (Markowitz)",
            "expected_return_pct":  round(perf[0]*100, 2),
            "expected_vol_pct":     round(perf[1]*100, 2),
            "sharpe":               round(perf[2], 2),
            "excluded":             [t for t in tickers if t not in investable],
        }
    except Exception as e:
        log.warning(f"Optimisation failed: {e} — equal weight fallback")
        w = 1 / len(tickers)
        return {"weights": {t: round(w,4) for t in tickers}, "method": "equal_weight",
                "expected_return_pct": None, "expected_vol_pct": None, "sharpe": None, "excluded": []}


class PortfolioAgent(BaseAgent):
    name = "Portfolio Optimisation Agent"
    system_prompt = """
You are Portfolio Manager at a $500M quant fund.
Translate optimisation results into actionable portfolio construction guidance.
Consider correlations, concentration, macro regime, and sector exposure.
Dollar amounts assume the configured portfolio value.
Respond with valid JSON only.
"""

    def _build_prompt(self, ctx: dict, ticker: Optional[str] = None) -> str:
        tickers = ctx.get("tickers", [])
        signals = ctx.get("agent_outputs", {}).get("signals", {})
        macro   = ctx.get("economic", {}).get("interpretation", "")
        vix     = (ctx.get("economic", {}).get("vix") or {}).get("value", 20)
        pv      = cfg.portfolio_value

        opt  = optimise(tickers, signals)
        ctx["portfolio_optimisation"] = opt

        cash = 20 if vix > 30 else 10 if vix > 22 else 0

        w_str = ""
        for t, w in opt["weights"].items():
            s = signals.get(t, {}).get("signal", "HOLD")
            c = signals.get(t, {}).get("confidence", 50)
            w_str += f"\n  {t}: {w*100:.1f}% | signal={s} conf={c}% | ${w*pv*(1-cash/100):,.0f}"

        return f"""
Construct portfolio allocation:

METHOD: {opt['method']}
OPTIMISED WEIGHTS: {w_str}
EXCLUDED (SELL): {opt.get('excluded',[])}
EXPECTED RETURN: {opt.get('expected_return_pct','?')}% | VOL: {opt.get('expected_vol_pct','?')}% | SHARPE: {opt.get('sharpe','?')}
VIX={vix} → cash buffer={cash}% | MACRO: {macro}
PORTFOLIO VALUE: ${pv:,.0f}

Return JSON:
{{
  "portfolio_weights": {json.dumps({t: round(w*(1-cash/100),4) for t,w in opt['weights'].items()})},
  "cash_allocation_pct": {cash},
  "expected_portfolio_return_pct": {opt.get('expected_return_pct') or 10.0},
  "expected_portfolio_sharpe": {opt.get('sharpe') or 1.2},
  "largest_position": "<ticker: X% because ...>",
  "sector_breakdown": {{"Technology": "~X%", "Other": "~X%"}},
  "portfolio_construction_notes": ["<note1>","<note2>","<note3>"],
  "rebalancing_frequency": "<Daily|Weekly|Monthly|Quarterly>",
  "portfolio_summary": "<2-3 sentence rationale>"
}}"""
