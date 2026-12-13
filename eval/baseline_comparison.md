# Hotspot Detective: Architecture Layers & Baseline Comparison Status

- **Dataset Version:** `observed-fbb88d2a93b3`
- **Comparison Status:** `not_evaluated_live_api`
- **Zero-Shot Origin Mode:** `offline_template_placeholder`
- **Agent Trace Mode:** `offline_emulator`
- **Critic Mode (Sample Cell #4220):** `offline_emulator`

> **Disclosure:** No live Meta Model API zero-shot run was executed (MODEL_API_KEY unavailable). Zero-shot baseline entries reflect an offline template placeholder only; no comparative performance claim against a real Meta model is made.

## Architecture Layer Separation

| System Layer | Component | Execution Mode in Current Artifacts | Role |
| :--- | :--- | :--- | :--- |
| **1. Deterministic Geospatial & Statistical Engine** | `build_table.py`, `tools.py` | Local deterministic computation | Real satellite/ancillary extraction, Ridge CV (random & spatial), matched-cell permutation + 1 km cluster sensitivity, SMD prerequisites, citation validation |
| **2. Offline Agent & Critic Emulator** | `agent.py`, `critic.py` | `offline_emulator` (critic `skipped` when 0 supported causes) | Reproducible fallback workflow invoking `tools.py` and checking covariate balance when `MODEL_API_KEY` is absent |
| **3. Live Meta Model API** | `llm.py` (`muse-spark-1.3`, `muse-wonder-1.0`) | **Not evaluated** (`MODEL_API_KEY` unset) | Real OpenAI-compatible reasoning + tool-calling loop when API credentials are configured |
| **Zero-Shot External Baseline** | `eval/baseline_compare.py` | `offline_template_placeholder` (**not evaluated**) | Placeholder prompt template only; not a real model run and not used to claim outperformance |

## Structural Design Differences (Deterministic Workflow vs. Unconstrained Prompt)

| Capability | Unconstrained Prompt (`not evaluated live`) | Hotspot Detective Deterministic Pipeline (`offline_emulator` traces) |
| :--- | :--- | :--- |
| **Observation Grounding** | Only receives cell summary numbers in prompt | Reads 11,312 observed Jaipur bounding-box cells (`observed-fbb88d2a93b3`) from Landsat C2 L2, WorldCover 2021, COP-30 DEM, WorldPop 2020 |
| **Three-Way Outcome Discipline** | N/A | Separates `supported`, `rejected` (e.g. contrast < `1.0°C` or `p >= 0.05`), and `not_testable` (failed SMD balance, `N < 8`, exogenous controls) |
| **Citation Validation** | No statistical tool call IDs | `WorkCard` validator checks `call_id`, feature alignment, and statistical thresholds deterministically in Python |
| **Causal Scope** | N/A | Explicitly labels contrasts and slopes as exploratory observational associations, not causal intervention forecasts |

## Sample Trace Output: Grid #4220 (`offline_emulator`)

- **Observed LST:** 49.43°C
- **Ridge Prediction:** 46.02°C
- **Ridge Residual:** +3.41°C
- **Study-Area Median LST:** 45.60°C
- **Excess Over Study-Area Median:** +3.84°C
- **Zero-Shot Placeholder Note:** `MODEL_API_KEY not configured; genuine zero-shot live model not evaluated`
- **Supported Associations (1):**
  - **tree_frac**: Observed contrast **+2.58°C** (`p=0.0010`, `N=20` matched cells, Code Confidence: `Medium`, Receipt: `call_003_test_hypothesis_2fe3ba`)
- **Rejected Hypotheses (1):**
  - ~~bare_frac~~: Rejected — *Observed temperature contrast (+0.00°C) is below policy threshold (1.0°C). Temperature difference is not statistically significant in permutation test (p=0.9970 >= 0.05).* (Receipt: `call_004_test_hypothesis_3d2856`)
- **Not-Testable Hypotheses (0):**
  - None for this cell.
- **Critic Check (`offline_emulator`):**
  - `[Challenges]` **tree_frac**: Matched covariate imbalance (max |SMD|=0.871) suggests residual confounding between contrasting cell groups; observational association requires caution.
