"""
agents/reporter.py  —  Institutional Investment Report Generator
Synthesises all agent outputs. Saves a structured markdown report.
"""
from __future__ import annotations
import os
import json
from datetime import datetime
from typing import Optional
from agents.base import BaseAgent
from core.config import get_settings
from core.logger import get_logger

cfg = get_settings()
log = get_logger(__name__)


class ReportingAgent(BaseAgent):
    name = "Reporting Agent"
    system_prompt = """
You are Head of Research at a top-tier quantitative investment firm.
Produce institutional-quality investment reports: data-driven, balanced, actionable.
Respond with valid JSON only.
"""

    def _build_prompt(self, ctx: dict, ticker: Optional[str] = None) -> str:
        tickers = ctx.get("tickers", [])
        outputs = ctx.get("agent_outputs", {})
        econ    = ctx.get("economic", {})
        opt     = ctx.get("portfolio_optimisation", {})
        bt      = ctx.get("backtest_results", {})
        ts      = ctx.get("fetch_timestamp", "")[:10]

        summaries = {}
        for t in tickers:
            sig = outputs.get("signals", {}).get(t, {})
            res = outputs.get("research", {}).get(t, {})
            mkt = outputs.get("market_intel", {}).get(t, {})
            rsk = outputs.get("risk", {}).get(t, {})
            bkt = bt.get(t, {})
            summaries[t] = {
                "price":       ctx.get("market",{}).get(t,{}).get("price",{}).get("current",0),
                "signal":      sig.get("signal","HOLD"),
                "confidence":  sig.get("confidence",50),
                "target":      sig.get("target_price",0),
                "stop":        sig.get("stop_loss",0),
                "sentiment":   res.get("sentiment_label","Neutral"),
                "regime":      mkt.get("market_regime","Unknown"),
                "risk_level":  rsk.get("overall_risk_level","Medium"),
                "bt_annual":   bkt.get("annual_return_pct","N/A"),
                "bt_sharpe":   bkt.get("sharpe_ratio","N/A"),
                "bt_dd":       bkt.get("max_drawdown_pct","N/A"),
                "summary":     sig.get("summary",""),
            }

        bt_avgs = {}
        valid_bt = [bt.get(t,{}) for t in tickers if "annual_return_pct" in bt.get(t,{})]
        if valid_bt:
            bt_avgs = {
                "avg_annual": round(sum(b["annual_return_pct"] for b in valid_bt)/len(valid_bt),1),
                "avg_sharpe": round(sum(b["sharpe_ratio"] for b in valid_bt)/len(valid_bt),2),
                "avg_dd":     round(sum(b["max_drawdown_pct"] for b in valid_bt)/len(valid_bt),1),
                "best":       max(valid_bt, key=lambda b: b["annual_return_pct"]).get("ticker",""),
            }

        return f"""
Generate institutional investment report for {tickers}. Date: {ts}. Portfolio: ${cfg.portfolio_value:,.0f}.

MACRO: rates={econ.get('fed_funds_rate',{}).get('value','?')}% | VIX={econ.get('vix',{}).get('value','?')} | yield_curve={econ.get('yield_curve',{}).get('value','?')}% | {econ.get('interpretation','')}

TICKER SUMMARIES:
{json.dumps(summaries, indent=2)}

PORTFOLIO: {json.dumps(opt, indent=2)}
BACKTEST AVERAGES: {json.dumps(bt_avgs, indent=2)}

Return JSON:
{{
  "report_title": "Quantitative Investment Research Report",
  "report_date": "{ts}",
  "executive_summary": "<4-6 sentence market view and top recommendations>",
  "macro_assessment": {{
    "environment": "<Risk-On|Risk-Off|Neutral>",
    "key_themes": ["<theme1>","<theme2>","<theme3>"],
    "macro_outlook": "<2-3 sentences>"
  }},
  "top_opportunities": [
    {{"rank":1,"ticker":"<ticker>","signal":"<BUY|HOLD>","confidence":<int>,"thesis":"<2-3 sentence thesis>","target":<float>,"stop":<float>,"catalyst":"<catalyst>"}},
    {{"rank":2,"ticker":"<ticker>","signal":"<BUY|HOLD>","confidence":<int>,"thesis":"<thesis>","target":<float>,"stop":<float>,"catalyst":"<catalyst>"}}
  ],
  "portfolio_recommendation": {{
    "allocation": {json.dumps(opt.get('weights',{}))},
    "cash_buffer_pct": <int>,
    "expected_return": {opt.get('expected_return_pct') or 12},
    "rationale": "<rationale>"
  }},
  "risk_dashboard": {{
    "overall_risk": "<Low|Medium|High>",
    "biggest_risk": "<primary risk>",
    "risk_mitigants": ["<m1>","<m2>"]
  }},
  "strategy_performance": {{
    "headline": "RSI+MACD+SMA200 strategy backtested {cfg.backtest_start}–{cfg.backtest_end}",
    "best_ticker": "{bt_avgs.get('best','N/A')}",
    "avg_annual_return": {bt_avgs.get('avg_annual',0)},
    "avg_sharpe": {bt_avgs.get('avg_sharpe',0)},
    "avg_max_drawdown": {bt_avgs.get('avg_dd',0)}
  }},
  "watchlist_summary": {{
    {json.dumps({t: {"signal": v["signal"], "confidence": v["confidence"], "risk": v["risk_level"], "bt_annual": v["bt_annual"], "bt_sharpe": v["bt_sharpe"]} for t, v in summaries.items()})}
  }},
  "disclaimer": "AI-generated research for informational purposes only. Not financial advice. Past performance does not guarantee future results.",
  "next_review_date": "<1 week from today>"
}}"""

    def save(self, report: dict, ctx: dict) -> str:
        os.makedirs(cfg.reports_dir, exist_ok=True)
        stamp    = datetime.now().strftime("%Y%m%d_%H%M%S")
        tickers  = ctx.get("tickers", [])
        md_path  = f"{cfg.reports_dir}/report_{stamp}.md"
        json_path = f"{cfg.reports_dir}/report_{stamp}.json"

        # Save raw JSON
        with open(json_path, "w") as f:
            json.dump(report, f, indent=2, default=str)

        # Build markdown
        opt   = ctx.get("portfolio_optimisation", {})
        econ  = ctx.get("economic", {})
        bt    = ctx.get("backtest_results", {})
        outs  = ctx.get("agent_outputs", {})

        md = f"""# {report.get('report_title','Investment Report')}

> **Date:** {report.get('report_date','')} &nbsp;|&nbsp; **Environment:** {report.get('macro_assessment',{}).get('environment','')} &nbsp;|&nbsp; **Portfolio:** ${cfg.portfolio_value:,.0f}

---

## Executive Summary

{report.get('executive_summary','')}

---

## Macro Environment

| Indicator | Value | Signal |
|-----------|-------|--------|
| Fed Funds Rate | {econ.get('fed_funds_rate',{}).get('value','?')}% | {'Restrictive' if (econ.get('fed_funds_rate') or {}).get('value',0) > 4.5 else 'Neutral'} |
| VIX | {econ.get('vix',{}).get('value','?')} | {'Elevated Fear' if (econ.get('vix') or {}).get('value',20) > 25 else 'Calm'} |
| Yield Curve (10Y-2Y) | {econ.get('yield_curve',{}).get('value','?')}% | {'⚠ Inverted' if (econ.get('yield_curve') or {}).get('value',0) < 0 else 'Normal'} |
| Unemployment | {econ.get('unemployment',{}).get('value','?')}% | {'Healthy' if (econ.get('unemployment') or {}).get('value',5) < 5 else 'Weakening'} |

**Macro themes:**
"""
        for t in report.get("macro_assessment", {}).get("key_themes", []):
            md += f"- {t}\n"

        md += f"\n{report.get('macro_assessment',{}).get('macro_outlook','')}\n"

        md += "\n---\n\n## Top Investment Opportunities\n\n"
        for opp in report.get("top_opportunities", []):
            sig    = opp.get('signal','HOLD')
            badge  = "🟢 BUY" if sig == "BUY" else "🔴 SELL" if sig == "SELL" else "🟡 HOLD"
            rr = round(abs(opp.get('target',0) - opp.get('stop',0)) /
                       max(abs(opp.get('entry_price', opp.get('stop',1)) - opp.get('stop',1)), 0.01), 1) if opp.get('target') else "N/A"
            md += f"""### {opp.get('rank','')}.  {opp.get('ticker','')}  —  {badge}  (Confidence: {opp.get('confidence',0)}%)

{opp.get('thesis','')}

| Entry | Target | Stop-Loss | Est. R/R |
|-------|--------|-----------|----------|
| Market | **${opp.get('target',0):.2f}** | ${opp.get('stop',0):.2f} | {rr}:1 |

**Catalyst:** {opp.get('catalyst','')}

"""

        md += "---\n\n## Portfolio Allocation\n\n"
        md += f"**Expected Annual Return:** {report.get('portfolio_recommendation',{}).get('expected_return','?')}%  \n"
        md += f"**Cash Buffer:** {report.get('portfolio_recommendation',{}).get('cash_buffer_pct',0)}%  \n\n"

        md += "| Ticker | Weight | $ Amount |\n|--------|--------|----------|\n"
        alloc = report.get('portfolio_recommendation',{}).get('allocation',{})
        for t, w in alloc.items():
            md += f"| **{t}** | {round(w*100,1)}% | ${w*cfg.portfolio_value:,.0f} |\n"
        md += f"| 💵 Cash | {report.get('portfolio_recommendation',{}).get('cash_buffer_pct',0)}% | ${report.get('portfolio_recommendation',{}).get('cash_buffer_pct',0)/100*cfg.portfolio_value:,.0f} |\n"

        md += f"\n**Rationale:** {report.get('portfolio_recommendation',{}).get('rationale','')}\n"

        md += "\n---\n\n## Strategy Backtest — RSI+MACD+SMA200\n\n"
        sp = report.get("strategy_performance", {})
        md += f"**Period:** {sp.get('headline','')}  \n\n"
        md += f"| Metric | Value |\n|--------|-------|\n"
        md += f"| Avg Annual Return | **{sp.get('avg_annual_return',0):.1f}%** |\n"
        md += f"| Avg Sharpe Ratio  | **{sp.get('avg_sharpe',0):.2f}** |\n"
        md += f"| Avg Max Drawdown  | {sp.get('avg_max_drawdown',0):.1f}% |\n"
        md += f"| Best Performer    | {sp.get('best_ticker','N/A')} |\n"

        md += "\n**Per-ticker backtest results:**\n\n"
        md += "| Ticker | Annual Ret | Sharpe | Max DD | Alpha vs B&H | Grade |\n"
        md += "|--------|-----------|--------|--------|--------------|-------|\n"
        for t in tickers:
            b = bt.get(t, {})
            bo = outs.get("backtest", {}).get(t, {})
            md += (f"| {t} | {b.get('annual_return_pct','?')}% | "
                   f"{b.get('sharpe_ratio','?')} | {b.get('max_drawdown_pct','?')}% | "
                   f"{b.get('alpha_pct','?'):+}% | {bo.get('strategy_grade','N/A')} |\n")

        md += "\n---\n\n## Full Watchlist Signal Dashboard\n\n"
        md += "| Ticker | Price | Signal | Conf | Risk | Sentiment | Regime |\n"
        md += "|--------|-------|--------|------|------|-----------|--------|\n"
        for t in tickers:
            snap = ctx.get("market",{}).get(t,{}).get("price",{})
            sig  = outs.get("signals",{}).get(t,{})
            res  = outs.get("research",{}).get(t,{})
            mkt  = outs.get("market_intel",{}).get(t,{})
            rsk  = outs.get("risk",{}).get(t,{})
            s    = sig.get('signal','HOLD')
            icon = "🟢" if s=="BUY" else "🔴" if s=="SELL" else "🟡"
            md += (f"| **{t}** | ${snap.get('current',0):.2f} | {icon} {s} | "
                   f"{sig.get('confidence',50)}% | {rsk.get('overall_risk_level','?')} | "
                   f"{res.get('sentiment_label','?')} | {mkt.get('market_regime','?')} |\n")

        md += "\n---\n\n## Risk Dashboard\n\n"
        rd = report.get("risk_dashboard", {})
        md += f"**Portfolio Risk Level:** {rd.get('overall_risk','Medium')}  \n"
        md += f"**Primary Risk Factor:** {rd.get('biggest_risk','')}  \n\n"
        md += "**Mitigants:**\n"
        for m in rd.get("risk_mitigants", []):
            md += f"- {m}\n"

        md += f"\n---\n\n*{report.get('disclaimer','')}*  \n"
        md += f"*Next review: {report.get('next_review_date','')}*\n"

        with open(md_path, "w", encoding="utf-8") as f:
            f.write(md)

        log.info(f"[bold green]Report saved → {md_path}[/bold green]")
        return md_path, json_path
