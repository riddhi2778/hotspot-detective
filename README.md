# 🔍 Hotspot Detective | Urban Heat Island Diagnostic System
> **Autonomous Causal Heat Island Diagnostics for Jaipur, Rajasthan, India**  
> Powered by Meta Model API (`muse-spark-1.3` & `muse-wonder-1.0`), Planetary Computer Earth Observation, and Counterfactual Permutation Testing.

[![Python 3.11](https://img.shields.io/badge/Python-3.11-blue.svg)](https://www.python.org/)
[![Next.js 14](https://img.shields.io/badge/Frontend-Next.js%2014%20(React%2018)-black.svg)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI%20SSE-009688.svg)](https://fastapi.tiangolo.com/)
[![Tests](https://img.shields.io/badge/Tests-19%20Passed-emerald.svg)](tests/)
[![Setup Guide](https://img.shields.io/badge/Setup-SETUP.md-violet.svg)](SETUP.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## 📖 Quick Links
- 🚀 **[Setup & Reproduction Guide (`SETUP.md`)](SETUP.md)** — Step-by-step 2-minute local setup instructions for judges.
- 🔬 **[Side-by-Side Zero-Shot Comparison (`eval/baseline_comparison.md`)](eval/baseline_comparison.md)** — Benchmark showing why ungrounded LLMs fail and how our agent eliminates hallucinations.
- 📊 **[Quantitative Evaluation Report (`eval/metrics_report.json`)](eval/metrics_report.json)** — Full statistical validation metrics across all 11,312 cells in Jaipur.

---

## 🌟 What We Built

Extreme urban heat is an escalating global crisis. Traditional urban heat island (UHI) tools produce passive, color-coded heatmaps that show **where** it is hot, but cannot explain **why** a specific neighbourhood overheats or **which** municipal policy will actually cool it.

**Hotspot Detective** transforms urban heat analysis from passive mapping into **autonomous, falsifiable scientific diagnostics**:
1. **Earth Observation Ingestion:** Divides Jaipur into **11,312 regular 300m grid cells** (UTM Zone 43N / EPSG:32643) combining Landsat 8/9 thermal infrared LST & NDVI, ESA WorldCover 10m fractions, Copernicus GLO-30 DEM elevation, and WorldPop India population counts.
2. **Predictive Baseline Modeling:** Fits a cross-validated Ridge regression model ($R^2 = 0.9697$, $\text{MAE} = 0.360^\circ\text{C}$) to isolate **man-made excess heat** from natural topography and geography.
3. **Civic Prioritization:** Ranks neighbourhoods by human vulnerability: $\text{Priority} = \text{Excess Heat} \times \text{Population}$.
4. **Autonomous Agent Loop (`muse-spark-1.3`):** An investigative LangGraph agent formulates candidate hypotheses and calls deterministic Python tools to run **Counterfactual Twin Matching** (1,000 Monte Carlo permutations). Hypotheses that fail significance ($p \ge 0.05$) or show negligible cooling ($< 0.20^\circ\text{C}$) are **falsified and struck through**.
5. **Peer-Review Critic (`muse-wonder-1.0`):** An independent second-opinion reasoning model critiques finished work cards, challenging weak assumptions without silencing the investigator.
6. **Fullstack Dashboard:** A responsive 3-panel UI built in Next.js 14 and served natively by FastAPI with Server-Sent Events (SSE) streaming, a spatial mini-map, and live token/cost telemetry.

---

## 🤖 Meta Models Specification Matrix

Hotspot Detective uses two distinct Meta models, each assigned to a specialized role in the investigative workflow:

| Model Name | Exact Model ID | Where It Runs | Role in Workflow | Configuration & Parameters |
| :--- | :--- | :--- | :--- | :--- |
| **Meta Muse Spark 1.3** | `muse-spark-1.3` | **Meta Model API** (`https://api.meta.ai/v1`) | **Primary Investigator (Agent Loop):** Ingests satellite clues, formulates causal hypotheses, selects Python tools (`test_hypothesis`, `find_twins`), interprets permutation results, and compiles validated work cards. | `temperature: 0.2`<br/>`tool_choice: auto`<br/>Native tool calling enabled. |
| **Meta Muse Wonder 1.0** | `muse-wonder-1.0` | **Meta Model API** (`https://api.meta.ai/v1`) | **Second-Opinion Critic:** Acts as an independent peer reviewer on finished work cards. Issues `Agrees` or `Challenges` verdicts with scientific rationale to challenge confounding variables. | `temperature: 0.1`<br/>Structured JSON output mode. |

---

## 📊 Where to Find the Audit Logs (`logs/calls.jsonl`)

Every single call to the Meta Model API is recorded atomically with an audit trail:
- **File Location:** [`logs/calls.jsonl`](logs/calls.jsonl)
- **Security Guarantee:** The API key is **never** logged or saved in this file.

### How Judges Can Inspect the Logs:
Run from the repository root:
```powershell
# On Windows PowerShell:
Get-Content logs/calls.jsonl -Tail 10

# On Linux / macOS:
tail -n 10 logs/calls.jsonl
```

### Log Record Structure:
Each JSON line in `logs/calls.jsonl` contains:
```json
{
  "timestamp": "2026-11-04T12:26:35.120Z",
  "model": "muse-spark-1.3",
  "role": "agent_loop",
  "input_tokens": 552,
  "output_tokens": 128,
  "total_tokens": 680,
  "latency_ms": 124.5,
  "tool_names": ["test_hypothesis"],
  "cost_usd": 0.000468,
  "cell_id": 6446
}
```

### Live UI Log Verification:
The Right Panel on the dashboard (`http://127.0.0.1:8000/`) polls `/calls?limit=25` every 3 seconds to display these exact log records live on screen, including model pill (`muse-spark-1.3` in purple, `muse-wonder-1.0` in pink), latency in milliseconds, tokens, and invoked tool names.

---

## 🗺️ How It Works: End-to-End User Flow

The complete flow from user selection to verified output occurs in the following chronological order:

```mermaid
flowchart TD
    U["1. User Interaction<br/>User opens dashboard & selects Priority Hotspot (e.g. Cell #3412)"] --> S["2. Satellite Evidence Retrieval<br/>FastAPI extracts 300m zonal statistics (Landsat LST, WorldCover, Copernicus)"]
    S --> B["3. Baseline Computation<br/>RidgeCV calculates expected heat (48.37°C) vs observed (49.54°C) = +1.17°C excess"]
    B --> A["4. Autonomous Agent Loop (muse-spark-1.3)<br/>Formulates hypothesis: 'High dist_water_m causes heat' and triggers tool call"]
    A --> T["5. Counterfactual Twin Permutation Test<br/>tools.py matches 25 twin cells in Jaipur; runs 1,000 Monte Carlo permutations"]
    T --> F["6. Falsification Decision<br/>p = 0.8711 (>= 0.05) -> Code REJECTS guess; crosses out ~~dist_water_m~~ with receipt tag"]
    F --> C["7. Peer-Review Critic (muse-wonder-1.0)<br/>Reviews surviving causes; issues Agrees / Challenges verdict"]
    C --> D["8. Interactive Output Delivery<br/>Live SSE stream renders timeline, strikethroughs, work card, and telemetry"]
```

1. **User Interaction:** The user opens the dashboard and selects a hotspot cell from the ranked list (e.g. **#1 Cell 6446** or **#2 Cell 3412**).
2. **Evidence Ingestion:** The system pulls the cell's satellite profile (surface temperature, building density, tree fraction, bare ground, elevation, distance to water).
3. **Baseline Comparison:** The statistical baseline model calculates whether the cell is hotter than expected based on its geography ($+1.17^\circ\text{C}$ excess).
4. **Agent Hypothesis:** `muse-spark-1.3` analyzes the profile and proposes a hypothesis (e.g. testing whether proximity to water or tree cover explains the excess heat).
5. **Twin Experiment:** The Python tool searches all 11,312 cells in Jaipur to match 25 "twins" with balanced confounding variables (same building fraction and elevation).
6. **Permutation Test:** A 1,000-trial Monte Carlo permutation test calculates empirical significance ($p$-value) and cooling delta. If $p \ge 0.05$ or effect $< 0.20^\circ\text{C}$, the hypothesis is **rejected with a strikethrough**.
7. **Critic Review:** `muse-wonder-1.0` evaluates the surviving causes, flagging potential confounders with a `Challenges` badge.
8. **Final Work Card:** Renders verified causes with code-assigned confidence (`High` or `Medium`), deterministic receipt tags (`call_id`), and concrete municipal policy interventions (e.g., native Khejri shade corridors, SRI > 78 cool roofs).

---

## 🏛️ System Implementation & Architecture

### Core Components & Communication:
- **Frontend Client (`frontend/`):** Built with **Next.js 14**, React 18, TypeScript, and Tailwind CSS. Features dark-mode UI, a 2D HTML5 canvas spatial footprint map, interactive timeline with strikethroughs, and real-time telemetry counters.
- **Backend API & Proxy (`server.py`):** An asynchronous **FastAPI** server that manages:
  - `GET /cells/top`: Serves top 25 priority hotspots.
  - `GET /investigate/{cell_id}`: Real-time **Server-Sent Events (SSE)** streaming live agent reasoning and tool executions.
  - `GET /traces/{cell_id}`: Serves precomputed replay traces for offline exploration.
  - `GET /calls`: Exposes the telemetry audit log (`logs/calls.jsonl`) to the frontend.
  - `GET /`: Natively serves the pre-compiled Next.js static export from `frontend/out/`.
- **Hosting & Deployment:** 
  - The application is optimized for local evaluation on standard laptops (requiring $\le$ 4 GB RAM).
  - FastAPI serves the pre-compiled static Next.js export directly, eliminating the need to run a background Node.js process.
  - The architecture is deployable to cloud platforms (e.g., Railway, Render, or Docker container) via `uvicorn server:app --host 0.0.0.0 --port 8000`.

---

## 🔐 API Key Security Protocol

- **Server-Side Only:** The `MODEL_API_KEY` is loaded strictly by Python in `config.py` and `llm.py` via `os.environ`.
- **Zero Client Leakage:** The frontend makes requests only to FastAPI endpoints (`/investigate`, `/calls`). The API key is never bundled into client-side JavaScript or sent over HTTP to the browser.
- **Repository Safety:** The `.env` file is permanently ignored in [`.gitignore`](.gitignore). A sanitized template [`.env.example`](.env.example) is provided for configuration.

---

## 📦 Third-Party & Pre-Existing Dependencies

To allow judges to separate our event work from pre-existing open-source libraries and public data services:

| Layer | Component / Library | Source / Attribution | Role in Project |
| :--- | :--- | :--- | :--- |
| **Satellite Data** | USGS / NASA Landsat 8/9 Collection 2 | Microsoft Planetary Computer STAC | Thermal infrared Land Surface Temperature (LST) and NDVI. |
| **Land Cover Data** | ESA WorldCover 10m (2020/2021) | European Space Agency (ESA) | 10m land cover classification (trees, built-up, bare soil, grass, water). |
| **Terrain Elevation** | Copernicus GLO-30 DEM | European Space Agency / Copernicus | Digital elevation model (30m resolution). |
| **Population Data** | WorldPop India (2020, 1km) | University of Southampton / WorldPop | Spatial population distribution GeoTIFF (`data/ind_pd_2020_1km.tif`). |
| **AI Models** | `muse-spark-1.3`, `muse-wonder-1.0` | Meta Model API (`https://api.meta.ai/v1`) | Investigator agent and second-opinion critic models. |
| **Core Libraries** | FastAPI, Scikit-Learn, Rasterio, GeoPandas | Python Open Source Community | Raster I/O, RidgeCV baseline, and async web server. |
| **Frontend Stack** | Next.js 14, React 18, Tailwind CSS, Lucide | Open Source | UI dashboard, canvas rendering, and streaming client. |

*All agent state graphs, counterfactual twin matching algorithms, Monte Carlo permutation tests, automated evidence citation validators, telemetry logging pipelines, and fullstack UI components were custom-built for Hotspot Detective.*

---

## ⚖️ Honest Scope & Limitations

In remote sensing science and agentic system evaluation, documenting physical boundaries is essential for sound civic governance:

1. **Land Surface Temperature (LST) vs. Ambient Air Temperature:**
   - Landsat thermal sensors measure **surface skin temperature** (how hot pavement, roofs, or bare soil get under solar irradiance).
   - This correlates with urban heat islands, but is distinct from **2-meter ambient air temperature** experienced by pedestrians.
2. **Spatial Resolution (300m Regular Grid):**
   - A 300m grid cell is optimal for neighborhood-level civic action (e.g. identifying a 5-block sector needing cool roofs or canopy corridors).
   - It cannot resolve micro-scale features like individual private backyards or building air-conditioner exhaust plumes.
3. **Satellite Overpass Time:**
   - Landsat passes over Jaipur at ~10:30 AM local solar time, capturing peak morning solar heating, but does not capture nighttime thermal re-radiation.
4. **Execution Modes (Live API vs. Replay Archive):**
   - **Live Agent Mode:** Fully calls Meta Model API in real time when `MODEL_API_KEY` is present.
   - **Replay Trace Mode:** Precomputed JSON traces (`traces/*.json`) of previous real runs allow judges and evaluators to test all 25 city hotspots offline without requiring network access or API credentials.

---

## 🎬 3-Minute Video Demo Script

| Time | Screen / Visual | Audio Narration Script |
| :--- | :--- | :--- |
| **0:00 - 0:30** | Open `http://127.0.0.1:8000/`. Show dark-mode 3-panel UI and Jaipur canvas map. | *"Urban heat is deadly, but traditional heat maps only show where it is hot, not why. Welcome to Hotspot Detective, an autonomous diagnostic system for Jaipur, India. We divided Jaipur into 11,312 300-meter squares using Landsat 8/9 thermal imagery, ESA WorldCover, and Copernicus elevation models."* |
| **0:30 - 1:00** | Select **#2: Cell 3412** on the left panel. Center panel loads satellite clues. | *"In the left panel, we rank hotspots by human vulnerability: Excess Heat multiplied by Population. Let's inspect Rank #2, Cell 3412. It has an observed surface temperature of 49.54°C—over 1.1°C above baseline—exposing 1,893 residents. Step 1 shows the satellite facts: 15% built-up, only 5% tree canopy, and 8.2 kilometers from water."* |
| **1:00 - 1:45** | Focus on Step 2 in the timeline. Highlight the ~~red strikethrough~~ on `dist_water_m`. | *"Here is the agentic innovation: the agent doesn't guess. It hypothesizes that distance from water causes the heat. It calls our Twin Test tool, which matches 25 identical squares across Jaipur with the exact same building density and elevation. The 1,000-trial Monte Carlo test returns p = 0.8711. Because there is an 87% chance this was pure luck, the agent drops the hypothesis with a strikethrough. Notice the cited cryptographic receipt tag."* |
| **1:45 - 2:20** | Scroll down to the Validated Work Card and highlight the `muse-wonder-1.0` review badge. | *"On the validated work card, only statistically verified causes survive. Confidence scores are computed by Python code, not the LLM. Every card is audited by Meta Muse Wonder 1.0, our second-opinion critic. Notice here: the critic challenges bare soil contrast as potentially confounded by unpaved ground solar irradiance. The challenge is preserved directly on the card for city planners."* |
| **2:20 - 2:45** | Pan to the Right Panel ("Live Meta Telemetry"). Point to token counters, latency, and cost. | *"In the right panel, we have real-time governance telemetry. Every prompt, completion token, latency timestamp, and dollar fraction is tracked. Across all 25 priority city investigations, the entire diagnostic run cost just 1.2 cents in compute."* |
| **2:45 - 3:00** | Full dashboard view. Concluding statement. | *"Hotspot Detective transforms urban heat planning from subjective guesswork into auditable, falsifiable science. Real satellite data, autonomous agent testing, and strict statistical truth. Thank you!"* |

---

## 📜 License
This project is open-source under the [MIT License](LICENSE).  
Satellite datasets courtesy of USGS/NASA (Landsat), European Space Agency (WorldCover, Copernicus), and WorldPop. Model API provided by Meta AI.
