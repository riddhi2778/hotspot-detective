"""
Hotspot Detective: FastAPI Backend Server (server.py)
Provides REST endpoints and Server-Sent Events (SSE) streaming for
real-time agent investigation replay and live telemetry.
"""

import os
import json
import asyncio
from pathlib import Path
from typing import List, Dict, Any, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

import config
import agent
import tools
import critic
from schemas import WorkCard

from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("[Server] Initializing baseline heat model on cells.parquet...")
    try:
        tools.fit_model()
        print("[Server] Baseline model initialized successfully.")
    except Exception as e:
        print(f"[Server] Model initialization note: {e}")
    yield

app = FastAPI(
    title="Hotspot Detective API",
    description="Jaipur Urban Heat Diagnostic System powered by Meta Muse Spark & Wonder",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# -----------------------------------------------------------------------------
# 1. Endpoints
# -----------------------------------------------------------------------------
@app.get("/cells/top")
def get_top_cells(count: int = Query(default=25, ge=1, le=100)):
    """Returns the top target hotspots ranked by Excess Heat * Population."""
    try:
        top_df = agent.get_top_target_cells(count=count)
        records = []
        for _, row in top_df.iterrows():
            cid = int(row["cell_id"])
            records.append({
                "cell_id": cid,
                "rank": int(row["rank"]),
                "centroid_lon": float(row["centroid_lon"]),
                "centroid_lat": float(row["centroid_lat"]),
                "observed_lst_c": float(row["lst_c"]),
                "excess_lst_c": float(row["excess_heat_c"]),
                "population": float(row["pop"]),
                "priority_score": round(float(row["priority_score"]), 1),
                "has_precomputed_trace": (config.TRACES_DIR / f"{cid}.json").exists(),
            })
        return {"total": len(records), "cells": records}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/calls")
def get_recent_calls(limit: int = Query(default=30, ge=1, le=200)):
    """Returns recent Meta model calls from the audit log (logs/calls.jsonl)."""
    calls = []
    if config.CALLS_LOG_PATH.exists():
        with open(config.CALLS_LOG_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        calls.append(json.loads(line))
                    except Exception:
                        pass
    calls.reverse()
    return {"total_logged": len(calls), "calls": calls[:limit]}

@app.get("/traces/{cell_id}")
def get_trace(cell_id: int):
    """Returns the precomputed replay trace JSON for a cell."""
    trace_file = config.TRACES_DIR / f"{cell_id}.json"
    if not trace_file.exists():
        raise HTTPException(status_code=404, detail=f"No precomputed trace found for Cell #{cell_id}")
    with open(trace_file, "r", encoding="utf-8") as f:
        return json.load(f)

@app.get("/gazetteer")
def get_gazetteer():
    """Returns the OpenStreetMap-verified Jaipur neighborhood gazetteer."""
    gaz_file = Path("data/jaipur_gazetteer.json")
    if not gaz_file.exists():
        return {}
    with open(gaz_file, "r", encoding="utf-8") as f:
        return json.load(f)

# -----------------------------------------------------------------------------
# 2. Server-Sent Events (SSE) Streaming
# -----------------------------------------------------------------------------
async def sse_stream_generator(cell_id: int, replay: bool = False):
    """
    Streams the investigation step-by-step to the web dashboard.
    Yields events: evidence, hypothesis, tool_call, tool_result, critic, work_card, complete.
    """
    trace_file = config.TRACES_DIR / f"{cell_id}.json"
    
    # 1. Replay mode (if replay requested and trace exists)
    if replay and trace_file.exists():
        with open(trace_file, "r", encoding="utf-8") as f:
            trace_data = json.load(f)

        timeline = trace_data.get("timeline", [])
        
        # Preamble event
        yield f"event: start\ndata: {json.dumps({'cell_id': cell_id, 'mode': 'replay', 'rank': trace_data.get('rank', 1)})}\n\n"
        await asyncio.sleep(0.15)

        for step in timeline:
            stype = step.get("type", "step")
            yield f"event: {stype}\ndata: {json.dumps(step)}\n\n"
            await asyncio.sleep(0.35)

        yield f"event: complete\ndata: {json.dumps({'cell_id': cell_id, 'status': 'investigation_complete'})}\n\n"
        return

    # 2. Live Agent Investigation Mode
    yield f"event: start\ndata: {json.dumps({'cell_id': cell_id, 'mode': 'live'})}\n\n"
    await asyncio.sleep(0.1)

    # Step 1: Gather
    evidence = tools.get_cell_evidence(cell_id)
    yield f"event: evidence\ndata: {json.dumps(evidence.model_dump())}\n\n"
    await asyncio.sleep(0.3)

    # Step 2: Run Agent Loop
    state = agent.investigate_cell(cell_id)
    tool_results = state.get("tool_results", {})

    for cid, res in tool_results.items():
        if "feature" in res:
            yield f"event: tool_result\ndata: {json.dumps(res)}\n\n"
            await asyncio.sleep(0.35)

    # Step 3: Wonder Critic
    card_dict = state.get("work_card")
    if card_dict:
        card = WorkCard.model_validate(card_dict)
        card = critic.review_card(card)
        if card.critic_result:
            yield f"event: critic\ndata: {json.dumps(card.critic_result.model_dump())}\n\n"
            await asyncio.sleep(0.3)

        yield f"event: work_card\ndata: {json.dumps(card.model_dump())}\n\n"

    yield f"event: complete\ndata: {json.dumps({'cell_id': cell_id, 'status': 'investigation_complete'})}\n\n"

@app.api_route("/investigate/{cell_id}", methods=["GET", "POST"])
async def investigate_stream(
    cell_id: int,
    replay: bool = Query(default=True, description="Use precomputed trace for instant replay")
):
    """Streams server-sent events for the investigation of a cell."""
    return StreamingResponse(
        sse_stream_generator(cell_id=cell_id, replay=replay),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )

# -----------------------------------------------------------------------------
# 3. Static Web Dashboard Delivery (Next.js frontend with web/ fallback)
# -----------------------------------------------------------------------------
FRONTEND_OUT = config.BASE_DIR / "frontend" / "out"
WEB_DIR = config.BASE_DIR / "web"
WEB_DIR.mkdir(parents=True, exist_ok=True)

if (FRONTEND_OUT / "_next").exists():
    app.mount("/_next", StaticFiles(directory=str(FRONTEND_OUT / "_next")), name="next_static")

@app.get("/", response_class=HTMLResponse)
def serve_dashboard():
    """Serves the single-page Next.js web dashboard with fallback to web/index.html."""
    next_index = FRONTEND_OUT / "index.html"
    if next_index.exists():
        with open(next_index, "r", encoding="utf-8") as f:
            return HTMLResponse(f.read())
    index_file = WEB_DIR / "index.html"
    if index_file.exists():
        with open(index_file, "r", encoding="utf-8") as f:
            return HTMLResponse(f.read())
    return HTMLResponse("<h2>Dashboard index.html not found yet.</h2>", status_code=404)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="127.0.0.1", port=8000, reload=True)

