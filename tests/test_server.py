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
    """Verify GET / delivers the built Next.js dashboard HTML interface."""
    response = client.get("/")
    assert response.status_code == 200
    assert "Hotspot Detective" in response.text
    assert "Hotspot Detective | Jaipur Urban Heat Analysis" in response.text
    assert "jaipurMapCanvas" in response.text
    assert "48.19" not in response.text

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


def test_stale_trace_rejected_on_version_mismatch(tmp_path, monkeypatch):
    """Both /traces/{cell_id} and /investigate/{cell_id}?replay=true must reject mismatched/missing trace versions without falling back."""
    import json
    import agent
    import build_table

    stale_dir = tmp_path / "traces"
    stale_dir.mkdir()
    active_ver = build_table.read_dataset_version(config.CELLS_PARQUET_PATH)

    # 1. Valid trace -> 200 OK
    (stale_dir / "4220.json").write_text(
        json.dumps({
            "cell_id": 4220,
            "dataset_version": active_ver,
            "execution_mode": "offline_emulator",
            "timeline": [{"step": 1, "type": "evidence", "details": {}}],
            "work_card": {"cell_id": 4220, "dataset_version": active_ver},
        }),
        encoding="utf-8",
    )
    # 2. Mismatched version -> 409
    (stale_dir / "99999.json").write_text(
        json.dumps({"cell_id": 99999, "dataset_version": "observed-stale000000", "execution_mode": "offline_emulator"}),
        encoding="utf-8",
    )
    # 3. Missing dataset_version -> 409
    (stale_dir / "99998.json").write_text(
        json.dumps({"cell_id": 99998, "execution_mode": "offline_emulator"}),
        encoding="utf-8",
    )
    # 4. Mismatched cell_id inside trace -> 409
    (stale_dir / "99997.json").write_text(
        json.dumps({"cell_id": 12345, "dataset_version": active_ver, "execution_mode": "offline_emulator"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "TRACES_DIR", stale_dir)

    # Guard: replay on invalid traces MUST NOT silently invoke agent.investigate_cell
    def _must_not_run_agent(*args, **kwargs):
        raise AssertionError("Silent fallback from stale replay into live/offline investigation occurred!")
    monkeypatch.setattr(agent, "investigate_cell", _must_not_run_agent)

    # Valid trace succeeds
    assert client.get("/traces/4220").status_code == 200
    sse_ok = client.post("/investigate/4220?replay=true")
    assert sse_ok.status_code == 200
    assert "saved_replay" in sse_ok.text

    # Mismatched, missing-version, and mismatched-cell_id traces ALL fail 409 on both /traces and /investigate?replay=true
    for bad_id in (99999, 99998, 99997):
        resp = client.get(f"/traces/{bad_id}")
        assert resp.status_code == 409
        sse_bad = client.post(f"/investigate/{bad_id}?replay=true")
        assert sse_bad.status_code == 409


def test_missing_trace_with_replay_true_returns_404(tmp_path, monkeypatch):
    """Requesting replay=true when no saved trace exists must return 404 rather than running a fresh investigation."""
    import agent

    empty_dir = tmp_path / "empty_traces"
    empty_dir.mkdir()
    monkeypatch.setattr(config, "TRACES_DIR", empty_dir)

    def _must_not_run_agent(*args, **kwargs):
        raise AssertionError("Silent fallback from missing replay trace into investigation occurred!")

    monkeypatch.setattr(agent, "investigate_cell", _must_not_run_agent)
    resp = client.post("/investigate/4220?replay=true")
    assert resp.status_code == 404
    assert "no saved trace exists" in resp.json()["detail"].lower()


def test_metadata_and_calls_execution_mode_endpoints(tmp_path, monkeypatch):
    """Verify /metadata and /calls expose dataset_version and separate actual API tokens vs estimated offline tokens."""
    import json

    meta_resp = client.get("/metadata")
    assert meta_resp.status_code == 200
    meta = meta_resp.json()
    assert meta["dataset_version"].startswith("observed-")
    assert meta["data_mode"] == "observed"
    assert meta["total_cells"] > 10000

    # Test /calls aggregation on isolated log containing live_api + simulated_fallback + offline_emulator
    calls_file = tmp_path / "calls.jsonl"
    calls_file.write_text(
        "\n".join([
            json.dumps({
                "model": "muse-spark-1.3", "execution_mode": "live_api", "is_live_api": True,
                "token_source": "api_usage", "input_tokens": 100, "output_tokens": 25, "total_tokens": 125,
                "actual_api_input_tokens": 100, "actual_api_output_tokens": 25, "actual_api_total_tokens": 125,
                "estimated_tokens": 0, "cost_usd": 0.0001, "dataset_version": meta["dataset_version"],
            }),
            json.dumps({
                "model": "muse-spark-1.3", "execution_mode": "simulated_fallback", "is_live_api": False,
                "token_source": "estimated_offline", "input_tokens": 400, "output_tokens": 100, "total_tokens": 500,
                "actual_api_total_tokens": 0, "estimated_tokens": 500, "cost_usd": 0.5,
                "dataset_version": meta["dataset_version"],
            }),
            json.dumps({
                "model": "muse-wonder-1.0", "execution_mode": "offline_emulator", "is_live_api": False,
                "token_source": "estimated_offline", "input_tokens": 200, "output_tokens": 50, "total_tokens": 250,
                "actual_api_total_tokens": 0, "estimated_tokens": 250, "cost_usd": 0.0,
                "dataset_version": meta["dataset_version"],
            }),
        ]) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "CALLS_LOG_PATH", calls_file)

    calls_resp = client.get("/calls?limit=10")
    assert calls_resp.status_code == 200
    cdata = calls_resp.json()
    assert cdata["live_api_calls"] == 1
    assert cdata["offline_emulator_calls"] == 1
    assert cdata["simulated_fallback_calls"] == 1
    assert cdata["simulated_calls"] == 2
    assert cdata["actual_api_tokens"] == 125
    assert cdata["estimated_offline_tokens"] == 750
    assert cdata["live_cost_usd"] == 0.0001
    assert cdata["dataset_version"] == meta["dataset_version"]


def test_get_grid_endpoint_and_excess_arithmetic():
    """Verify GET /cells/grid serves all 11,312 observed cells and /cells/top keeps excess arithmetic separate."""
    grid_resp = client.get("/cells/grid")
    assert grid_resp.status_code == 200
    gdata = grid_resp.json()
    assert gdata["total"] == 11312
    assert len(gdata["cells"]) == 11312
    assert gdata["dataset_version"].startswith("observed-")
    assert gdata["fields"] == ["cell_id", "lon", "lat", "excess_over_median_c", "pop", "tree_frac"]
    # Verify non-trivial tree_frac distribution in full grid (never replaced by temperature residuals)
    tree_vals = [row[5] for row in gdata["cells"] if row[5] is not None]
    assert len(tree_vals) == 11312
    assert all(0.0 <= t <= 1.0 for t in tree_vals)

    top_resp = client.get("/cells/top?count=25")
    assert top_resp.status_code == 200
    tdata = top_resp.json()
    city_med = tdata["city_median_lst_c"]
    assert abs(city_med - 48.2) > 1.0  # Old calibrated 48.2 baseline must never appear
    for cell in tdata["cells"]:
        assert cell["tree_frac"] is not None and 0.0 <= cell["tree_frac"] <= 1.0
        # Verify residual vs study-area median excess never mix
        expected_residual = round(cell["observed_lst_c"] - cell["baseline_lst_c"], 2)
        expected_median_ex = round(cell["observed_lst_c"] - city_med, 2)
        assert abs(cell["residual_excess_lst_c"] - expected_residual) <= 0.02
        assert abs(cell["excess_over_median_c"] - expected_median_ex) <= 0.02
        assert cell["excess_lst_c"] == cell["excess_over_median_c"]


def test_frontend_bundle_and_built_export_consistency():
    """Verify traces_bundle.json matches active backend traces and built frontend/out has no stale calibrated data."""
    import json

    bundle_path = config.BASE_DIR / "frontend" / "utils" / "traces_bundle.json"
    assert bundle_path.exists()
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))

    trace_files = sorted(config.TRACES_DIR.glob("*.json"))
    assert len(bundle) == len(trace_files) == 25

    meta = client.get("/metadata").json()
    active_ver = meta["dataset_version"]

    for tf in trace_files:
        raw_t = json.loads(tf.read_text(encoding="utf-8"))
        cid_str = str(raw_t["cell_id"])
        assert cid_str in bundle
        bt = bundle[cid_str]
        assert bt["dataset_version"] == active_ver
        assert bt["work_card"]["supported_causes"] == raw_t["work_card"]["supported_causes"]
        assert bt["work_card"]["rejected_hypotheses"] == raw_t["work_card"]["rejected_hypotheses"]
        assert bt["work_card"]["not_testable_hypotheses"] == raw_t["work_card"]["not_testable_hypotheses"]
        for step in bt.get("timeline", []):
            if step.get("status") == "not_testable":
                assert step.get("effect_c") is None
                assert step.get("p_value") is None

    # Scan frontend source and built export for stale calibrated baseline / legacy cell IDs
    # plus Part 4 forbidden causal/peer-review/payload/API-key claims
    out_dir = config.BASE_DIR / "frontend" / "out"
    assert (out_dir / "index.html").exists()
    stale_patterns = [
        "48.19",
        "48.2 °C",
        "48.2°C",
        "Nahargarh Ridge",
        "heatCore",
        "Verified Cause",
        "Confirmed Cause",
        "Validated for Municipal Intervention",
        "Estimated Cooling",
        "Guaranteed Cooling",
        "Independent scientific peer reviewer",
        "Live monitoring active",
        "exact timestamps, tokens, and response payloads",
    ]
    checked_files = (
        list((config.BASE_DIR / "frontend" / "app").rglob("*.tsx"))
        + list((config.BASE_DIR / "frontend" / "components").rglob("*.tsx"))
        + list((config.BASE_DIR / "frontend" / "utils").glob("*.ts"))
        + list(out_dir.glob("*.html"))
        + list((out_dir / "_next" / "static" / "chunks").rglob("*.js"))
    )
    for fpath in checked_files:
        text = fpath.read_text(encoding="utf-8", errors="ignore")
        for pat in stale_patterns:
            assert pat not in text, f"Found stale string '{pat}' in {fpath}"
    # Verify legacy calibrated gazetteer IDs (6446, 3412) do not appear in active gazetteer or bundle
    gaz = json.loads((config.BASE_DIR / "frontend" / "utils" / "jaipur_gazetteer.json").read_text(encoding="utf-8"))
    for legacy_id in ("6446", "3412"):
        assert legacy_id not in gaz
        assert legacy_id not in bundle


def test_sse_investigate_never_claims_live_api_from_key_alone(monkeypatch):
    """SSE start/complete must report actual execution mode and fallback reason rather than inferring live_api from MODEL_API_KEY."""
    import agent
    import build_table

    monkeypatch.setenv(config.MODEL_ENV_KEY_NAME, "sk-dummy-test-key-12345")
    active_ver = build_table.read_dataset_version(config.CELLS_PARQUET_PATH)

    def _fake_investigate(cell_id):
        return {
            "cell_id": cell_id,
            "dataset_version": active_ver,
            "execution_mode": "simulated_fallback",
            "fallback_reason": "Upstream HTTP 401 simulated",
            "tool_results": {},
            "work_card": {
                "cell_id": cell_id,
                "centroid": [26.95, 75.76],
                "observed_heat": 49.4,
                "excess_heat": 3.4,
                "dataset_version": active_ver,
                "execution_mode": "simulated_fallback",
                "evidence_validated": True,
                "supported_causes": [],
                "rejected_hypotheses": [],
                "not_testable_hypotheses": [],
                "fix_options": [],
            },
        }

    monkeypatch.setattr(agent, "investigate_cell", _fake_investigate)
    resp = client.post("/investigate/4220?replay=false")
    assert resp.status_code == 200
    body = resp.text
    # First event (start) must not claim live_api just because key env var is set
    start_line = [ln for ln in body.splitlines() if '"execution_mode"' in ln and '"attempting_live_api"' in ln]
    assert len(start_line) == 1
    assert '"execution_mode": "simulated_fallback"' in body
    assert '"fallback_reason": "Upstream HTTP 401 simulated"' in body
    assert '"evidence_validated": true' in body


def test_sse_incomplete_when_work_card_missing_or_unvalidated(monkeypatch):
    """SSE complete event must report investigation_incomplete when work_card is absent or evidence_validated=False."""
    import agent
    import build_table

    active_ver = build_table.read_dataset_version(config.CELLS_PARQUET_PATH)

    def _incomplete_investigate(cell_id):
        return {
            "cell_id": cell_id,
            "dataset_version": active_ver,
            "execution_mode": "offline_emulator",
            "tool_results": {},
            "work_card": {
                "cell_id": cell_id,
                "centroid": [26.95, 75.76],
                "observed_heat": 49.4,
                "excess_heat": 3.4,
                "dataset_version": active_ver,
                "execution_mode": "offline_emulator",
                "evidence_validated": False,
                "supported_causes": [],
                "rejected_hypotheses": [],
                "not_testable_hypotheses": [],
                "fix_options": [],
            },
        }

    monkeypatch.setattr(agent, "investigate_cell", _incomplete_investigate)
    resp = client.post("/investigate/4220?replay=false")
    assert resp.status_code == 200
    assert '"status": "investigation_incomplete"' in resp.text
    assert '"evidence_validated": false' in resp.text


def test_real_replay_false_and_malformed_trace_endpoints(tmp_path, monkeypatch):
    """Test real /investigate?replay=false (with isolated log), plus 404/409 handling on missing and malformed trace JSON."""
    monkeypatch.setattr(config, "CALLS_LOG_PATH", tmp_path / "calls.jsonl")

    # End-to-end real offline emulator SSE run for top priority cell 4220
    live_resp = client.post("/investigate/4220?replay=false")
    assert live_resp.status_code == 200
    body = live_resp.text
    assert "event: evidence" in body
    assert "event: tool_result" in body
    assert "event: critic" in body
    assert "event: work_card" in body
    assert '"status": "investigation_complete"' in body
    assert '"evidence_validated": true' in body

    # Missing trace & corrupt malformed trace JSON
    bad_dir = tmp_path / "bad_traces"
    bad_dir.mkdir()
    (bad_dir / "4220.json").write_text("{corrupt-json", encoding="utf-8")
    monkeypatch.setattr(config, "TRACES_DIR", bad_dir)

    assert client.get("/traces/4220").status_code == 409
    assert client.post("/investigate/4220?replay=true").status_code == 409
    assert client.get("/traces/999999").status_code == 404
    assert client.post("/investigate/999999?replay=true").status_code == 404


def test_eval_reports_and_traces_consistency():
    """Verify regenerated eval/metrics_report.json & baseline_comparison.json align with 25 traces and active dataset."""
    import json
    import build_table

    active_ver = build_table.read_dataset_version(config.CELLS_PARQUET_PATH)
    metrics_report = json.loads((config.BASE_DIR / "eval" / "metrics_report.json").read_text(encoding="utf-8"))
    comp_report = json.loads((config.BASE_DIR / "eval" / "baseline_comparison.json").read_text(encoding="utf-8"))

    assert metrics_report["dataset_version"] == active_ver
    assert metrics_report["data_mode"] == "observed"
    assert metrics_report["dataset_size"] == 11312
    assert metrics_report["provenance_summary"]["landsat_scene_count"] == 16
    assert metrics_report["provenance_summary"]["quality_validation"]["status"] == "passed"

    bm = metrics_report["baseline_model"]
    assert round(bm["random_cv_r2"], 4) == 0.736
    assert round(bm["contiguous_spatial_cv_r2"], 4) == 0.3857
    assert round(bm["checkerboard_spatial_cv_r2"], 4) == 0.7014
    assert round(bm["residual_morans_i"], 4) == 0.6319

    ap = metrics_report["agent_performance"]
    assert ap["total_cells_investigated"] == 25
    assert ap["skipped_stale_traces"] == 0
    assert ap["timeline_vs_work_card_mismatches"] == []
    assert (
        ap["total_hypotheses_proposed"]
        == ap["total_hypotheses_supported"] + ap["total_hypotheses_rejected"] + ap["total_hypotheses_not_testable"]
    )
    assert ap["total_hypotheses_supported"] == 18
    assert ap["total_hypotheses_rejected"] == 12
    assert ap["total_hypotheses_not_testable"] == 17
    assert ap["total_hypotheses_proposed"] == 47

    assert comp_report["dataset_version"] == active_ver
    if not comp_report["live_api_evaluated"]:
        assert comp_report["comparison_status"] == "not_evaluated_live_api"

