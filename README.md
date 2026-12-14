# Hotspot Detective | Observational Urban Heat Island Diagnostic System

> **Observational Urban Heat Island Diagnostics for the Jaipur Bounding-Box Study Area**  
> Combines Microsoft Planetary Computer Earth observation data (`landsat-c2-l2`, ESA WorldCover 2021, Copernicus GLO-30 DEM) and WorldPop India 2020 population grids with leak-free Ridge baseline modeling, Monte Carlo matched-cell permutation & `1 km` spatial-cluster sensitivity tests, code-verified citation receipts, automatic OpenStreetMap locality resolution, and Meta Model API integration (`muse-spark-1.3` & `muse-wonder-1.0` when configured, with explicit `offline_emulator` / `simulated_fallback` handling).

[![Python 3.11](https://img.shields.io/badge/Python-3.11-blue.svg)](https://www.python.org/)
[![Next.js 14](https://img.shields.io/badge/Frontend-Next.js%2014%20(React%2018)-black.svg)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI%20SSE-009688.svg)](https://fastapi.tiangolo.com/)
[![Verification](https://img.shields.io/badge/Checks-pytest%20%2B%20node%3Atest%20%2B%20Chrome%20E2E-emerald.svg)](tests/)
[![Setup Guide](https://img.shields.io/badge/Setup-SETUP.md-violet.svg)](SETUP.md)

---

## Quick Links

- **[Setup & Reproduction Guide (`SETUP.md`)](SETUP.md)** — Exact steps to configure optional credentials, run tests, inspect provenance, regenerate traces/evaluation reports, rebuild the Next.js export, and launch FastAPI.
- **[Quantitative Evaluation Report (`eval/metrics_report.json`)](eval/metrics_report.json)** — Random and spatial cross-validation, Moran's I, three-way hypothesis counts (`18` supported, `12` rejected, `17` not testable), balance diagnostics, critic execution modes, and provenance summary.
- **[Architecture & Baseline Comparison Audit (`eval/baseline_comparison.md`)](eval/baseline_comparison.md)** — Explicit distinction between deterministic Python analysis tools, `offline_emulator`, live Meta Model API, and offline zero-shot prompt placeholder (`comparison_status: not_evaluated_live_api`).
- **[Production Data Provenance (`data/provenance_report.json`)](data/provenance_report.json)** — Scene IDs, UTC acquisition timestamps, CRS transformations, quality thresholds, missingness (`0.0%`), and deterministic hash `dataset_version`.

---

## 1. What Hotspot Detective Currently Does (`observed-fbb88d2a93b3`)

Hotspot Detective is an **observational spatial heat diagnostic dashboard and reproducible analytical workflow** covering a `300 m` grid over Jaipur, Rajasthan—engineered with **no hardcoded temperatures, baselines, hotspot ranks, or static locality mappings**:

1. **Ingests real satellite and supporting geospatial rasters** ([`build_table.py`](build_table.py)) into `cells.parquet` (`dataset_version: observed-fbb88d2a93b3`, `11,312` cells, `data_mode: observed`) without silent synthetic fallbacks.
2. **Fits a leak-free Ridge baseline model** ([`tools.py`](tools.py)) to compute expected surface temperature and separate **Ridge model residual** from **study-area median excess**.
3. **Prioritizes the top 25 grid cells dynamically** by population-weighted excess heat (`priority_score = max(0, excess_over_median_c) * pop`).
4. **Resolves Jaipur locality names automatically from cell coordinates** ([`locality_resolver.py`](locality_resolver.py)) using OpenStreetMap boundary polygon matching (`Overpass API`) and `OpenStreetMap / Komoot Photon (reverse)` (or optional self-hosted `LOCALITY_GEOCODER_URL`), cached cleanly in `data/locality_cache.json` without static cell-ID overrides.
5. **Evaluates matched-cell observational hypotheses** using `1,000`-iteration Monte Carlo permutation tests, `1 km` spatial-cluster sensitivity checks, and standardized mean difference (`SMD`) confounder balance prerequisites.
6. **Enforces code-checked evidence citations** (`WorkCard`) classifying proposed tests into `supported`, `rejected`, or `not_testable`.
7. **Serves a FastAPI + static Next.js 14 dashboard** ([`server.py`](server.py), [`frontend/`](frontend/)) featuring:
   - **Web Mercator Jaipur Map ([`MapPane.tsx`](frontend/components/MapPane.tsx)):** Subtle light-grey **Esri World Light Gray Base + Reference** basemap (`Basemap: Esri, HERE, Garmin, © OpenStreetMap contributors`) aligned pixel-for-pixel in `EPSG:3857` with all `11,312` unblurred `300 m` grid cells, **Landscape City Focus** default framing (`~2.0×` on wide desktop), **`Fit full study area`** (`1.0×`), `Zoom to selected hotspot cell` (`7.5×`), cursor-anchored wheel zoom, drag pan, dynamic metric scale bar, refined multi-stop color ramps across **Extra heat**, **Est. population**, and **Tree cover**, circular numbered markers (`1–25`), active `#B54708` highlight + `300 m` cell footprint outline, and locality hover tooltips.
   - **6-Section Investigation Details ([`DetailPane.tsx`](frontend/components/DetailPane.tsx)):** Full-width vertically stacked sections (**Hotspot Overview**, **Supported Associations**, **Cell Profile**, **Hypothesis Results**, **Candidate Interventions**, and **Muse Wonder Review**) using honest WorldCover/WorldPop terminology (`Built-up cover`, `Grassland cover`, `Bare or sparsely vegetated ground`, `Est. population` / `Estimated population (WorldPop 2020)`).

> **Current Implementation Boundaries:** Continuous monitoring is **not implemented** (listed below solely as a potential future enhancement). Explicit WorldCover `shrubland` (class `20`), `cropland` (class `40`), soil moisture, and road traffic variables are likewise **not currently implemented** in `cells.parquet`.

---

## 2. Observational Study Period & Geospatial Data Sources

| Data Layer | Product / Collection | Scene / Asset Scope | Acquisition / Reference Period | Spatial Resolution & Aggregation to `300 m` (`EPSG:32643`) | Temporal Relationship |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Land Surface Temperature & NDVI** | USGS/NASA `landsat-c2-l2` (Landsat 8 & 9 via Planetary Computer STAC) | **16 scenes** (`<= 10%` cloud cover) | Queried `2026-04-01/2026-06-15`; acquired **`2026-04-06T05:25:25Z`** to **`2026-06-09T05:24:54Z`** (daytime ~10:30 AM local solar time) | `30 m` native `lwir11`, `red`, `nir08` + `QA_PIXEL` bits `0–5` masked; scaled via USGS C2 L2 factors; zonal cell median LST & mean NDVI (min 20% valid pixels) | Contemporaneous target thermal window (pre-monsoon dry season) |
| **Land Cover Fractions & Water Distance** | ESA WorldCover 10 m v2.0.0 (`esa-worldcover`) | `N27E075`, `N24E075` tiles | **2021 annual composite** (STAC acquisition datetime `null`; catalog release `2023-04-06`) | Nearest-neighbor warped to `10 m` UTM sub-grid; exact cell class proportions (`Built-up cover`, `Tree canopy`, `Grassland cover`, `Bare or sparsely vegetated ground`, `Surface water`) + Euclidean distance (`dist_water_m`) to `74,832` class-`80` water pixels | **Historical supporting layer** (not 2026) |
| **Terrain Elevation** | Copernicus GLO-30 DEM (`cop-dem-glo-30`) | `N27_00_E075_00`, `N26_00_E075_00` | Static DSM (STAC publication `2021-04-22`) | Bilinearly reprojected to `30 m` UTM sub-grid; zonal cell mean (`elev_m`) | **Historical static DSM** (not 2026) |
| **Population Exposure** | WorldPop India 1 km (`ind_pd_2020_1km.tif`, `Global_2000_2020_1km`) | `ind_pd_2020_1km.tif` (non-`UNadj` density product) | **2020** reference year | Windowed bilinear reprojection (`persons/km²`) multiplied by cell area (`0.0900 km²`) for `Estimated population (WorldPop 2020)` | **Historical supporting layer** (not 2026) |
| **Locality Labels** | OpenStreetMap boundaries (`Overpass API`) & `Komoot Photon (reverse)` | Top 25 priority cell coordinates (`data/locality_cache.json`) | Live coordinate resolution + 30-day coordinate/version cache | Point-in-polygon boundary verification (`boundary_verified`, `high`) or strict locality reverse lookup (`provider_reported`, `medium` / `approximate`, `low`); `20` resolved, `5` unresolved (`Cell #<id>`) | **Geographic reference layer** (no static cell-ID hardcoding) |

- **Dataset Integrity (`observed-fbb88d2a93b3`):** `11,312` cells generated, `11,312` exported (`100.0%` retention, `0` duplicate `cell_id`s, `0.0%` missing across all `15` schema columns).
- **Production vs. Demo Isolation:** Production runs (`build_table.py`) fail fast via `PipelineDataError` rather than synthesizing missing satellite values or substituting another date range. Demo fixtures run only under explicit isolated paths (`data/demo_cells.parquet`, `data/demo_provenance_report.json`).
- **Archived Hackathon Artifacts:** Original hackathon files remain preserved under `data/archive_hackathon_cells.parquet`, `data/archive_hackathon_traces/`, and `data/archive_hackathon_calls.jsonl`; legacy calibration scripts (`scripts/fix_cells_dataset.py`, `scripts/calibrate_ranking_and_dataset.py`) are excluded from production, and [`jaipur_gazetteer.json`](frontend/utils/jaipur_gazetteer.json) is excluded from active frontend resolution.

---

## 3. Spatial Grid, Study Area & Feature Definitions

- **Grid & Study Area:** Regular `300 m × 300 m` grid projected in UTM Zone 43N (`EPSG:32643`) spanning **`config.BBOX_WGS84 = [75.65, 26.75, 75.95, 27.05]`**. This is the **Jaipur Bounding-Box Study Area**, **not** the official Jaipur Municipal Corporation boundary. It encompasses denser urban/populated cells (`pop >= 300`: `3,757` cells, median LST `44.68°C`) alongside peri-urban/agricultural and arid peripheral cells (`pop < 300`: `7,555` cells, median LST `46.49°C`; overall study-area median LST `45.60°C`, mean `45.75°C`).
- **Model & Matching Features (`8` predictors):**
  - Actionable land-cover / spectral factors: `built_frac` (*Built-up cover*), `tree_frac` (*Tree canopy*), `bare_frac` (*Bare or sparsely vegetated ground*), `grass_frac` (*Grassland cover*), `water_frac` (*Surface water*), `ndvi` (*Vegetation health*).
  - Fixed exogenous geographic controls: `elev_m`, `dist_water_m` (used for baseline fitting and matching covariates, excluded from municipal intervention recommendations).
- **Omitted Environmental Factors:** Because only `5` WorldCover classes (`10, 30, 50, 60, 80`) are explicit columns in `cells.parquet`, the remaining area fraction (`unmodeled_wc_frac`, mean `0.3386`, max `1.00`, predominantly dry pre-monsoon `cropland` class `40` and `shrubland` class `20`) correlates positively with Apr–Jun LST (`r = +0.3495`). In a compositional regression where omitted dry fallow ground is hotter than denser urban fabric, the 8-feature standardized Ridge coefficient on `built_frac` is negative (`-1.6386`). Explicit class-`20`/`40` splits, soil moisture, and traffic data are **not currently implemented**.

---

## 4. Statistical Baseline & Spatial Validation Results

`tools.fit_model()` wraps `StandardScaler()` + `RidgeCV` inside a Scikit-Learn `Pipeline` so preprocessing and alpha selection stay strictly inside training folds. Two excess-heat metrics are computed and kept strictly separated across backend schemas and the frontend:
- **Ridge Model Residual (`residual_excess_lst_c`):** `observed_lst_c - baseline_lst_c`
- **Study-Area Median Excess (`excess_over_median_c`):** `observed_lst_c - 45.60°C` (never substituted for Ridge residual on `WorkCard` or priority rankings).

Verified metrics from [`eval/metrics_report.json`](eval/metrics_report.json) on `observed-fbb88d2a93b3` (`11,312` cells):

| Evaluation Split | CV R² | Fold-Level R² Range | CV MAE (°C) | Interpretation |
| :--- | :---: | :--- | :---: | :--- |
| **Random 5-fold CV** | `0.7360` | `0.7053 – 0.7656` (`[0.7449, 0.7529, 0.7053, 0.7656, 0.7111]`) | `1.061` | Optimistic because neighboring grid cells share spatial trends |
| **Checkerboard Spatial CV** | `0.7014` | `0.6522 – 0.7786` (`[0.7786, 0.6522, 0.6975, 0.6871, 0.6917]`) | `1.087` | Local spatial holdout closely matches random CV at block scale |
| **Contiguous Spatial CV** (5-region GroupKFold) | **`0.3857`** | `0.0762 – 0.7816` (`[0.0762, 0.7816, 0.4228, 0.4303, 0.2176]`) | **`1.272`** | **Generalization gap = `0.3503` R²**: cross-region geographic generalization is substantially weaker than random CV suggests |
| **Residual Spatial Autocorrelation (Moran's I)** | **`0.6319`** | — | — | Significant spatial clustering remains in model residuals |

In `estimate_effect()`, point estimates and uncertainty intervals share a consistent `StandardScaler + Ridge` formulation (`spatial_block_bootstrap`), describing **observational partial associations**, not causal forecasts.

---

## 5. Matching, Three-Way Outcomes & Code-Verified Evidence

For each priority cell, counterfactual twin matching selects candidate comparison cells from the opposite feature quantile (`target_q_high=0.80` vs. `target_q_low=0.20`) using covariate propensity/Euclidean calipers (`elev_m`, `dist_water_m`, plus non-tested land covers; spectral `ndvi` is excluded when matching land-cover classes and vice versa) and evaluates:
1. **Prerequisite checks (`not_testable`):** Marks a hypothesis `not_testable` (never counted as scientifically rejected) when the feature is an exogenous topographic control (`elev_m`, `dist_water_m`), matched comparison count `< 8` (`MIN_TWINS_COUNT`), spatial clusters are insufficient, or post-match covariate balance fails (`max |SMD| > 1.0` or `mean |SMD| > 0.50`). Effect and p-values remain `null` (`—` in UI).
2. **Hypothesis test criteria (`supported` vs. `rejected`):** Runs a `1,000`-iteration Monte Carlo permutation test on matched cell differences plus a `1 km` spatial-cluster declustered permutation sensitivity check (`spatial_cluster_p_value`). A hypothesis is `supported` only if matched contrast `>= 1.0°C`, permutation `p < 0.05`, spatial-cluster `p < 0.05`, and balance prerequisites pass; otherwise a cleanly tested hypothesis is `rejected`.
3. **Evidence citation validator:** `tools.validate_work_card()` verifies every cited `call_id`, feature alignment, `cell_id`, and statistical threshold deterministically in Python. Fabricated IDs, mismatched features, or unvalidated cards fail explicitly.

Programmatic counts across all **25 version-matched traces** in `traces/` (`eval/metrics_report.json`):
- **Total hypotheses proposed:** **`47`** across `25` cells (`mean 4.28` timeline steps/cell; `0` timeline vs. work-card mismatches)
  - **Supported:** **`18`** (`38.3%` of all proposed; `60.0%` of the `30` testable hypotheses; associated contrast mean `+2.69°C`, median `+2.35°C`, range `+1.03°C` to `+5.73°C`; code confidence: `10 High`, `8 Medium`)
  - **Rejected (among testable):** **`12`** (`40.0%` of the `30` testable hypotheses: `7` contrast `< 1.0°C` & `p >= 0.05`, `2` contrast `< 1.0°C`, `2` `p >= 0.05`, `1` fails `< 1.0°C` & `1 km` spatial-cluster `p >= 0.05`)
  - **Not testable:** **`17`** (`36.2%` of all proposed: `7` exogenous `dist_water_m` control, `7` `< 8` comparable twins, `3` failed post-match SMD balance prerequisite)
- **Confounder balance across the `30` testable hypotheses:** `12` good (`max |SMD| <= 0.25`), `13` acceptable (`0.25 < max |SMD| <= 0.50`), **`5` marginal (`0.50 < max |SMD| <= 1.00`)**, `0` failed. Marginal matches trigger explicit dashboard warnings.

---

## 6. Agent Execution Modes, Critic Review & Verification Status

| Component | Exact Model ID | Configured Role | Current Workspace Execution Status |
| :--- | :--- | :--- | :--- |
| **Investigator** | `muse-spark-1.3` | Proposes hypotheses, runs deterministic tools, submits cited `WorkCard` | All 25 precomputed traces in `traces/` & `frontend/utils/traces_bundle.json` ran via **`offline_emulator`** (`eval/metrics_report.json` baseline snapshot). OpenAI multi-turn tool-calling formatting passes mocked tests; live API tests pass only when network access and a valid `MODEL_API_KEY` are available (`test_live_meta_api_smoke_text_and_tools` fails with `APIConnectionError` in offline sandboxes). |
| **Critic Audit** | `muse-wonder-1.0` | Reviews supported associations for residual confounding / SMD imbalance (`CRITIC_TOP_CELLS_COUNT = 10`) | Across top 10 precomputed cells: `5 offline_emulator` (`5 Agrees`, `1 Challenges`), `5 skipped` (0 supported causes); ranks `11–25` (`15` cells) `not_run_rank_gt_10_cutoff`. **Not an independent scientific peer reviewer.** |
| **Zero-Shot Baseline** | `eval/baseline_compare.py` | Optional zero-shot prompt comparison | **`comparison_status: not_evaluated_live_api`** (`offline_template_placeholder`). No live external LLM comparison was executed. |

- **Honest Execution & Stream Integrity (`server.py`, `llm.py`, `frontend/`):**
  - `eval/metrics_report.json` summarizes the `620` offline emulator calls from batch trace generation (`0` live API calls, `368,653` estimated offline tokens). Workspace [`logs/calls.jsonl`](logs/calls.jsonl) currently records `712` cumulative entries (`650` `offline_emulator`, `39` `simulated_fallback`, `23` `live_api` calls totaling `85,762` actual API tokens / `$0.1314` recorded cost, and `313,811` estimated offline tokens) without logging full model response payloads.
  - Presence of `MODEL_API_KEY` never triggers `"Live API"` badges until a real API call succeeds; SSE `start` emits `"attempting_live_api"`, and SSE `complete` enforces matching `cell_id`, `dataset_version`, and `evidence_validated == true`.
  - Dataset-version checks reject missing/mismatched saved traces with `HTTP 409`, missing replay traces with `HTTP 404`, and truncated/invalid SSE streams in the UI.
  - Frontend API routing uses `NEXT_PUBLIC_API_URL`, Next local dev `:3000 -> :8000`, or same-origin (`""`) so deployed builds never request a visitor's `127.0.0.1`.
- **Automated Test & Browser Verification Snapshot:**
  - **Backend `pytest`:** `55 passed` across agent, critic, data, locality, geospatial unit/pipeline, FastAPI server, and statistical tests (`1 failed` in offline sandbox: `tests/test_llm.py::test_live_meta_api_smoke_text_and_tools` due to `openai.APIConnectionError`).
  - **Frontend unit/integrity tests ([`integrity.test.mjs`](frontend/tests/integrity.test.mjs)):** `16 passed, 0 failed` (layer ramps, excess arithmetic, missingness, stream validation, execution labels, locality display, Web Mercator tile alignment, and Landscape City Focus responsiveness).
  - **Production static build & Chrome E2E:** `next build` exports [`frontend/out/`](frontend/out/) cleanly, and isolated headless Chrome checks verified `MapPane` (`15/15` Esri base + reference tiles, `2.0×` Landscape City Focus `~79.4%` width fill, `Fit full study area` `1.0×` reset, `7.5×` focus separation, drag pan, tooltips, layer switching) and the 6-section `DetailPane` layout across `1440×980`, `1280×800`, and `1024×768` (`0` console errors, `0` exceptions).

---

## 7. Security, Current Limitations & Future Work

- **API Key Hygiene:** `MODEL_API_KEY` is read strictly server-side from environment / `.env` ([`.gitignore`](.gitignore) excludes `.env`) and redacted in logs (`llm.sanitize_error_message`). Never exposed in `frontend/` or HTTP JSON.
- **Known Scientific & Technical Limitations:**
  1. **Daytime Skin LST vs. Air Temperature:** `landsat-c2-l2` captures ~10:30 AM skin LST (`30.99°C–53.50°C`, median `45.60°C`), not nighttime or 2 m ambient heat index.
  2. **Historical Supporting Layers & Omitted Classes:** WorldCover (`2021`), WorldPop (`2020`), and Copernicus DEM are not 2026 observations; omitted classes `20`/`40` (`unmodeled_wc_frac`), soil moisture, and traffic remain unmeasured confounders.
  3. **Weak Contiguous Spatial Generalization:** Contiguous spatial CV (`R² = 0.3857`) is lower than random CV (`0.7360`), and high residual Moran's I (`0.6319`) shows unmodeled spatial structure.
  4. **Associational Inference Only:** Permutation tests, spatial sensitivity checks, and spatial-block bootstrap CIs quantify exploratory observational associations, not proven intervention cooling forecasts. Five of `30` tested hypotheses have `marginal` SMD balance (`0.50–1.00`).
  5. **Bounding-Box Study Area & Locality Coverage:** Statistics summarize `BBOX_WGS84`, not official Jaipur municipal boundaries. Of the top 25 priority cells, `20` resolve via `OpenStreetMap / Komoot Photon (reverse)` (`medium` confidence, not polygon-confirmed `boundary_verified`) while `5` remain `unresolved` (`Cell #<id>`) rather than inventing neighborhood names.
  6. **Basemap Availability Offline:** When served without outbound access to `services.arcgisonline.com`, `MapPane` falls back to its neutral light-grey canvas with an explicit offline basemap notice while keeping all `11,312` observed cells interactive.
- **Potential Future Enhancements (Not Implemented):**
  - Automated continuous/scheduled satellite monitoring for new thermal acquisitions.
  - Extracting explicit WorldCover shrubland (`20`) and cropland (`40`) fractions plus soil moisture and traffic covariates into `cells.parquet`.
  - Live evaluation runs comparing `muse-spark-1.3` zero-shot vs. tool-grounded workflows against a live Meta Model API endpoint.
