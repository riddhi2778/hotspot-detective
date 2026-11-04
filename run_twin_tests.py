"""
Run full twin tests on top 5 priority cells for ALL 8 features.
Saves raw results as JSON and updates trace files.
"""

import sys
import os
import json
from datetime import datetime, timezone

# Ensure project root is on the path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tools import test_hypothesis, MODEL_MANAGER, FIXED_INTERVENTIONS, FEATURE_COLUMNS, assign_code_confidence

# ── Configuration ──
TOP_CELLS = [6446, 3412, 5659, 4558, 5128]

HYPOTHESES = [
    ("tree_frac",    "lower"),
    ("built_frac",   "higher"),
    ("bare_frac",    "higher"),
    ("ndvi",         "lower"),
    ("water_frac",   "lower"),
    ("grass_frac",   "lower"),
    ("elev_m",       "lower"),
    ("dist_water_m", "higher"),
]

# ── 1. Fit the model ──
print("=" * 70)
print("FITTING BASELINE MODEL...")
fit_result = MODEL_MANAGER.fit_model()
print(f"  R² = {fit_result.r2_score:.4f}  MAE = {fit_result.mae_c:.3f}°C  N = {fit_result.n_cells} cells")
print(f"  Feature importances: {fit_result.feature_importances}")
print("=" * 70)

# ── 2. Run ALL twin tests ──
all_results = {}  # cell_id -> list of result dicts

for cell_id in TOP_CELLS:
    print(f"\n{'─' * 60}")
    print(f"CELL {cell_id}")
    print(f"{'─' * 60}")
    cell_results = []
    for feature, direction in HYPOTHESES:
        result = test_hypothesis(cell_id=cell_id, feature=feature, direction=direction)
        r = {
            "cell_id":    cell_id,
            "feature":    result.feature,
            "direction":  result.direction,
            "supported":  result.supported,
            "effect_c":   result.effect_c,
            "p_value":    result.p_value,
            "n_twins":    result.n_twins,
            "reason":     result.reason,
            "call_id":    result.call_id,
            "twin_cell_ids": result.twin_cell_ids,
        }
        cell_results.append(r)
        status = "✓ SUPPORTED" if result.supported else "✗ rejected"
        print(f"  {feature:15s} ({direction:6s}) → {status}  effect={result.effect_c:+.2f}°C  p={result.p_value:.4f}  n_twins={result.n_twins}")

    all_results[str(cell_id)] = cell_results

# ── 3. Save raw results ──
raw_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "twin_test_results.json")
with open(raw_path, "w") as f:
    json.dump(all_results, f, indent=2)
print(f"\nRaw results saved to {raw_path}")

# ── 4. Update trace files ──
traces_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "traces")

for cell_id in TOP_CELLS:
    trace_path = os.path.join(traces_dir, f"{cell_id}.json")

    # Read existing trace
    with open(trace_path, "r") as f:
        trace = json.load(f)

    # Preserve step 1 (evidence) and critic_review step
    old_timeline = trace.get("timeline", [])
    evidence_step = None
    critic_step = None
    for step in old_timeline:
        if step.get("type") == "evidence":
            evidence_step = step
        elif step.get("type") == "critic_review":
            critic_step = step

    # Build new timeline
    new_timeline = []

    # Step 1: Evidence (keep intact)
    if evidence_step:
        new_timeline.append(evidence_step)

    # Steps 2-9: Twin tests for all 8 features
    cell_results = all_results[str(cell_id)]
    for i, r in enumerate(cell_results):
        direction_label = "Low" if r["direction"] == "lower" else "High"
        step_entry = {
            "step": len(new_timeline) + 1,
            "type": "hypothesis_test",
            "title": f"Twin Test: {direction_label} {r['feature']}",
            "feature": r["feature"],
            "direction": r["direction"],
            "status": "supported" if r["supported"] else "rejected",
            "effect_c": r["effect_c"],
            "p_value": r["p_value"],
            "n_twins": r["n_twins"],
            "reason": r["reason"],
            "call_id": r["call_id"],
        }
        new_timeline.append(step_entry)

    # Critic review step (keep intact)
    if critic_step:
        critic_step["step"] = len(new_timeline) + 1
        new_timeline.append(critic_step)

    # Build supported causes and rejected hypotheses
    supported_causes = []
    rejected_hypotheses = []
    fix_options = []

    for r in cell_results:
        if r["supported"]:
            confidence = assign_code_confidence(r["p_value"], r["effect_c"], r["n_twins"])
            supported_causes.append({
                "feature": r["feature"],
                "effect_c": r["effect_c"],
                "p_value": r["p_value"],
                "n_twins": r["n_twins"],
                "cited_call_ids": [r["call_id"]],
                "confidence": confidence,
            })
            # Add intervention from FIXED_INTERVENTIONS
            if r["feature"] in FIXED_INTERVENTIONS:
                intervention_info = FIXED_INTERVENTIONS[r["feature"]]
                fix_options.append({
                    "intervention": intervention_info["intervention"],
                    "linked_cause": r["feature"],
                    "associated_effect": intervention_info["effect"],
                })
        else:
            rejected_hypotheses.append({
                "feature": r["feature"],
                "reason": r["reason"],
                "cited_call_ids": [r["call_id"]],
            })

    # Build work card
    old_card = trace.get("work_card", {})
    caveats = old_card.get("caveats", [
        "Associations are observational and do not constitute absolute causal proof.",
        "Satellite observations reflect daytime land surface temperature (LST), not ambient air temperature.",
        "Thermal data resolution is 300m aggregated from Landsat 8/9 Level-2 thermal infrared sensors."
    ])

    work_card = {
        "cell_id": cell_id,
        "centroid": old_card.get("centroid", [trace.get("centroid_lon", 0), trace.get("centroid_lat", 0)]),
        "observed_heat": old_card.get("observed_heat", trace.get("observed_lst_c", 0)),
        "excess_heat": old_card.get("excess_heat", trace.get("excess_lst_c", 0)),
        "population": old_card.get("population", trace.get("population", 0)),
        "supported_causes": supported_causes,
        "rejected_hypotheses": rejected_hypotheses,
        "fix_options": fix_options,
        "critic_result": critic_step.get("call_id", "") if critic_step else None,
        "caveats": caveats,
    }

    # If we have a critic step, format critic_result properly
    if critic_step:
        work_card["critic_result"] = {
            "call_id": critic_step.get("call_id", ""),
            "model": critic_step.get("model", "muse-wonder-1.0"),
            "evaluations": critic_step.get("evaluations", []),
        }

    # Add work card step to timeline
    work_card_step = {
        "step": len(new_timeline) + 1,
        "type": "work_card",
        "title": "Validated Work Card Produced",
        "card": work_card,
    }
    new_timeline.append(work_card_step)

    # Update trace
    trace["timeline"] = new_timeline
    trace["work_card"] = work_card
    trace["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Save updated trace
    with open(trace_path, "w") as f:
        json.dump(trace, f, indent=2)

    n_supported = len(supported_causes)
    n_rejected = len(rejected_hypotheses)
    supported_features = [sc["feature"] for sc in supported_causes]
    print(f"\nCell {cell_id}: {n_supported} supported, {n_rejected} rejected")
    if supported_features:
        print(f"  Supported: {', '.join(supported_features)}")
    print(f"  Fix options: {len(fix_options)}")
    print(f"  Trace saved to {trace_path}")

print("\n" + "=" * 70)
print("ALL DONE")
print("=" * 70)
