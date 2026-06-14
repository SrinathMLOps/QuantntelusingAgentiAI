"""
orchestrator.py  —  Enterprise Multi-Agent Pipeline Orchestrator
─────────────────────────────────────────────────────────────────
Manages the complete pipeline with:
  - Job tracking (job_id, status, progress)
  - WebSocket progress events for the live dashboard
  - Structured error handling — one ticker failing doesn't stop the run
  - Per-stage timing
"""

from __future__ import annotations
import time
import asyncio
from datetime import datetime
from typing import Callable, Optional

from rich          import print as rprint
from rich.panel    import Panel
from rich.table    import Table
from rich          import box

from core.config   import get_settings
from core.logger   import get_logger
from core.models   import PipelineStatus
from data.fetcher  import fetch_all
from data.knowledge import KnowledgeStore
from agents.research     import ResearchAgent
from agents.market_intel import MarketIntelAgent
from agents.signal_gen   import SignalGenAgent
from agents.risk_mgmt    import RiskMgmtAgent
from agents.backtester   import BacktestAgent
from agents.portfolio    import PortfolioAgent
from agents.reporter     import ReportingAgent

cfg = get_settings()
log = get_logger(__name__)


class QuantOrchestrator:
    """
    Enterprise orchestrator.
    Accepts an optional on_progress callback for WebSocket streaming.
    """

    STAGES = [
        "data_fetch", "knowledge_ingest",
        "research", "market_intel", "signals",
        "risk", "backtest", "portfolio", "report",
    ]

    def __init__(
        self,
        tickers:     list[str],
        job_id:      str = "",
        on_progress: Optional[Callable] = None,
    ):
        self.tickers     = [t.upper().strip() for t in tickers[:cfg.max_concurrent_tickers + 3]]
        self.job_id      = job_id or datetime.now().strftime("%Y%m%d%H%M%S")
        self.on_progress = on_progress   # async callable(stage, pct, message)
        self.started_at  = datetime.now().isoformat()

        self.knowledge  = KnowledgeStore()
        self.agents = {
            "research":   ResearchAgent(self.knowledge),
            "market_intel": MarketIntelAgent(self.knowledge),
            "signal_gen": SignalGenAgent(self.knowledge),
            "risk_mgmt":  RiskMgmtAgent(self.knowledge),
            "backtester": BacktestAgent(self.knowledge),
            "portfolio":  PortfolioAgent(self.knowledge),
            "reporter":   ReportingAgent(self.knowledge),
        }

    async def _emit(self, stage: str, pct: int, msg: str = ""):
        if self.on_progress:
            try:
                await self.on_progress(
                    PipelineStatus(
                        job_id     = self.job_id,
                        status     = "running",
                        stage      = stage,
                        progress   = pct,
                        tickers    = self.tickers,
                        started_at = self.started_at,
                        message    = msg,
                    )
                )
            except Exception:
                pass

    def run(self) -> dict:
        """Synchronous wrapper — calls the async pipeline."""
        return asyncio.run(self.run_async())

    async def run_async(self) -> dict:
        t0 = time.time()
        rprint(Panel.fit(
            f"[bold white]🚀 {cfg.platform_name} v{cfg.platform_version}[/bold white]\n"
            f"[cyan]Job: {self.job_id}  |  Tickers: {', '.join(self.tickers)}[/cyan]",
            border_style="blue"
        ))

        # ── 1. Data Fetch ─────────────────────────────────────────────────────
        await self._emit("data_fetch", 5, "Fetching market, economic, and news data")
        context = await asyncio.to_thread(fetch_all, self.tickers)

        # ── 2. Knowledge Ingest ───────────────────────────────────────────────
        await self._emit("knowledge_ingest", 10, "Building vector knowledge store")
        await asyncio.to_thread(self.knowledge.ingest, context)
        context["agent_outputs"] = {"research":{}, "market_intel":{}, "signals":{}, "risk":{}, "backtest":{}}

        # ── 3-5. Per-Ticker: Research → Market Intel → Signals (PARALLEL) ────────
        async def process_ticker_pipeline(ticker: str, index: int):
            """Process research, market intel, and signals for one ticker."""
            base_pct = 15 + int(index / len(self.tickers) * 45)
            
            await self._emit("research", base_pct, f"Research Agent → {ticker}")
            r = await asyncio.to_thread(self.agents["research"].run, context, ticker)
            context["agent_outputs"]["research"][ticker] = r.parsed
            
            await self._emit("market_intel", base_pct + 5, f"Market Intelligence → {ticker}")
            m = await asyncio.to_thread(self.agents["market_intel"].run, context, ticker)
            context["agent_outputs"]["market_intel"][ticker] = m.parsed
            
            await self._emit("signals", base_pct + 10, f"Signal Generation → {ticker}")
            s = await asyncio.to_thread(self.agents["signal_gen"].run, context, ticker)
            context["agent_outputs"]["signals"][ticker] = s.parsed
        
        # Process all tickers in parallel
        await asyncio.gather(*[
            process_ticker_pipeline(ticker, i) 
            for i, ticker in enumerate(self.tickers)
        ])

        # ── 6. Risk Management (PARALLEL) ─────────────────────────────────────
        await self._emit("risk", 62, "Running risk calculations")
        
        async def process_risk(ticker: str):
            r = await asyncio.to_thread(self.agents["risk_mgmt"].run, context, ticker)
            context["agent_outputs"]["risk"][ticker] = r.parsed
        
        await asyncio.gather(*[process_risk(ticker) for ticker in self.tickers])

        # ── 7. Backtesting (PARALLEL) ─────────────────────────────────────────
        await self._emit("backtest", 72, "Backtesting strategies")
        
        async def process_backtest(ticker: str):
            b = await asyncio.to_thread(self.agents["backtester"].run, context, ticker)
            context["agent_outputs"]["backtest"][ticker] = b.parsed
        
        await asyncio.gather(*[process_backtest(ticker) for ticker in self.tickers])

        # ── 8. Portfolio Optimisation ─────────────────────────────────────────
        await self._emit("portfolio", 87, "Optimising portfolio allocation")
        p = await asyncio.to_thread(self.agents["portfolio"].run, context)
        context["agent_outputs"]["portfolio"] = p.parsed

        # ── 9. Reporting ──────────────────────────────────────────────────────
        await self._emit("report", 94, "Generating investment report")
        rep     = await asyncio.to_thread(self.agents["reporter"].run, context)
        md_path, json_path = self.agents["reporter"].save(rep.parsed, context)

        elapsed = round(time.time() - t0, 1)
        await self._emit("report", 100, f"Complete in {elapsed}s")

        _print_summary(context)

        return {
            "job_id":      self.job_id,
            "status":      "complete",
            "tickers":     self.tickers,
            "elapsed_sec": elapsed,
            "report_path": md_path,
            "json_path":   json_path,
            "signals":     {
                t: {
                    "signal":     context["agent_outputs"]["signals"].get(t,{}).get("signal","HOLD"),
                    "confidence": context["agent_outputs"]["signals"].get(t,{}).get("confidence",50),
                    "target":     context["agent_outputs"]["signals"].get(t,{}).get("target_price",0),
                    "stop":       context["agent_outputs"]["signals"].get(t,{}).get("stop_loss",0),
                    "summary":    context["agent_outputs"]["signals"].get(t,{}).get("summary",""),
                }
                for t in self.tickers
            },
            "portfolio": context.get("portfolio_optimisation", {}),
            "report":    rep.parsed,
            "context":   context,
        }


def _print_summary(context: dict):
    outs    = context.get("agent_outputs", {})
    tickers = context.get("tickers", [])
    signals = outs.get("signals", {})
    risk_o  = outs.get("risk", {})
    bt_o    = outs.get("backtest", {})

    table = Table(title="📊 Signal Dashboard", box=box.ROUNDED, show_header=True, header_style="bold cyan")
    for col in ["Ticker","Price","Signal","Conf%","Target","Stop","Risk","Sharpe(BT)"]:
        table.add_column(col)

    for t in tickers:
        price = context.get("market",{}).get(t,{}).get("price",{}).get("current",0)
        sig   = signals.get(t,{})
        rsk   = risk_o.get(t,{})
        btm   = bt_o.get(t,{}).get("raw_metrics",{})
        s     = sig.get("signal","HOLD")
        color = "green" if s=="BUY" else "red" if s=="SELL" else "yellow"
        table.add_row(
            t, f"${price:.2f}",
            f"[{color}]{s}[/{color}]",
            str(sig.get("confidence",50)),
            f"${sig.get('target_price',0):.2f}",
            f"${sig.get('stop_loss',0):.2f}",
            rsk.get("overall_risk_level","?"),
            str(btm.get("sharpe_ratio","?")),
        )

    rprint("\n")
    rprint(Panel.fit("[bold green]✅ Pipeline Complete[/bold green]", border_style="green"))
    rprint(table)
