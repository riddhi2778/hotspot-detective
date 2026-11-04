# 🛠️ Setup & Judge Reproduction Guide

> Quick-start instructions to install, verify, and run **Hotspot Detective** locally in under 3 minutes.

---

## 📋 System Requirements
- **Python:** 3.11+
- **Node.js:** v18+ (Node v22 recommended)
- **RAM:** Minimum 4 GB RAM (Optimized for low-memory laptop execution)
- **Operating System:** Windows, macOS, or Linux

---

## ⚡ Quick Start (2-Minute Setup)

### 1. Clone & Enter the Repository
```bash
git clone https://github.com/your-username/hotspot_detective.git
cd hotspot_detective
```

### 2. Set Up Python Virtual Environment
```bash
# Create virtual environment
python -m venv .venv

# Activate environment:
# On Windows (PowerShell):
.venv\Scripts\Activate.ps1
# On Windows (Command Prompt):
.venv\Scripts\activate.bat
# On Linux / macOS:
source .venv/bin/activate

# Install pinned dependencies
pip install -r requirements.txt
```

### 3. Configure the Meta Model API Key
The repository includes a template file `.env.example`. Create your local `.env`:
```bash
# On Windows:
Copy-Item .env.example .env
# On Linux/macOS:
cp .env.example .env
```

Open `.env` in any editor and add your Meta Model API key:
```env
MODEL_API_KEY=your_actual_meta_api_key_here
```

> [!IMPORTANT]
> **API Key Safety:** The key is loaded strictly on the backend server via `os.environ` and is **never** sent to the client browser or bundled into frontend JavaScript. The `.env` file is permanently excluded from source control in `.gitignore`.
>
> *(Note: If you run without a key or offline, the system automatically falls back to precomputed verified traces so you can still explore all 25 city hotspots without errors).*

---

## 🧪 Run Automated Verification Tests

Verify all components (data integrity, statistical tools, LangGraph loop, second-opinion critic, and FastAPI endpoints):
```bash
python -m pytest -v
```
**Expected Result:** `18 passed, 1 skipped` (or `19 passed` if your `MODEL_API_KEY` is active).

---

## 🚀 Launch the Application

Start the unified FastAPI server:
```bash
python server.py
```
Open your browser at:
👉 **`http://127.0.0.1:8000/`**

> [!NOTE]
> **Zero-RAM Fullstack Delivery:** The production Next.js frontend has already been pre-compiled and statically exported to `frontend/out/`. The FastAPI backend serves it natively from port 8000. You do **not** need a separate Node.js server running in the background.

---

## 🔍 How to Verify the Audit Logs (`logs/calls.jsonl`)

Every time a Meta model (`muse-spark-1.3` or `muse-wonder-1.0`) is invoked, an audit record is logged atomically to `logs/calls.jsonl`.

### Inspect Logs via CLI:
```powershell
# On Windows PowerShell:
Get-Content logs/calls.jsonl -Tail 5

# On Linux / macOS:
tail -n 5 logs/calls.jsonl
```

### Sample Log Entry Structure:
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

### Inspect Logs via Live Dashboard:
In your browser at `http://127.0.0.1:8000/`:
1. Check the **Right Panel ("Meta Model API Telemetry")**.
2. Notice the live counter for Total Calls, Cost USD, and Token consumption.
3. Every call card displays the exact model ID, role, latency in milliseconds, and the Python tools executed.

---

## 🔬 Run the Evaluation Benchmarks

To regenerate the quantitative scientific evaluation reports:
```bash
# 1. Model fit (R², MAE), hypothesis rejection rate, and sanity check:
python eval/metrics.py

# 2. Side-by-side comparison: Zero-Shot LLM vs. Hotspot Detective Agent:
python eval/baseline_compare.py
```
Reports are output to:
- [`eval/metrics_report.json`](eval/metrics_report.json)
- [`eval/baseline_comparison.md`](eval/baseline_comparison.md)

