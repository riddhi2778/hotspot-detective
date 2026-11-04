"""
Hotspot Detective: Precompute Traces (scripts/precompute_traces.py)
Runs the full autonomous agent loop and Wonder critic review on the top 25
hotspot cells of Jaipur, saving complete replay traces to traces/{cell_id}.json.

Ensures the live demo web dashboard can replay instant, reliable investigations
without external API latency or failure risks.
"""

import os
import sys
import json
import time
from pathlib import Path

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

import config
import tools
import agent
import critic
from schemas import WorkCard

def precompute_all_traces(top_n: int = config.TOP_HOTSPOTS_COUNT):
    """Generates and saves structured investigation traces for the top N hotspots."""
    print(f"[{time.strftime('%H:%M:%S')}] Precomputing traces for top {top_n} cells in Jaipur...")
    config.TRACES_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Ensure baseline model is fitted
    tools.fit_model()

    # 2. Get top ranked cells
    top_df = agent.get_top_target_cells(count=top_n)
    print(f"[{time.strftime('%H:%M:%S')}] Ranked top {len(top_df)} priority cells by Excess Heat * Population.")

    saved_count = 0
    for idx, row in top_df.iterrows():
        cell_id = int(row["cell_id"])
        rank = int(row["rank"])
        print(f"[{time.strftime('%H:%M:%S')}] [{rank}/{top_n}] Investigating Cell #{cell_id} (Heat: {row['lst_c']}°C, Pop: {int(row['pop']):,})...")

        # Run agent loop
        state = agent.investigate_cell(cell_id)
        card_dict = state["work_card"]
        card = WorkCard.model_validate(card_dict)

        # Apply Wonder critic for top cells
        if rank <= config.CRITIC_TOP_CELLS_COUNT:
            card = critic.review_card(card)

        # Build chronological timeline steps for the UI replay
        ev_data = state["evidence"]
        tool_results = state.get("tool_results", {})

        timeline_steps = []
        step_idx = 1

        # Step 1: Evidence Gathered
        timeline_steps.append({
            "step": step_idx,
            "type": "evidence",
            "title": "Satellite Clues & Baseline Gathered",
            "details": {
                "observed_lst_c": ev_data["observed_lst_c"],
                "predicted_lst_c": ev_data["predicted_lst_c"],
                "excess_lst_c": ev_data["excess_lst_c"],
                "population": ev_data["population"],
                "features": {
                    k: {
                        "value": v["value"],
                        "percentile": v["percentile"],
                        "contribution_c": v["contribution_c"]
                    } for k, v in ev_data["features"].items()
                }
            }
        })
        step_idx += 1

        # Step 2: Hypotheses Tested
        for cid, res in tool_results.items():
            if "feature" in res and "direction" in res:
                is_supported = res.get("supported", False)
                timeline_steps.append({
                    "step": step_idx,
                    "type": "hypothesis_test",
                    "title": f"Twin Test: {'Low' if res['direction'] == 'lower' else 'High'} {res['feature']}",
                    "feature": res["feature"],
                    "direction": res["direction"],
                    "status": "supported" if is_supported else "rejected",
                    "effect_c": res.get("effect_c", 0.0),
                    "p_value": res.get("p_value", 1.0),
                    "n_twins": res.get("n_twins", 0),
                    "reason": res.get("reason", ""),
                    "call_id": cid,
                })
                step_idx += 1

        # Step 3: Wonder Critic Review (if applicable)
        if card.critic_result:
            timeline_steps.append({
                "step": step_idx,
                "type": "critic_review",
                "title": "Meta Muse Wonder Second Opinion",
                "model": card.critic_result.model,
                "call_id": card.critic_result.call_id,
                "evaluations": [e.model_dump() for e in card.critic_result.evaluations]
            })
            step_idx += 1

        # Step 4: Final Work Card
        timeline_steps.append({
            "step": step_idx,
            "type": "work_card",
            "title": "Validated Work Card Produced",
            "card": card.model_dump()
        })

        trace_data = {
            "cell_id": cell_id,
            "rank": rank,
            "priority_score": round(float(row["priority_score"]), 1),
            "centroid_lon": float(row["centroid_lon"]),
            "centroid_lat": float(row["centroid_lat"]),
            "observed_lst_c": float(row["lst_c"]),
            "excess_lst_c": float(row["excess_heat_c"]),
            "population": float(row["pop"]),
            "timeline": timeline_steps,
            "work_card": card.model_dump(),
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

        # Save trace to traces/{cell_id}.json
        trace_file = config.TRACES_DIR / f"{cell_id}.json"
        with open(trace_file, "w", encoding="utf-8") as f:
            json.dump(trace_data, f, indent=2)

        saved_count += 1

    print(f"[{time.strftime('%H:%M:%S')}] Successfully precomputed and saved {saved_count} traces to {config.TRACES_DIR}")

if __name__ == "__main__":
    precompute_all_traces()

