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
import pandas as pd

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

import config
import agent
import tools
import critic
import llm
import build_table
import locality_resolver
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

_VALID_TRACE_EXECUTION_MODES = {
    "live_api",
    "offline_emulator",
    "simulated_fallback",
    "saved_replay",
}


def _validate_trace_record(
    trace_data: Any,
    cell_id: int,
    current_version: Optional[str],
) -> Optional[str]:
    """Return an explicit error string if saved trace fails integrity/version validation, else None."""
    if not current_version:
        return f"Active dataset version is missing; cannot validate saved trace for Cell #{cell_id}."
    if not isinstance(trace_data, dict):
        return f"Invalid trace payload for Cell #{cell_id}: expected JSON object."
    if trace_data.get("cell_id") != cell_id:
        return (
            f"Trace cell_id mismatch for Cell #{cell_id}: "
            f"found cell_id={trace_data.get('cell_id')!r}."
        )
    trace_version = trace_data.get("dataset_version")
    if not trace_version or not isinstance(trace_version, str):
        return (
            f"Trace rejected for Cell #{cell_id}: missing required dataset_version "
            f"(expected '{current_version}')."
        )
    if trace_version != current_version:
        return (
            f"Stale trace rejected for Cell #{cell_id}: trace version '{trace_version}' "
            f"!= dataset '{current_version}'."
        )
    exec_mode = trace_data.get("execution_mode")
    if not exec_mode or exec_mode not in _VALID_TRACE_EXECUTION_MODES:
        return (
            f"Trace rejected for Cell #{cell_id}: missing or invalid execution_mode ({exec_mode!r})."
        )
    work_card = trace_data.get("work_card")
    if isinstance(work_card, dict):
        if work_card.get("cell_id") != cell_id:
            return (
                f"Trace work_card cell_id mismatch for Cell #{cell_id}: "
                f"found {work_card.get('cell_id')!r}."
            )
        card_version = work_card.get("dataset_version")
        if card_version is not None and card_version != current_version:
            return (
                f"Stale trace work_card rejected for Cell #{cell_id}: "
                f"card version '{card_version}' != dataset '{current_version}'."
            )
    return None


# -----------------------------------------------------------------------------
# 1. Endpoints
# -----------------------------------------------------------------------------
@app.get("/cells/top")
def get_top_cells(
    count: int = Query(default=25, ge=1, le=100),
    refresh_localities: bool = Query(default=False),
):
    """Returns the top target hotspots ranked by Excess Heat over city median * Population."""
    try:
        current_version = build_table.read_dataset_version(config.CELLS_PARQUET_PATH)
        top_df = agent.get_top_target_cells(count=count)
        locality_map = locality_resolver.resolve_dataframe_localities(
            top_df,
            dataset_version=current_version,
            allow_network=True,
            force_refresh=refresh_localities,
        )
        total_grid_cells = len(tools.MODEL_MANAGER.df) if tools.MODEL_MANAGER.df is not None else len(top_df)
        records = []
        for _, row in top_df.iterrows():
            cid = int(row["cell_id"])
            trace_file = config.TRACES_DIR / f"{cid}.json"
            has_valid_trace = False
            if trace_file.exists():
                try:
                    t_meta = json.loads(trace_file.read_text(encoding="utf-8"))
                    has_valid_trace = _validate_trace_record(t_meta, cid, current_version) is None
                except Exception:
                    has_valid_trace = False
            loc = locality_map.get(cid) or {}
            records.append({
                "cell_id": cid,
                "rank": int(row["rank"]),
                "centroid_lon": float(row["centroid_lon"]),
                "centroid_lat": float(row["centroid_lat"]),
                "observed_lst_c": float(row["lst_c"]),
                "baseline_lst_c": float(row["baseline_lst_c"]),
                "residual_excess_lst_c": float(row["residual_excess_lst_c"]),
                "city_median_lst_c": float(row["city_median_lst_c"]),
                "excess_over_median_c": float(row["excess_over_median_c"]),
                "excess_lst_c": float(row["excess_over_median_c"]),
                "population": float(row["pop"]),
                "tree_frac": float(row["tree_frac"]) if pd.notna(row.get("tree_frac")) else None,
                "priority_score": round(float(row["priority_score"]), 1),
                "has_precomputed_trace": has_valid_trace,
                "locality_name": loc.get("locality_name"),
                "locality_source": loc.get("locality_source"),
                "locality_match_type": loc.get("locality_match_type"),
                "locality_confidence": loc.get("locality_confidence"),
                "locality_status": loc.get("locality_status", "unresolved"),
            })
        return {
            "total": len(records),
            "total_grid_cells": total_grid_cells,
            "dataset_version": current_version,
            "bbox_wgs84": config.BBOX_WGS84,
            "study_area_label": "Jaipur Bounding-Box Study Area (BBOX_WGS84, not official municipal boundary)",
            "city_median_lst_c": round(tools.MODEL_MANAGER.city_median_lst, 2),
            "cells": records,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/cells/grid")
def get_study_area_grid():
    """Returns compact observational 300 m grid coordinates and map layer metrics for the active dataset."""
    if tools.MODEL_MANAGER.model is None or tools.MODEL_MANAGER.df is None:
        tools.fit_model()
    df = tools.MODEL_MANAGER.df
    current_version = build_table.read_dataset_version(config.CELLS_PARQUET_PATH)
    city_median = round(float(tools.MODEL_MANAGER.city_median_lst), 2)
    grid_bounds = [
        round(float(df["centroid_lon"].min()), 5),
        round(float(df["centroid_lat"].min()), 5),
        round(float(df["centroid_lon"].max()), 5),
        round(float(df["centroid_lat"].max()), 5),
    ]
    cells_compact = [
        [
            int(cid),
            round(float(lon), 5),
            round(float(lat), 5),
            round(float(lst - city_median), 2) if pd.notna(lst) else None,
            round(float(pop), 1) if pd.notna(pop) else None,
            round(float(tf), 4) if pd.notna(tf) else None,
        ]
        for cid, lon, lat, lst, pop, tf in zip(
            df["cell_id"],
            df["centroid_lon"],
            df["centroid_lat"],
            df["lst_c"],
            df["pop"],
            df["tree_frac"],
        )
    ]
    return {
        "dataset_version": current_version,
        "bbox_wgs84": config.BBOX_WGS84,
        "grid_bounds": grid_bounds,
        "study_area_label": "Jaipur Bounding-Box Study Area (BBOX_WGS84, not official municipal boundary)",
        "city_median_lst_c": city_median,
        "total": len(cells_compact),
        "fields": ["cell_id", "lon", "lat", "excess_over_median_c", "pop", "tree_frac"],
        "cells": cells_compact,
    }


@app.get("/metadata")
def get_dataset_metadata():
    """Returns active dataset version, provenance summary, baseline fit metrics, and API key status."""
    if tools.MODEL_MANAGER.model is None or tools.MODEL_MANAGER.df is None:
        tools.fit_model()
    current_version = build_table.read_dataset_version(config.CELLS_PARQUET_PATH)
    prov_summary = {}
    if config.PROVENANCE_REPORT_PATH.exists():
        try:
            prov_summary = json.loads(config.PROVENANCE_REPORT_PATH.read_text(encoding="utf-8"))
        except Exception:
            prov_summary = {}
    return {
        "dataset_version": current_version,
        "data_mode": prov_summary.get("data_mode", "observed"),
        "study_area_label": "Jaipur Bounding-Box Study Area (BBOX_WGS84, not official municipal boundary)",
        "bbox_wgs84": config.BBOX_WGS84,
        "total_cells": len(tools.MODEL_MANAGER.df),
        "city_median_lst_c": round(tools.MODEL_MANAGER.city_median_lst, 2),
        "baseline_model_r2": round(tools.MODEL_MANAGER.r2, 4),
        "baseline_model_mae_c": round(tools.MODEL_MANAGER.mae, 3),
        "has_live_api_key": llm.has_live_api_key(),
        "date_range_queried": prov_summary.get("sources", {}).get("landsat_c2_l2", {}).get("date_range_queried", config.DATE_RANGE),
    }

@app.get("/calls")
def get_recent_calls(limit: int = Query(default=30, ge=1, le=200)):
    """Returns recent model calls from logs/calls.jsonl, separating live API vs simulated calls and token sources."""
    calls = []
    if config.CALLS_LOG_PATH.exists():
        with open(config.CALLS_LOG_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        rec = json.loads(line)
                        exec_mode = rec.get("execution_mode") or "legacy_unverified"
                        rec["execution_mode"] = exec_mode
                        is_live = (exec_mode == "live_api") and (rec.get("is_live_api", True) is True)
                        rec["is_live_api"] = is_live
                        if "token_source" not in rec:
                            if is_live:
                                rec["token_source"] = "api_usage"
                            elif exec_mode in ("offline_emulator", "simulated_fallback"):
                                rec["token_source"] = "estimated_offline"
                            else:
                                rec["token_source"] = "unknown"
                        if not is_live:
                            rec["cost_usd"] = 0.0
                        if rec.get("fallback_reason"):
                            rec["fallback_reason"] = llm.sanitize_error_message(rec["fallback_reason"])
                        calls.append(rec)
                    except Exception:
                        pass
    calls.reverse()
    live_count = sum(1 for c in calls if c.get("is_live_api") is True and c.get("execution_mode") == "live_api")
    emulator_count = sum(1 for c in calls if c.get("execution_mode") == "offline_emulator")
    fallback_count = sum(1 for c in calls if c.get("execution_mode") == "simulated_fallback")
    actual_api_in = sum(
        int(c.get("actual_api_input_tokens", c.get("input_tokens", 0)) or 0)
        for c in calls
        if c.get("is_live_api") is True and c.get("token_source") == "api_usage"
    )
    actual_api_out = sum(
        int(c.get("actual_api_output_tokens", c.get("output_tokens", 0)) or 0)
        for c in calls
        if c.get("is_live_api") is True and c.get("token_source") == "api_usage"
    )
    estimated_offline_tokens = sum(
        int(c.get("estimated_tokens", c.get("total_tokens", 0)) or 0)
        for c in calls
        if not (c.get("is_live_api") is True and c.get("token_source") == "api_usage")
    )
    live_cost_usd = round(
        sum(float(c.get("cost_usd", 0.0) or 0.0) for c in calls if c.get("is_live_api") is True),
        6,
    )
    mode_counts: Dict[str, int] = {}
    for c in calls:
        m = str(c.get("execution_mode", "unknown"))
        mode_counts[m] = mode_counts.get(m, 0) + 1

    return {
        "dataset_version": build_table.read_dataset_version(config.CELLS_PARQUET_PATH),
        "total_logged": len(calls),
        "live_api_calls": live_count,
        "offline_emulator_calls": emulator_count,
        "simulated_fallback_calls": fallback_count,
        "simulated_calls": len(calls) - live_count,
        "execution_mode_counts": mode_counts,
        "actual_api_input_tokens": actual_api_in,
        "actual_api_output_tokens": actual_api_out,
        "actual_api_tokens": actual_api_in + actual_api_out,
        "estimated_offline_tokens": estimated_offline_tokens,
        "live_cost_usd": live_cost_usd,
        "has_live_api_key": llm.has_live_api_key(),
        "calls": calls[:limit],
    }

@app.get("/traces/{cell_id}")
def get_trace(cell_id: int):
    """Returns the precomputed replay trace JSON for a cell strictly matching active dataset_version."""
    trace_file = config.TRACES_DIR / f"{cell_id}.json"
    if not trace_file.exists():
        raise HTTPException(status_code=404, detail=f"No precomputed trace found for Cell #{cell_id}")
    try:
        with open(trace_file, "r", encoding="utf-8") as f:
            trace_data = json.load(f)
    except Exception as exc:
        raise HTTPException(status_code=409, detail=f"Corrupt trace file for Cell #{cell_id}: {exc}")

    current_version = build_table.read_dataset_version(config.CELLS_PARQUET_PATH)
    err = _validate_trace_record(trace_data, cell_id, current_version)
    if err:
        raise HTTPException(status_code=409, detail=err)
    return trace_data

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
async def sse_stream_generator(
    cell_id: int,
    replay: bool = False,
    current_version: Optional[str] = None,
    validated_replay_trace: Optional[Dict[str, Any]] = None,
):
    """
    Streams the investigation step-by-step to the web dashboard.
    Never silently falls back from a stale or invalid replay trace into live/offline execution.
    """
    active_version = current_version or build_table.read_dataset_version(config.CELLS_PARQUET_PATH)

    # 1. Validated Replay mode
    if replay and validated_replay_trace is not None:
        timeline = validated_replay_trace.get("timeline", [])
        yield (
            f"event: start\ndata: {json.dumps({'cell_id': cell_id, 'mode': 'replay', 'execution_mode': 'saved_replay', 'trace_origin_mode': validated_replay_trace.get('execution_mode', 'offline_emulator'), 'dataset_version': active_version, 'rank': validated_replay_trace.get('rank', 1)})}\n\n"
        )
        await asyncio.sleep(0.15)

        for step in timeline:
            stype = step.get("type", "step")
            yield f"event: {stype}\ndata: {json.dumps(step)}\n\n"
            await asyncio.sleep(0.35)

        replay_card = validated_replay_trace.get("work_card") or {}
        replay_valid = bool(replay_card) and bool(replay_card.get("evidence_validated", True))
        yield (
            f"event: complete\ndata: {json.dumps({'cell_id': cell_id, 'status': 'investigation_complete' if replay_valid else 'investigation_incomplete', 'execution_mode': 'saved_replay', 'dataset_version': active_version, 'work_card_present': bool(replay_card), 'evidence_validated': replay_valid})}\n\n"
        )
        return

    # 2. Live or Offline Emulator Agent Investigation Mode
    start_mode = "attempting_live_api" if llm.has_live_api_key() else "offline_emulator"
    yield f"event: start\ndata: {json.dumps({'cell_id': cell_id, 'mode': 'live', 'execution_mode': start_mode, 'dataset_version': active_version})}\n\n"
    await asyncio.sleep(0.1)

    # Step 1: Gather
    evidence = tools.get_cell_evidence(cell_id)
    yield f"event: evidence\ndata: {json.dumps(evidence.model_dump())}\n\n"
    await asyncio.sleep(0.3)

    # Step 2: Run Agent Loop
    state = agent.investigate_cell(cell_id)
    actual_mode = state.get("execution_mode", "offline_emulator")
    fallback_reason = state.get("fallback_reason")
    tool_results = state.get("tool_results", {})

    for cid, res in tool_results.items():
        if "feature" in res:
            yield f"event: tool_result\ndata: {json.dumps(res)}\n\n"
            await asyncio.sleep(0.35)

    # Step 3: Wonder Critic
    card_dict = state.get("work_card")
    validated_card = None
    if card_dict:
        card = WorkCard.model_validate(card_dict)
        card = critic.review_card(card)
        validated_card = card
        if card.critic_result:
            yield f"event: critic\ndata: {json.dumps(card.critic_result.model_dump())}\n\n"
            await asyncio.sleep(0.3)

        yield f"event: work_card\ndata: {json.dumps(card.model_dump())}\n\n"

    card_valid = bool(validated_card is not None and validated_card.evidence_validated is True)
    yield (
        f"event: complete\ndata: {json.dumps({'cell_id': cell_id, 'status': 'investigation_complete' if card_valid else 'investigation_incomplete', 'execution_mode': actual_mode, 'fallback_reason': fallback_reason, 'dataset_version': active_version, 'work_card_present': validated_card is not None, 'evidence_validated': card_valid})}\n\n"
    )

@app.api_route("/investigate/{cell_id}", methods=["GET", "POST"])
async def investigate_stream(
    cell_id: int,
    replay: bool = Query(default=True, description="Use precomputed trace for instant replay")
):
    """Streams server-sent events for the investigation of a cell."""
    current_version = build_table.read_dataset_version(config.CELLS_PARQUET_PATH)
    if not current_version:
        raise HTTPException(
            status_code=500,
            detail="Active dataset has no valid dataset_version.",
        )

    validated_replay_trace: Optional[Dict[str, Any]] = None
    trace_file = config.TRACES_DIR / f"{cell_id}.json"
    if replay:
        if not trace_file.exists():
            raise HTTPException(
                status_code=404,
                detail=(
                    f"Replay trace requested (replay=true) but no saved trace exists for Cell #{cell_id}. "
                    f"Pass replay=false to run a fresh investigation."
                ),
            )
        try:
            with open(trace_file, "r", encoding="utf-8") as f:
                trace_data = json.load(f)
        except Exception as exc:
            raise HTTPException(
                status_code=409,
                detail=f"Corrupt trace file for Cell #{cell_id}: {exc}",
            )
        err = _validate_trace_record(trace_data, cell_id, current_version)
        if err:
            raise HTTPException(status_code=409, detail=err)
        validated_replay_trace = trace_data

    return StreamingResponse(
        sse_stream_generator(
            cell_id=cell_id,
            replay=replay,
            current_version=current_version,
            validated_replay_trace=validated_replay_trace,
        ),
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

