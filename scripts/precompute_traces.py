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
import argparse
from pathlib import Path

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

import config
import tools
import agent
import critic
import build_table
from schemas import WorkCard

def precompute_all_traces(
    top_n: int = config.TOP_HOTSPOTS_COUNT,
    update_frontend_bundle: bool = True,
):
    """Generates and saves structured investigation traces for the top N hotspots."""
    print(f"[{time.strftime('%H:%M:%S')}] Precomputing traces for top {top_n} cells in Jaipur...")
    config.TRACES_DIR.mkdir(parents=True, exist_ok=True)
    dataset_version = build_table.read_dataset_version(config.CELLS_PARQUET_PATH)
    if not dataset_version:
        raise RuntimeError(
            f"Active dataset '{config.CELLS_PARQUET_PATH}' is missing a valid dataset_version."
        )

    # Clear existing non-archived trace files in traces/ so no stale traces linger
    for old_trace in config.TRACES_DIR.glob("*.json"):
        old_trace.unlink()

    # 1. Ensure baseline model is fitted
    tools.fit_model()

    # 2. Get top ranked cells
    top_df = agent.get_top_target_cells(count=top_n)
    print(f"[{time.strftime('%H:%M:%S')}] Ranked top {len(top_df)} priority cells for dataset_version={dataset_version}.")

    saved_count = 0
    bundle: dict[str, dict] = {}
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
                "city_median_lst_c": ev_data["city_median_lst_c"],
                "excess_over_median_c": ev_data.get("excess_over_median_c", float(row["excess_over_median_c"])),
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
                timeline_steps.append({
                    "step": step_idx,
                    "type": "hypothesis_test",
                    "title": f"Twin Test: {'Low' if res['direction'] == 'lower' else 'High'} {res['feature']}",
                    "feature": res["feature"],
                    "direction": res["direction"],
                    "status": res.get("status", "supported" if res.get("supported") else "rejected"),
                    "is_measured": res.get("is_measured", True),
                    "effect_c": res.get("effect_c"),
                    "p_value": res.get("p_value"),
                    "spatial_cluster_p_value": res.get("spatial_cluster_p_value"),
                    "n_twins": res.get("n_twins", 0),
                    "max_abs_smd": res.get("max_abs_smd"),
                    "mean_abs_smd": res.get("mean_abs_smd"),
                    "balance_passed": res.get("balance_passed"),
                    "test_method": res.get("test_method", "monte_carlo_permutation"),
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
                "execution_mode": card.critic_result.execution_mode,
                "fallback_reason": card.critic_result.fallback_reason,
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
            "dataset_version": dataset_version,
            "data_mode": "observed",
            "execution_mode": state.get("execution_mode", "offline_emulator"),
            "fallback_reason": state.get("fallback_reason"),
            "critic_execution_mode": card.critic_result.execution_mode if card.critic_result else None,
            "priority_score": round(float(row["priority_score"]), 1),
            "centroid_lon": float(row["centroid_lon"]),
            "centroid_lat": float(row["centroid_lat"]),
            "observed_lst_c": float(row["lst_c"]),
            "baseline_lst_c": float(row["baseline_lst_c"]),
            "residual_excess_lst_c": float(row["residual_excess_lst_c"]),
            "city_median_lst_c": float(row["city_median_lst_c"]),
            "excess_over_median_c": float(row["excess_over_median_c"]),
            "excess_lst_c": float(row["excess_over_median_c"]),
            "population": float(row["pop"]),
            "timeline": timeline_steps,
            "work_card": card.model_dump(),
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        assert trace_data["cell_id"] == cell_id
        assert trace_data["dataset_version"] == dataset_version
        assert trace_data["execution_mode"] in ("live_api", "offline_emulator", "simulated_fallback")

        # Save trace to traces/{cell_id}.json
        trace_file = config.TRACES_DIR / f"{cell_id}.json"
        with open(trace_file, "w", encoding="utf-8") as f:
            json.dump(trace_data, f, indent=2)

        bundle[str(cell_id)] = trace_data
        saved_count += 1

    # Sync frontend bundle only when explicitly enabled
    if update_frontend_bundle:
        bundle_path = config.BASE_DIR / "frontend" / "utils" / "traces_bundle.json"
        if bundle_path.parent.exists():
            with open(bundle_path, "w", encoding="utf-8") as f:
                json.dump(bundle, f, indent=2)
            print(f"[{time.strftime('%H:%M:%S')}] Updated {bundle_path}")

    print(f"[{time.strftime('%H:%M:%S')}] Successfully precomputed and saved {saved_count} traces to {config.TRACES_DIR}")


def sync_frontend_bundle_from_traces(
    bundle_path: Path | None = None,
) -> dict:
    """
    Rebuild frontend/utils/traces_bundle.json directly from existing validated traces/*.json
    without re-running the satellite pipeline or agent investigations.
    """
    expected_version = build_table.read_dataset_version(config.CELLS_PARQUET_PATH)
    if not expected_version:
        raise RuntimeError(
            f"Active dataset '{config.CELLS_PARQUET_PATH}' is missing a valid dataset_version."
        )

    trace_files = sorted(config.TRACES_DIR.glob("*.json"))
    if not trace_files:
        raise RuntimeError(f"No traces found in {config.TRACES_DIR} to bundle.")

    loaded: list[dict] = []
    for trace_file in trace_files:
        file_cid = int(trace_file.stem)
        data = json.loads(trace_file.read_text(encoding="utf-8"))
        if data.get("cell_id") != file_cid:
            raise ValueError(
                f"Trace cell_id mismatch in {trace_file.name}: {data.get('cell_id')} != {file_cid}"
            )
        if data.get("dataset_version") != expected_version:
            raise ValueError(
                f"Stale trace version in {trace_file.name}: {data.get('dataset_version')} != {expected_version}"
            )
        if not data.get("execution_mode"):
            raise ValueError(f"Missing execution_mode in {trace_file.name}")
        wc = data.get("work_card") or {}
        if wc.get("dataset_version") and wc.get("dataset_version") != expected_version:
            raise ValueError(f"WorkCard version mismatch in {trace_file.name}")
        loaded.append(data)

    loaded.sort(key=lambda item: (int(item.get("rank", 9999)), int(item["cell_id"])))
    bundle = {str(item["cell_id"]): item for item in loaded}

    out_path = bundle_path or (config.BASE_DIR / "frontend" / "utils" / "traces_bundle.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(bundle, f, indent=2)
    print(f"[{time.strftime('%H:%M:%S')}] Synced {len(bundle)} validated traces -> {out_path} (version={expected_version})")
    return bundle


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Precompute or bundle top-N Hotspot Detective traces.")
    parser.add_argument("--top-n", type=int, default=config.TOP_HOTSPOTS_COUNT)
    parser.add_argument("--skip-frontend-bundle", action="store_true")
    parser.add_argument("--bundle-only", action="store_true")
    cli_args = parser.parse_args()
    if cli_args.bundle_only:
        sync_frontend_bundle_from_traces()
    else:
        precompute_all_traces(
            top_n=cli_args.top_n,
            update_frontend_bundle=not cli_args.skip_frontend_bundle,
        )

