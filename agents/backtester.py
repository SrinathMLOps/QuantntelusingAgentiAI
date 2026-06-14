"""
agents/backtester.py  —  Vectorised Strategy Backtesting Agent
RSI + MACD + SMA200 + 3M Momentum strategy, 2019-2024.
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


def run_backtest(ticker: str) -> dict:
    try:
        from ta.momentum import RSIIndicator
        from ta.trend import MACD, SMAIndicator
        
        hist = yf.Ticker(ticker).history(start=cfg.backtest_start, end=cfg.backtest_end)
        if len(hist) < 200:
            return {"error": "Insufficient history"}
        df = hist[["Open","High","Low","Close","Volume"]].copy()
        
        rsi_ind = RSIIndicator(df["Close"], window=cfg.rsi_period)
        df["rsi"] = rsi_ind.rsi()
        
        macd_ind = MACD(df["Close"])
        df["macd_hist"] = macd_ind.macd_diff()
        
        sma200_ind = SMAIndicator(df["Close"], window=200)
        df["sma200"] = sma200_ind.sma_indicator()
        
        df["mom3m"] = df["Close"].pct_change(63)
        df.dropna(inplace=True)

        buy  = (df["rsi"] < cfg.rsi_oversold) & (df["macd_hist"] > 0) & (df["Close"] > df["sma200"]) & (df["mom3m"] > 0)
        sell = (df["rsi"] > cfg.rsi_overbought) | (df["macd_hist"] < 0) | (df["Close"] < df["sma200"])
        df["sig"] = 0
        df.loc[buy,  "sig"] = 1
        df.loc[sell, "sig"] = -1
        df["pos"]  = df["sig"].replace(0, np.nan).ffill().fillna(0).clip(0,1)

        dr   = df["Close"].pct_change()
        sr   = df["pos"].shift(1) * dr
        bhr  = dr
        sr.dropna(inplace=True)
        bhr.dropna(inplace=True)

        cum    = (1 + sr).cumprod()
        bh_cum = (1 + bhr).cumprod()
        yrs    = len(sr) / 252
        tot    = float(cum.iloc[-1] - 1)
        bhtot  = float(bh_cum.iloc[-1] - 1)
        ann    = float((1 + tot) ** (1/yrs) - 1) if yrs > 0 else 0
        bh_ann = float((1 + bhtot) ** (1/yrs) - 1) if yrs > 0 else 0
        rf     = cfg.risk_free_rate / 252
        excess = sr - rf
        sharpe = float(excess.mean() / excess.std() * np.sqrt(252)) if excess.std() > 0 else 0
        rmx    = cum.expanding().max()
        mxdd   = float(((cum - rmx) / rmx).min())
        win    = float((sr > 0).mean())
        trades = int((df["pos"].diff() != 0).sum())
        tim    = float((df["pos"] > 0).mean())

        log.info(f"Backtest {ticker}: {ann*100:.1f}% ann | Sharpe {sharpe:.2f} | DD {mxdd*100:.1f}%")
        return {
            "ticker":            ticker,
            "period":            f"{cfg.backtest_start} → {cfg.backtest_end}",
            "years":             round(yrs, 1),
            "annual_return_pct": round(ann*100, 1),
            "bh_annual_pct":     round(bh_ann*100, 1),
            "alpha_pct":         round((ann - bh_ann)*100, 1),
            "sharpe_ratio":      round(sharpe, 2),
            "max_drawdown_pct":  round(mxdd*100, 1),
            "win_rate_pct":      round(win*100, 1),
            "trades":            trades,
            "time_in_market_pct": round(tim*100, 1),
        }
    except Exception as e:
        return {"error": str(e)}


class BacktestAgent(BaseAgent):
    name = "Backtesting Agent"
    system_prompt = """
You are a quantitative strategist evaluating backtests with rigorous scepticism.
Highlight strengths, genuine weaknesses, and risk of overfitting.
Grade the strategy honestly. Respond with valid JSON only.
"""

    def _build_prompt(self, ctx: dict, ticker: Optional[str]) -> str:
        bt = run_backtest(ticker)
        ctx.setdefault("backtest_results", {})[ticker] = bt
        if "error" in bt:
            return f'{{"ticker":"{ticker}","error":"{bt["error"]}","strategy_grade":"N/A","performance_summary":"Data unavailable","raw_metrics":{{"annual_return_pct":0,"sharpe_ratio":0,"max_drawdown_pct":0,"alpha_vs_bh_pct":0}}}}'

        return f"""
Evaluate backtest for {ticker} ({bt['period']}, {bt['years']} years):

Annual return: {bt['annual_return_pct']}% | Buy-and-hold: {bt['bh_annual_pct']}% | Alpha: {bt['alpha_pct']:+.1f}%
Sharpe: {bt['sharpe_ratio']} | Max drawdown: {bt['max_drawdown_pct']}% | Win rate: {bt['win_rate_pct']}%
Trades: {bt['trades']} | Time in market: {bt['time_in_market_pct']}%
Strategy: RSI({cfg.rsi_period}) < {cfg.rsi_oversold} + MACD > 0 + above SMA200 + positive 3M momentum

Return JSON:
{{
  "ticker": "{ticker}",
  "strategy_grade": "<A+|A|B|C|D|F>",
  "beats_buyhold": {str(bt['alpha_pct'] > 0).lower()},
  "sharpe_interpretation": "<interpretation>",
  "drawdown_interpretation": "<interpretation>",
  "win_rate_interpretation": "<interpretation>",
  "strategy_strengths": ["<s1>","<s2>"],
  "strategy_weaknesses": ["<w1>","<w2>"],
  "reliability_warnings": ["<warning>"],
  "performance_summary": "<2-3 sentence honest assessment>",
  "deployment_recommendation": "<Ready to deploy|Needs further testing|Not recommended>",
  "raw_metrics": {{
    "annual_return_pct": {bt['annual_return_pct']},
    "sharpe_ratio": {bt['sharpe_ratio']},
    "max_drawdown_pct": {bt['max_drawdown_pct']},
    "alpha_vs_bh_pct": {bt['alpha_pct']}
  }}
}}"""
