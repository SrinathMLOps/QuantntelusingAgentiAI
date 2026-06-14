"""
main.py  —  QuantIntel Pro  CLI Entry Point
────────────────────────────────────────────
Usage:
  python main.py server              # Start API + Dashboard (default)
  python main.py run NVDA AAPL MSFT  # Run full pipeline in terminal
  python main.py quick NVDA          # Fast single signal
  python main.py test                # Test data layer only
"""
import sys
import os
import asyncio
from dotenv import load_dotenv
load_dotenv()

from rich        import print as rprint
from rich.panel  import Panel
from core.config import get_settings

cfg = get_settings()


def _check_key():
    if not cfg.anthropic_api_key or cfg.anthropic_api_key == "your-anthropic-key-here":
        rprint("[bold red]❌ ANTHROPIC_API_KEY not set in .env[/bold red]")
        sys.exit(1)


def cmd_server():
    import uvicorn
    rprint(Panel.fit(
        f"[bold white]🚀 {cfg.platform_name} v{cfg.platform_version}[/bold white]\n"
        f"[cyan]API:       http://{cfg.api_host}:{cfg.api_port}[/cyan]\n"
        f"[cyan]Dashboard: http://{cfg.api_host}:{cfg.api_port}/dashboard[/cyan]\n"
        f"[cyan]API Docs:  http://{cfg.api_host}:{cfg.api_port}/docs[/cyan]",
        border_style="blue"
    ))
    uvicorn.run("api.server:app", host=cfg.api_host, port=cfg.api_port, reload=cfg.api_reload)


def cmd_run(tickers):
    _check_key()
    from orchestrator import QuantOrchestrator
    orch   = QuantOrchestrator(tickers=tickers)
    result = asyncio.run(orch.run_async())
    rprint(f"\n[bold green]✅ Report saved → {result['report_path']}[/bold green]")


def cmd_quick(ticker):
    _check_key()
    import asyncio
    from data.fetcher        import fetch_all
    from agents.research     import ResearchAgent
    from agents.market_intel import MarketIntelAgent
    from agents.signal_gen   import SignalGenAgent
    import time

    ctx = fetch_all([ticker])
    ctx["agent_outputs"] = {"research":{}, "market_intel":{}, "signals":{}}
    for cls, key in [(ResearchAgent,"research"),(MarketIntelAgent,"market_intel"),(SignalGenAgent,"signals")]:
        r = cls().run(ctx, ticker=ticker)
        ctx["agent_outputs"][key][ticker] = r.parsed
        time.sleep(cfg.agent_pause_seconds)

    sig = ctx["agent_outputs"]["signals"][ticker]
    s   = sig.get("signal","HOLD")
    col = "green" if s=="BUY" else "red" if s=="SELL" else "yellow"
    rprint(Panel.fit(
        f"[bold white]{ticker}[/bold white]   [{col}]{s}[/{col}]   {sig.get('confidence',0)}% confidence\n"
        f"Target: [green]${sig.get('target_price',0):.2f}[/green]   "
        f"Stop: [red]${sig.get('stop_loss',0):.2f}[/red]   "
        f"Horizon: {sig.get('time_horizon','?')}\n\n"
        f"[dim]{sig.get('summary','')}[/dim]",
        border_style=col
    ))


def cmd_test():
    from data.fetcher import fetch_all
    data = fetch_all(["NVDA","AAPL"])
    for t in ["NVDA","AAPL"]:
        p = data["market"].get(t,{}).get("price",{})
        rprint(f"[green]{t}[/green]  ${p.get('current',0):.2f}  ({p.get('change_1d',0):+.2f}%)")
    rprint(f"\n[cyan]Macro:[/cyan] {data['economic'].get('interpretation','')[:120]}")
    rprint("[bold green]✅ Data layer OK[/bold green]")


if __name__ == "__main__":
    args = sys.argv[1:]
    cmd  = args[0] if args else "server"

    if cmd == "server":
        cmd_server()
    elif cmd == "run":
        tickers = args[1:] or cfg.default_tickers[:3]
        cmd_run(tickers)
    elif cmd == "quick" and len(args) > 1:
        cmd_quick(args[1].upper())
    elif cmd == "test":
        cmd_test()
    else:
        rprint("[yellow]Usage: python main.py [server|run TICKER...|quick TICKER|test][/yellow]")
