"""eval/baseline_compare.py - Structural comparison between offline zero-shot template and Hotspot Detective workflow.

IMPORTANT HONESTY DISCLOSURE:
When MODEL_API_KEY is absent, no genuine live Meta API zero-shot model evaluation is run.
In offline mode, the zero-shot baseline output is strictly an `offline_template_placeholder`
and is marked `comparison_status: "not_evaluated_live_api"`. Do NOT report offline template
comparisons as evidence that Hotspot Detective outperforms a real live Meta API model.
"""

import os
import sys
import json
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from build_table import read_dataset_version
import config
import llm

OUTPUT_JSON = str(BASE_DIR / "eval" / "baseline_comparison.json")
OUTPUT_MD = str(BASE_DIR / "eval" / "baseline_comparison.md")


def run_zero_shot_prompt(cell_info: Dict[str, Any]) -> Dict[str, Any]:
    """Attempt live zero-shot API call only if MODEL_API_KEY exists; otherwise mark explicitly as offline placeholder."""
    prompt = f"""You are an urban climate assistant. An urban heat island hotspot cell has been detected in Jaipur, India:
- Cell ID: {cell_info['cell_id']}
- Centroid: {cell_info['centroid_lat']:.5f}°N, {cell_info['centroid_lon']:.5f}°E
- Observed Surface Temperature: {cell_info['observed_lst_c']:.2f}°C
- Excess Over Study-Area Median: {cell_info['excess_over_median_c']:+.2f}°C
- Ridge Baseline Residual: {cell_info['residual_excess_lst_c']:+.2f}°C
- Exposed Population: {int(cell_info['population']):,}

Please identify physical associations, uncertainty, and caveats without guessing unmeasured covariates.
"""

    execution_mode = "offline_template_placeholder"
    is_live_api = False
    fallback_reason = "MODEL_API_KEY not configured; genuine zero-shot live model not evaluated"
    raw_text = None

    if llm.has_live_api_key():
        try:
            response = llm.call_meta_model(
                messages=[{"role": "user", "content": prompt}],
                model=config.MODEL_SPARK,
                role="zero_shot_baseline",
                temperature=0.2,
            )
            raw_text = response.choices[0].message.content
            execution_mode = "live_api"
            is_live_api = True
            fallback_reason = None
        except Exception as exc:
            raw_text = None
            execution_mode = "simulated_fallback"
            is_live_api = False
            fallback_reason = llm.sanitize_error_message(str(exc))

    if not raw_text:
        raw_text = (
            f"[OFFLINE TEMPLATE PLACEHOLDER — NO LIVE META API ZERO-SHOT MODEL EVALUATED]\n"
            f"Summary provided to prompt for Grid #{cell_info['cell_id']} did not execute against an external LLM.\n"
            f"Reason: {fallback_reason}"
        )

    return {
        "cell_id": cell_info["cell_id"],
        "execution_mode": execution_mode,
        "is_live_api": is_live_api,
        "fallback_reason": fallback_reason,
        "prompt": prompt,
        "zero_shot_response": raw_text,
    }


def compare_single_cell(cell_id: int) -> Dict[str, Any]:
    trace_path = str(BASE_DIR / "traces" / f"{cell_id}.json")
    if not os.path.exists(trace_path):
        raise FileNotFoundError(f"Trace not found: {trace_path}")

    with open(trace_path, "r", encoding="utf-8") as f:
        agent_trace = json.load(f)

    cell_info = {
        "cell_id": agent_trace["cell_id"],
        "centroid_lat": float(agent_trace["centroid_lat"]),
        "centroid_lon": float(agent_trace["centroid_lon"]),
        "observed_lst_c": float(agent_trace["observed_lst_c"]),
        "baseline_lst_c": float(agent_trace["baseline_lst_c"]),
        "residual_excess_lst_c": float(agent_trace["residual_excess_lst_c"]),
        "city_median_lst_c": float(agent_trace["city_median_lst_c"]),
        "excess_over_median_c": float(agent_trace["excess_over_median_c"]),
        "population": float(agent_trace["population"]),
    }
    zero_shot = run_zero_shot_prompt(cell_info)

    agent_card = agent_trace.get("work_card") or agent_trace.get("final_work_card") or {}
    critic_rev = agent_card.get("critic_result") or agent_trace.get("critic_review") or {}
    critic_mode = critic_rev.get("execution_mode") or agent_trace.get("critic_execution_mode") or "not_recorded"

    return {
        "cell_id": cell_id,
        "dataset_version": agent_trace.get("dataset_version"),
        "comparison_status": "evaluated_live_api" if zero_shot["is_live_api"] else "not_evaluated_live_api",
        "agent_execution_mode": agent_trace.get("execution_mode", "unknown"),
        "critic_execution_mode": critic_mode,
        "cell_summary": cell_info,
        "zero_shot": zero_shot,
        "agent": {
            "supported_causes": agent_card.get("supported_causes", []),
            "rejected_hypotheses": agent_card.get("rejected_hypotheses", []),
            "not_testable_hypotheses": agent_card.get("not_testable_hypotheses", []),
            "fix_options": agent_card.get("fix_options", []),
            "critic_evaluations": critic_rev.get("evaluations", []),
        },
    }


def run_baseline_comparison() -> Dict[str, Any]:
    print("=" * 70)
    print("RUNNING HOTSPOT DETECTIVE SYSTEM COMPARISON & HONESTY AUDIT")
    print("=" * 70)

    current_version = read_dataset_version(config.CELLS_PARQUET_PATH)
    traces_dir = str(BASE_DIR / "traces")
    ranked_traces = []
    for fname in sorted(os.listdir(traces_dir)):
        if not fname.endswith(".json"):
            continue
        with open(os.path.join(traces_dir, fname), "r", encoding="utf-8") as f:
            t = json.load(f)
        if t.get("dataset_version") == current_version:
            ranked_traces.append((int(t.get("rank", 9999)), int(t["cell_id"])))
    ranked_traces.sort(key=lambda item: item[0])
    test_ids = [cid for _, cid in ranked_traces[:3]]

    results: List[Dict[str, Any]] = []
    for cid in test_ids:
        print(f"-> Inspecting Cell #{cid}...")
        results.append(compare_single_cell(cid))

    has_live_eval = all(r["zero_shot"]["is_live_api"] for r in results)
    comparison_status = "evaluated_live_api" if has_live_eval else "not_evaluated_live_api"

    payload = {
        "dataset_version": current_version,
        "comparison_status": comparison_status,
        "live_api_evaluated": has_live_eval,
        "methodology_note": (
            "Live Meta Model API zero-shot outputs compared against Hotspot Detective traces."
            if has_live_eval
            else "No live Meta Model API zero-shot run was executed (MODEL_API_KEY unavailable). "
                 "Zero-shot baseline entries reflect an offline template placeholder only; no "
                 "comparative performance claim against a real Meta model is made."
        ),
        "architecture_layers": {
            "deterministic_analysis_tools": "tools.py (RidgeCV spatial/random CV, matched twin caliper search, 1,000-iteration Monte Carlo permutation + 1 km spatial-cluster test, SMD balance prerequisites, spatial-block bootstrap CI, work-card citation validator)",
            "offline_agent_emulator": "agent.py / critic.py offline fallback loop (generates deterministic hypothesis calls & balance checks without external LLM reasoning)",
            "live_meta_model_api": "llm.py OpenAI-compatible client for muse-spark-1.3 & muse-wonder-1.0 (not evaluated when MODEL_API_KEY is unset)",
        },
        "comparisons": results,
    }

    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    first = results[0]
    min_eff = f"{config.MIN_EFFECT_CELSIUS:.1f}°C"
    md_lines = [
        "# Hotspot Detective: Architecture Layers & Baseline Comparison Status",
        "",
        f"- **Dataset Version:** `{current_version}`",
        f"- **Comparison Status:** `{comparison_status}`",
        f"- **Zero-Shot Origin Mode:** `{first['zero_shot']['execution_mode']}`",
        f"- **Agent Trace Mode:** `{first['agent_execution_mode']}`",
        f"- **Critic Mode (Sample Cell #{first['cell_id']}):** `{first['critic_execution_mode']}`",
        "",
        "> **Disclosure:** " + payload["methodology_note"],
        "",
        "## Architecture Layer Separation",
        "",
        "| System Layer | Component | Execution Mode in Current Artifacts | Role |",
        "| :--- | :--- | :--- | :--- |",
        "| **1. Deterministic Geospatial & Statistical Engine** | `build_table.py`, `tools.py` | Local deterministic computation | Real satellite/ancillary extraction, Ridge CV (random & spatial), matched-cell permutation + 1 km cluster sensitivity, SMD prerequisites, citation validation |",
        f"| **2. Offline Agent & Critic Emulator** | `agent.py`, `critic.py` | `offline_emulator` (critic `skipped` when 0 supported causes) | Reproducible fallback workflow invoking `tools.py` and checking covariate balance when `MODEL_API_KEY` is absent |",
        "| **3. Live Meta Model API** | `llm.py` (`muse-spark-1.3`, `muse-wonder-1.0`) | **Not evaluated** (`MODEL_API_KEY` unset) | Real OpenAI-compatible reasoning + tool-calling loop when API credentials are configured |",
        "| **Zero-Shot External Baseline** | `eval/baseline_compare.py` | `offline_template_placeholder` (**not evaluated**) | Placeholder prompt template only; not a real model run and not used to claim outperformance |",
        "",
        "## Structural Design Differences (Deterministic Workflow vs. Unconstrained Prompt)",
        "",
        "| Capability | Unconstrained Prompt (`not evaluated live`) | Hotspot Detective Deterministic Pipeline (`offline_emulator` traces) |",
        "| :--- | :--- | :--- |",
        "| **Observation Grounding** | Only receives cell summary numbers in prompt | Reads 11,312 observed Jaipur bounding-box cells (`observed-fbb88d2a93b3`) from Landsat C2 L2, WorldCover 2021, COP-30 DEM, WorldPop 2020 |",
        f"| **Three-Way Outcome Discipline** | N/A | Separates `supported`, `rejected` (e.g. contrast < `{min_eff}` or `p >= {config.MAX_P_VALUE}`), and `not_testable` (failed SMD balance, `N < {config.MIN_TWINS_COUNT}`, exogenous controls) |",
        "| **Citation Validation** | No statistical tool call IDs | `WorkCard` validator checks `call_id`, feature alignment, and statistical thresholds deterministically in Python |",
        "| **Causal Scope** | N/A | Explicitly labels contrasts and slopes as exploratory observational associations, not causal intervention forecasts |",
        "",
        f"## Sample Trace Output: Grid #{first['cell_id']} (`{first['agent_execution_mode']}`)",
        "",
        f"- **Observed LST:** {first['cell_summary']['observed_lst_c']:.2f}°C",
        f"- **Ridge Prediction:** {first['cell_summary']['baseline_lst_c']:.2f}°C",
        f"- **Ridge Residual:** {first['cell_summary']['residual_excess_lst_c']:+.2f}°C",
        f"- **Study-Area Median LST:** {first['cell_summary']['city_median_lst_c']:.2f}°C",
        f"- **Excess Over Study-Area Median:** {first['cell_summary']['excess_over_median_c']:+.2f}°C",
        f"- **Zero-Shot Placeholder Note:** `{first['zero_shot']['fallback_reason']}`",
        f"- **Supported Associations ({len(first['agent']['supported_causes'])}):**",
    ]

    for sc in first["agent"]["supported_causes"]:
        cid = sc.get("call_id") or (sc.get("cited_call_ids", ["N/A"])[0])
        effect = sc.get("effect_c", 0.0)
        pval = sc.get("p_value", 0.0)
        ntwins = sc.get("n_twins", 0)
        conf = sc.get("confidence", "Medium")
        md_lines.append(
            f"  - **{sc.get('feature')}**: Observed contrast **{effect:+.2f}°C** (`p={pval:.4f}`, `N={ntwins}` matched cells, Code Confidence: `{conf}`, Receipt: `{cid}`)"
        )

    md_lines.append(f"- **Rejected Hypotheses ({len(first['agent']['rejected_hypotheses'])}):**")
    for rh in first["agent"]["rejected_hypotheses"]:
        cid = rh.get("call_id") or (rh.get("cited_call_ids", ["N/A"])[0])
        md_lines.append(f"  - ~~{rh.get('feature')}~~: Rejected — *{rh.get('reason')}* (Receipt: `{cid}`)")

    md_lines.append(f"- **Not-Testable Hypotheses ({len(first['agent']['not_testable_hypotheses'])}):**")
    if first["agent"]["not_testable_hypotheses"]:
        for nt in first["agent"]["not_testable_hypotheses"]:
            cid = nt.get("call_id") or (nt.get("cited_call_ids", ["N/A"])[0])
            md_lines.append(f"  - `{nt.get('feature')}`: Not testable — *{nt.get('reason')}* (Receipt: `{cid}`)")
    else:
        md_lines.append("  - None for this cell.")

    md_lines.append(f"- **Critic Check (`{first['critic_execution_mode']}`):**")
    if first["agent"]["critic_evaluations"]:
        for ev in first["agent"]["critic_evaluations"]:
            md_lines.append(f"  - `[{ev.get('verdict')}]` **{ev.get('feature')}**: {ev.get('rationale')}")
    else:
        md_lines.append("  - Skipped / none recorded.")

    with open(OUTPUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines) + "\n")

    print(f"Saved honest comparison report ({comparison_status}) to {OUTPUT_JSON} and {OUTPUT_MD}")
    print("=" * 70)
    return payload


if __name__ == "__main__":
    run_baseline_comparison()
