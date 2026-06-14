"""
api/server.py  —  Enterprise FastAPI Application
──────────────────────────────────────────────────
Production-ready API with:
  • WebSocket live progress streaming (real-time dashboard updates)
  • Background job execution (non-blocking)
  • Job registry with status polling
  • Full CORS config for frontend
  • OpenAPI docs at /docs
  • Health check with uptime
  • Versioned endpoints (/api/v1/...)
"""

from __future__ import annotations
import asyncio
import uuid
import time
import os
import glob
import json
from datetime import datetime
from typing import Any

from fastapi               import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses     import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles   import StaticFiles

from core.config  import get_settings
from core.logger  import get_logger
from core.models  import (
    AnalysisRequest, AnalysisResult, QuickSignalResponse,
    PipelineStatus, HealthResponse
)

cfg = get_settings()
log = get_logger(__name__)

_start_time = time.time()

# ── Job registry (in-memory; use Redis in prod) ────────────────────────────
_jobs:    dict[str, dict] = {}
_ws_pool: dict[str, list[WebSocket]] = {}   # job_id → connected sockets


app = FastAPI(
    title       = cfg.platform_name,
    description = "Enterprise AI Quantitative Research & Trading Intelligence Platform",
    version     = cfg.platform_version,
    docs_url    = "/docs",
    redoc_url   = "/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins     = ["*"],
    allow_credentials = True,
    allow_methods     = ["*"],
    allow_headers     = ["*"],
)

# ── Static files & dashboard ───────────────────────────────────────────────
try:
    app.mount("/static", StaticFiles(directory="dashboard/static"), name="static")
except Exception:
    pass   # Static dir may not exist yet


# ─────────────────────────────────────────────────────────────────────────────
# WEBSOCKET MANAGER
# ─────────────────────────────────────────────────────────────────────────────

async def broadcast(job_id: str, payload: dict):
    """Send a JSON event to all WebSocket clients subscribed to a job."""
    dead = []
    for ws in _ws_pool.get(job_id, []):
        try:
            await ws.send_json(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        _ws_pool.get(job_id, []).remove(ws)


@app.websocket("/ws/{job_id}")
async def ws_endpoint(websocket: WebSocket, job_id: str):
    """
    Subscribe to live pipeline progress for a job.
    Clients receive JSON events:
      { "stage": "research", "progress": 35, "message": "...", "timestamp": "..." }
    """
    await websocket.accept()
    _ws_pool.setdefault(job_id, []).append(websocket)
    log.info(f"WS client connected → job {job_id}")

    # Immediately send current job status if it exists
    if job_id in _jobs:
        await websocket.send_json(_jobs[job_id])

    try:
        while True:
            await websocket.receive_text()   # Keep alive (ping)
    except WebSocketDisconnect:
        _ws_pool.get(job_id, []).remove(websocket) if websocket in _ws_pool.get(job_id, []) else None
        log.info(f"WS client disconnected → job {job_id}")


# ─────────────────────────────────────────────────────────────────────────────
# HEALTH & STATUS
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/", response_model=HealthResponse, tags=["System"])
def health():
    return HealthResponse(
        status      = "healthy",
        platform    = cfg.platform_name,
        version     = cfg.platform_version,
        environment = cfg.environment,
        timestamp   = datetime.now().isoformat(),
        agents      = ["Research","Market Intel","Signal Gen","Risk Mgmt","Backtest","Portfolio","Reporter"],
        uptime_sec  = round(time.time() - _start_time, 1),
    )

@app.get("/api/v1/status", tags=["System"])
def system_status():
    return {
        "platform":     cfg.platform_name,
        "version":      cfg.platform_version,
        "active_jobs":  len([j for j in _jobs.values() if j.get("status") == "running"]),
        "total_jobs":   len(_jobs),
        "reports":      len(glob.glob(f"{cfg.reports_dir}/*.md")),
        "uptime_sec":   round(time.time() - _start_time, 1),
        "watchlist":    cfg.default_tickers,
    }


# ─────────────────────────────────────────────────────────────────────────────
# ANALYSIS ENDPOINTS
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/v1/analyse", tags=["Analysis"])
async def run_analysis(request: AnalysisRequest, background_tasks: BackgroundTasks):
    """
    Launch a full multi-agent analysis pipeline.
    Returns immediately with a job_id.
    Poll /api/v1/jobs/{job_id} or connect to /ws/{job_id} for live progress.
    """
    job_id  = str(uuid.uuid4())[:8]
    tickers = [t.upper().strip() for t in request.tickers[:6]]

    _jobs[job_id] = {
        "job_id":     job_id,
        "status":     "queued",
        "stage":      "queued",
        "progress":   0,
        "tickers":    tickers,
        "started_at": datetime.now().isoformat(),
        "message":    "Job queued",
    }

    background_tasks.add_task(_run_pipeline, job_id, tickers, request)

    return {
        "job_id":    job_id,
        "status":    "queued",
        "tickers":   tickers,
        "ws_url":    f"/ws/{job_id}",
        "poll_url":  f"/api/v1/jobs/{job_id}",
        "message":   "Pipeline started. Connect to ws_url for live progress.",
    }


async def _run_pipeline(job_id: str, tickers: list[str], request: AnalysisRequest):
    """Background task — runs orchestrator and broadcasts progress."""
    from orchestrator import QuantOrchestrator

    async def on_progress(status: PipelineStatus):
        payload = status.model_dump()
        payload["timestamp"] = datetime.now().isoformat()
        _jobs[job_id].update(payload)
        await broadcast(job_id, payload)

    try:
        _jobs[job_id]["status"] = "running"
        orch   = QuantOrchestrator(tickers=tickers, job_id=job_id, on_progress=on_progress)
        result = await orch.run_async()

        _jobs[job_id].update({
            "status":      "complete",
            "stage":       "complete",
            "progress":    100,
            "result":      {
                "report_path": result["report_path"],
                "signals":     result["signals"],
                "portfolio":   result["portfolio"],
                "elapsed_sec": result["elapsed_sec"],
            },
            "message": f"Complete in {result['elapsed_sec']}s",
        })
        await broadcast(job_id, _jobs[job_id])

    except Exception as e:
        log.error(f"Pipeline failed job {job_id}: {e}")
        _jobs[job_id].update({
            "status":  "error",
            "message": str(e),
            "progress": 0,
        })
        await broadcast(job_id, _jobs[job_id])


@app.get("/api/v1/jobs/{job_id}", tags=["Analysis"])
def get_job(job_id: str):
    """Poll the status of a running or complete job."""
    if job_id not in _jobs:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    return _jobs[job_id]


@app.get("/api/v1/jobs", tags=["Analysis"])
def list_jobs():
    """List all jobs (recent first)."""
    jobs = list(_jobs.values())
    jobs.sort(key=lambda j: j.get("started_at",""), reverse=True)
    return {"count": len(jobs), "jobs": jobs[:20]}


@app.get("/api/v1/quick/{ticker}", response_model=QuickSignalResponse, tags=["Analysis"])
async def quick_signal(ticker: str):
    """
    Fast single-ticker signal — Research + Market Intel + Signal agents only.
    Returns in ~30-60 seconds. No backtest, no portfolio optimisation.
    """
    ticker = ticker.upper().strip()
    try:
        from data.fetcher        import fetch_all
        from agents.research     import ResearchAgent
        from agents.market_intel import MarketIntelAgent
        from agents.signal_gen   import SignalGenAgent

        context = await asyncio.to_thread(fetch_all, [ticker])
        context["agent_outputs"] = {"research":{}, "market_intel":{}, "signals":{}}

        for agent_cls, key in [(ResearchAgent,"research"),(MarketIntelAgent,"market_intel"),(SignalGenAgent,"signals")]:
            r = await asyncio.to_thread(agent_cls().run, context, ticker)
            context["agent_outputs"][key][ticker] = r.parsed
            await asyncio.sleep(cfg.agent_pause_seconds)

        sig   = context["agent_outputs"]["signals"][ticker]
        res   = context["agent_outputs"]["research"][ticker]
        mkt   = context["agent_outputs"]["market_intel"][ticker]
        price = context.get("market",{}).get(ticker,{}).get("price",{}).get("current",0)

        return QuickSignalResponse(
            ticker       = ticker,
            price        = price,
            signal       = sig.get("signal","HOLD"),
            confidence   = sig.get("confidence",50),
            target       = sig.get("target_price",0),
            stop_loss    = sig.get("stop_loss",0),
            time_horizon = sig.get("time_horizon","Unknown"),
            summary      = sig.get("summary",""),
            sentiment    = res.get("sentiment_label","Neutral"),
            regime       = mkt.get("market_regime","Unknown"),
            timestamp    = datetime.now().isoformat(),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ─────────────────────────────────────────────────────────────────────────────
# REPORTS ENDPOINTS
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/v1/reports", tags=["Reports"])
def list_reports():
    os.makedirs(cfg.reports_dir, exist_ok=True)
    files = sorted(glob.glob(f"{cfg.reports_dir}/*.md"), reverse=True)
    return {
        "count": len(files),
        "reports": [
            {
                "filename":  os.path.basename(f),
                "size_kb":   round(os.path.getsize(f)/1024, 1),
                "created":   datetime.fromtimestamp(os.path.getmtime(f)).isoformat(),
                "url":       f"/api/v1/reports/{os.path.basename(f)}",
                "json_url":  f"/api/v1/reports/{os.path.basename(f).replace('.md','.json')}",
            }
            for f in files
        ]
    }


@app.get("/api/v1/reports/{filename}", tags=["Reports"])
def get_report(filename: str):
    path = f"{cfg.reports_dir}/{filename}"
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Report not found")
    if filename.endswith(".json"):
        with open(path) as f:
            return json.load(f)
    with open(path, encoding="utf-8") as f:
        return PlainTextResponse(f.read(), media_type="text/markdown")


@app.get("/api/v1/reports/{filename}/download", tags=["Reports"])
def download_report(filename: str):
    path = f"{cfg.reports_dir}/{filename}"
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Report not found")
    return FileResponse(path, media_type="application/octet-stream", filename=filename)


# ─────────────────────────────────────────────────────────────────────────────
# DASHBOARD ENDPOINT
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/dashboard", tags=["Dashboard"])
def dashboard():
    path = "dashboard/templates/index.html"
    if os.path.exists(path):
        return FileResponse(path)
    return JSONResponse({"message": "Dashboard available at /docs for now"})
