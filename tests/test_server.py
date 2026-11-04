"""
Smoke tests for FastAPI server and Server-Sent Events (server.py)
Validates /cells/top, /calls, /traces/{cell_id}, and SSE investigation streaming.
"""

import pytest
from fastapi.testclient import TestClient

import server
import config

client = TestClient(server.app)

def test_get_top_cells_endpoint():
    """Verify GET /cells/top returns top 25 priority hotspots."""
    response = client.get("/cells/top?count=25")
    assert response.status_code == 200
    data = response.json()
    assert "cells" in data
    assert len(data["cells"]) == 25
    
    first = data["cells"][0]
    assert "cell_id" in first
    assert "priority_score" in first
    assert "observed_lst_c" in first
    assert first["priority_score"] >= data["cells"][-1]["priority_score"]

def test_get_calls_endpoint():
    """Verify GET /calls returns telemetry log records."""
    response = client.get("/calls?limit=10")
    assert response.status_code == 200
    data = response.json()
    assert "calls" in data
    assert isinstance(data["calls"], list)

def test_get_traces_endpoint():
    """Verify GET /traces/{cell_id} serves precomputed replay trace."""
    # Find a cell that has a precomputed trace
    trace_files = list(config.TRACES_DIR.glob("*.json"))
    assert len(trace_files) > 0, "No precomputed trace files found!"
    
    sample_cell_id = int(trace_files[0].stem)
    response = client.get(f"/traces/{sample_cell_id}")
    assert response.status_code == 200
    trace = response.json()
    assert trace["cell_id"] == sample_cell_id
    assert "timeline" in trace
    assert "work_card" in trace

def test_serve_dashboard_html():
    """Verify GET / delivers the single-page HTML interface."""
    response = client.get("/")
    assert response.status_code == 200
    assert "Hotspot Detective" in response.text
    assert "Jaipur Urban Heat Diagnostic System" in response.text
    assert "jaipurMapCanvas" in response.text

def test_sse_investigate_stream():
    """Verify POST /investigate/{cell_id} streams Server-Sent Events."""
    trace_files = list(config.TRACES_DIR.glob("*.json"))
    sample_cell_id = int(trace_files[0].stem)

    response = client.post(f"/investigate/{sample_cell_id}?replay=true")
    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    
    content = response.text
    assert "event: start" in content
    assert "event: complete" in content

