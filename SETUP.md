# Setup, Reproduction & Verification Guide

> Reproducible instructions to configure, verify, rebuild, and launch **Hotspot Detective** (`dataset_version: observed-fbb88d2a93b3`).

---

## 1. Prerequisites

- **Python:** `3.11+`
- **Node.js:** `v18+` (for frontend Node integrity tests and `npm run build`; FastAPI serves the compiled `frontend/out/` directly)
- **OS:** Windows PowerShell, macOS, or Linux

```powershell
# Clone repository
git clone https://github.com/riddhi2778/hotspot-detective.git
cd hotspot-detective

# Create and activate virtual environment (Windows PowerShell)
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Linux / macOS:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

## 2. Optional Meta Model API Credentials (Live API vs. Offline Emulator)

Copy [`.env.example`](.env.example) to `.env` if you wish to run live calls against `muse-spark-1.3` and `muse-wonder-1.0`:

```powershell
Copy-Item .env.example .env
# MODEL_API_KEY=your_actual_meta_api_key_here
```

- **Default (No `MODEL_API_KEY`):** All agent runs and critic checks run in **`offline_emulator`** mode (`is_live_api: false`, `actual_api_tokens: 0`, `cost_usd: 0.0`). In the current validation workspace, live Meta API calls have **not** been executed due to missing credentials.
- **With `MODEL_API_KEY`:** Real responses record `execution_mode: "live_api"` and API token counts in `logs/calls.jsonl`; failed calls fall back to `simulated_fallback` with sanitized `fallback_reason`. `.env` is ignored by [`.gitignore`](.gitignore) and never served to clients.

---

## 3. Satellite Pipeline & Dataset Provenance Verification

Production `cells.parquet` (`11,312` observed `300 m` UTM Zone 43N cells over Jaipur bounding box `[75.65, 26.75, 75.95, 27.05]`, `dataset_version: observed-fbb88d2a93b3`) was built from `16` cloud-screened Landsat 8/9 C2 L2 scenes (`2026-04-06` to `2026-06-09` UTC) plus historical ESA WorldCover (`2021`), Copernicus GLO-30 DEM, and WorldPop (`2020`, `ind_pd_2020_1km.tif`).

```powershell
# Re-run production satellite retrieval (requires internet access to Planetary Computer & WorldPop)
.venv\Scripts\python.exe build_table.py

# Or test isolated demo pipeline without modifying production cells.parquet
.venv\Scripts\python.exe -c "from build_table import run_pipeline; run_pipeline(mode='demo', skip_plot=True)"
```

Verify active dataset version and provenance integrity:
```powershell
.venv\Scripts\python.exe -c "from build_table import read_dataset_version; import config; print(read_dataset_version(config.CELLS_PARQUET_PATH))"
```
- Archived hackathon submission datasets/traces remain untouched under `data/archive_hackathon_*`.
- Legacy calibration scripts (`scripts/fix_cells_dataset.py`, `scripts/calibrate_ranking_and_dataset.py`) are excluded from production.

---

## 4. Reproducing Versioned Traces & Frontend Bundle

Regenerating `traces/*.json` and `frontend/utils/traces_bundle.json` (run only after dataset changes or trace schema updates):

```powershell
.venv\Scripts\python.exe scripts/precompute_traces.py
```

Rebuilding the frontend Node bundle and static Next.js export (`frontend/out/`):

```powershell
cd frontend
npm install
node --test tests/integrity.test.mjs
npm run build
cd ..
```

- **Frontend API Routing (`frontend/utils/metrics.ts -> resolveApiBaseUrl`):**
  - Uses `NEXT_PUBLIC_API_URL` if set.
  - During `next dev` (`localhost:3000` / `127.0.0.1:3000`), automatically targets `:8000`.
  - When served by FastAPI at `:8000` or deployed behind a public host, uses **same-origin relative URLs (`""`)** so visitors never request their own `127.0.0.1`.

---

## 5. Regenerating Quantitative & Comparison Evaluation Reports

```powershell
.venv\Scripts\python.exe eval/metrics.py
.venv\Scripts\python.exe eval/baseline_compare.py
```

Current outputs saved under `eval/`:
- [`eval/metrics_report.json`](eval/metrics_report.json): Random 5-fold CV (`R² = 0.7360`, `MAE = 1.061°C`), Contiguous Spatial CV (`R² = 0.3857`, `MAE = 1.272°C`), Checkerboard Spatial CV (`R² = 0.7014`, `MAE = 1.087°C`), residual Moran's I (`0.6319`), three-way outcomes (`18` supported, `12` rejected, `17` not testable = `47` total), critic execution modes (`5 offline_emulator`, `5 skipped`, `15 not_run_rank_gt_10_cutoff`), and telemetry summary.
- [`eval/baseline_comparison.md`](eval/baseline_comparison.md) & [`eval/baseline_comparison.json`](eval/baseline_comparison.json): Separates deterministic Python tools, `offline_emulator`, and real Meta API, explicitly recording `comparison_status: "not_evaluated_live_api"` when `MODEL_API_KEY` is absent.

---

## 6. Running All Automated Tests

```powershell
# Backend unit, pipeline, statistical, server, and built-export consistency tests
.venv\Scripts\python.exe -m pytest tests -v

# Frontend pure-logic, API URL, SSE stream validator, and terminology checks
cd frontend
node --test tests/integrity.test.mjs
cd ..
```

- Note: `tests/test_llm.py::test_live_meta_api_smoke_text_and_tools` skips cleanly (`SKIPPED`) when `MODEL_API_KEY` is unset.

---

## 7. Launching the Application

Start the unified FastAPI server (serves both API endpoints and pre-built Next.js dashboard from `frontend/out/`):

```powershell
.venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8000
```

Then open **`http://127.0.0.1:8000/`**.

Key endpoints to verify:
- `GET /metadata` — active `dataset_version`, `data_mode`, study-area median LST, baseline CV metrics, API key status (`has_live_api_key`)
- `GET /cells/top?count=25` — top 25 prioritized cells (`priority_score`, `residual_excess_lst_c`, `excess_over_median_c`)
- `GET /cells/grid` — compact array of all `11,312` observed study-area cells for the heat/population/tree map canvas
- `GET /calls?limit=40` — separates `live_api_calls`, `offline_emulator_calls`, `simulated_fallback_calls`, `actual_api_tokens`, `estimated_offline_tokens`, and `live_cost_usd`
- `GET /traces/{cell_id}` — returns saved replay trace (`404` if missing, `409` on `dataset_version` mismatch)
- `POST /investigate/{cell_id}?replay=true|false` — SSE stream (`replay=true` enforces version match / `404` if absent; `replay=false` runs agent + critic and stamps `status` as `investigation_complete` only when `evidence_validated` is true)
