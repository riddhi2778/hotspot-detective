"""eval/metrics.py - Quantitative evaluation and diagnostic metrics for Hotspot Detective.

Programmatically computes and verifies from active artifacts:
1. Study-area Ridge baseline model performance (random 5-fold CV, contiguous spatial CV,
   checkerboard spatial CV, fold scores, residual Moran's I, collinearity diagnostics).
2. Version-matched agent investigation statistics across priority cells with strict three-way
   hypothesis outcomes (supported, rejected, not_testable), rejection/untestable breakdowns,
   confounder SMD balance quality counts, and critic execution-mode breakdown.
3. Execution-mode-aware telemetry accounting from logs/calls.jsonl (separating actual live
   API tokens/costs from estimated offline emulator/fallback tokens).
4. Source provenance summary from data/provenance_report.json and domain contrast checks.
"""

import os
import sys
import json
import glob
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from scipy import stats

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from build_table import read_dataset_version
import config
from tools import fit_model

PARQUET_PATH = str(BASE_DIR / "cells.parquet")
PROVENANCE_PATH = str(BASE_DIR / "data" / "provenance_report.json")
TRACES_DIR = str(BASE_DIR / "traces")
CALLS_LOG = str(BASE_DIR / "logs" / "calls.jsonl")
REPORT_OUTPUT = str(BASE_DIR / "eval" / "metrics_report.json")


def evaluate_baseline_model(df: pd.DataFrame) -> Dict[str, Any]:
    """Evaluate leak-free random CV and spatial CV Ridge baseline model on the study-area grid."""
    output = fit_model(df)

    return {
        "study_area_label": output.study_area_label,
        "features": list(output.feature_importances.keys()),
        "n_cells": output.n_cells,
        "random_cv_method": "5-fold KFold with StandardScaler + RidgeCV inside each fold pipeline",
        "random_cv_r2": output.r2_score,
        "random_cv_mae_c": output.mae_c,
        "random_cv_r2_folds": output.random_cv_r2_folds,
        "random_cv_mae_folds": output.random_cv_mae_folds,
        "spatial_cv_method": output.spatial_cv_method,
        "contiguous_spatial_cv_r2": output.spatial_cv_r2,
        "contiguous_spatial_cv_mae_c": output.spatial_cv_mae_c,
        "contiguous_spatial_cv_r2_folds": output.spatial_cv_r2_folds,
        "contiguous_spatial_cv_mae_folds": output.spatial_cv_mae_folds,
        "checkerboard_spatial_cv_r2": output.spatial_checkerboard_cv_r2,
        "checkerboard_spatial_cv_mae_c": output.spatial_checkerboard_cv_mae_c,
        "checkerboard_spatial_cv_r2_folds": output.spatial_checkerboard_cv_r2_folds,
        "checkerboard_spatial_cv_mae_folds": output.spatial_checkerboard_cv_mae_folds,
        "residual_morans_i": output.residual_morans_i,
        "geographic_generalization_gap_r2": output.geographic_generalization_gap_r2,
        "feature_importances": output.feature_importances,
        "collinearity_and_spec_diagnostics": output.collinearity_and_spec_diagnostics,
        "study_area_baseline_stats": output.study_area_baseline_stats,
        "interpretation_notes": [
            "Geographic generalization under contiguous spatial blocking is substantially weaker than random 5-fold CV suggests due to spatial clustering of urban form and temperature.",
            "Significant positive residual spatial autocorrelation (Moran's I) remains, indicating omitted spatially varying drivers.",
            "Study-area metrics cover config.BBOX_WGS84 (Jaipur bounding box including peri-urban/agricultural cells), not an official municipal boundary.",
            "Ridge standardized coefficients and spatial-block bootstrap confidence intervals describe observational associations, not causal intervention forecasts.",
        ],
    }


def _classify_rejection_reason(reason: str) -> str:
    r = (reason or "").lower()
    if ("below policy threshold" in r or "below threshold" in r) and (
        "declustering" in r or "cluster p=" in r
    ):
        return (
            f"Below Effect Threshold (< {config.MIN_EFFECT_CELSIUS:.1f}°C) "
            f"& Fails 1 km Spatial Declustered Permutation (cluster p >= {config.MAX_P_VALUE})"
        )
    if ("below policy threshold" in r or "below threshold" in r) and (
        "not statistically significant" in r or "p=" in r
    ):
        return (
            f"Below Effect Threshold (< {config.MIN_EFFECT_CELSIUS:.1f}°C) "
            f"& Permutation p >= {config.MAX_P_VALUE}"
        )
    if "below policy threshold" in r or "below threshold" in r:
        return f"Observed Contrast Below Policy Threshold (< {config.MIN_EFFECT_CELSIUS:.1f}°C)"
    if "declustering" in r or "cluster p=" in r:
        return f"Fails 1 km Spatial Declustered Permutation (cluster p >= {config.MAX_P_VALUE})"
    if "not statistically significant" in r or "p=" in r:
        return f"Permutation Test p >= {config.MAX_P_VALUE} (Not Significant)"
    return "Failed Statistical Support Criteria"


def _classify_not_testable_reason(reason: str) -> str:
    r = (reason or "").lower()
    if "exogenous" in r or "topographic" in r or "dist_water_m" in r or "elev_m" in r:
        return "Exogenous / Fixed Topographic Control (Not Actionable Lever)"
    if "confounder balance" in r or "smd" in r:
        return "Post-Match Confounder Balance Prerequisite Failed (High |SMD|)"
    if "comparable areas" in r or "twins" in r or "minimum" in r or "sample" in r:
        return f"Insufficient Comparable Cells / Twins (N < {config.MIN_TWINS_COUNT})"
    if "cluster" in r:
        return "Insufficient Spatial Clusters for Declustered Inference"
    return "Other Prerequisite / Non-Testable Condition"


def evaluate_agent_traces(
    traces_dir: str = TRACES_DIR,
    expected_dataset_version: Optional[str] = None,
) -> Dict[str, Any]:
    """Programmatically aggregate trace outcomes with strict supported/rejected/not_testable separation."""
    trace_files = sorted(glob.glob(os.path.join(traces_dir, "*.json")))
    if not trace_files:
        return {"error": "No traces found. Run scripts/precompute_traces.py first."}

    total_cells = 0
    skipped_stale_traces = 0
    total_supported = 0
    total_rejected = 0
    total_not_testable = 0
    supported_effects: List[float] = []
    confidence_counts: Dict[str, int] = {}
    rejection_reasons: Dict[str, int] = {}
    not_testable_reasons: Dict[str, int] = {}
    balance_quality_counts: Dict[str, int] = {
        "good_max_smd_le_0_25": 0,
        "acceptable_max_smd_0_25_to_0_50": 0,
        "marginal_max_smd_0_50_to_1_00": 0,
        "failed_or_missing": 0,
    }
    critic_verdicts: Dict[str, int] = {"Agrees": 0, "Challenges": 0}
    critic_execution_modes: Dict[str, int] = {}
    agent_execution_modes: Dict[str, int] = {}
    step_counts: List[int] = []
    consistency_mismatches: List[str] = []

    for fpath in trace_files:
        with open(fpath, "r", encoding="utf-8") as f:
            t = json.load(f)

        if expected_dataset_version and t.get("dataset_version") != expected_dataset_version:
            skipped_stale_traces += 1
            continue

        total_cells += 1
        mode = t.get("execution_mode", "unknown")
        agent_execution_modes[mode] = agent_execution_modes.get(mode, 0) + 1

        timeline = t.get("timeline") or t.get("steps") or []
        step_counts.append(len(timeline))

        hypo_steps = [
            s for s in timeline
            if s.get("type") in ("hypothesis_test", "hypothesis") or "status" in s
        ]

        card = t.get("work_card") or t.get("final_work_card") or {}
        scs = card.get("supported_causes", [])
        rhs = card.get("rejected_hypotheses", [])
        nts = card.get("not_testable_hypotheses", [])

        step_sup = sum(1 for s in hypo_steps if s.get("status") == "supported")
        step_rej = sum(1 for s in hypo_steps if s.get("status") == "rejected")
        step_nt = sum(1 for s in hypo_steps if s.get("status") == "not_testable")

        if hypo_steps:
            if (step_sup, step_rej, step_nt) != (len(scs), len(rhs), len(nts)):
                consistency_mismatches.append(
                    f"cell_{t.get('cell_id')}: timeline=({step_sup},{step_rej},{step_nt}) vs card=({len(scs)},{len(rhs)},{len(nts)})"
                )
            for s in hypo_steps:
                status = s.get("status")
                if status == "supported":
                    total_supported += 1
                    if s.get("effect_c") is not None:
                        supported_effects.append(float(s["effect_c"]))
                elif status == "rejected":
                    total_rejected += 1
                elif status == "not_testable":
                    total_not_testable += 1

                if status in ("supported", "rejected"):
                    max_smd = s.get("max_abs_smd")
                    if max_smd is None or float(max_smd) > 1.0:
                        balance_quality_counts["failed_or_missing"] += 1
                    elif float(max_smd) <= 0.25:
                        balance_quality_counts["good_max_smd_le_0_25"] += 1
                    elif float(max_smd) <= 0.50:
                        balance_quality_counts["acceptable_max_smd_0_25_to_0_50"] += 1
                    else:
                        balance_quality_counts["marginal_max_smd_0_50_to_1_00"] += 1
        else:
            total_supported += len(scs)
            total_rejected += len(rhs)
            total_not_testable += len(nts)

        for sc in scs:
            if not hypo_steps and sc.get("effect_c") is not None:
                supported_effects.append(float(sc["effect_c"]))
            conf = sc.get("confidence", "Unknown")
            confidence_counts[conf] = confidence_counts.get(conf, 0) + 1

        for rh in rhs:
            key = _classify_rejection_reason(rh.get("reason", ""))
            rejection_reasons[key] = rejection_reasons.get(key, 0) + 1

        for nt in nts:
            key = _classify_not_testable_reason(nt.get("reason", ""))
            not_testable_reasons[key] = not_testable_reasons.get(key, 0) + 1

        crit = card.get("critic_result") or t.get("critic_review")
        if crit and isinstance(crit, dict):
            cmode = crit.get("execution_mode") or t.get("critic_execution_mode") or "not_recorded"
            for ev in crit.get("evaluations", []):
                v = ev.get("verdict", "Agrees")
                critic_verdicts[v] = critic_verdicts.get(v, 0) + 1
        elif t.get("critic_execution_mode"):
            cmode = t.get("critic_execution_mode")
        elif int(t.get("rank", 0) or 0) > config.CRITIC_TOP_CELLS_COUNT:
            cmode = f"not_run_rank_gt_{config.CRITIC_TOP_CELLS_COUNT}_cutoff"
        else:
            cmode = "not_recorded"
        critic_execution_modes[cmode] = critic_execution_modes.get(cmode, 0) + 1

    total_hypotheses = total_supported + total_rejected + total_not_testable
    total_testable = total_supported + total_rejected

    support_rate_all = round(total_supported / total_hypotheses, 4) if total_hypotheses > 0 else 0.0
    support_rate_testable = round(total_supported / total_testable, 4) if total_testable > 0 else 0.0
    rejection_rate_among_testable = (
        round(total_rejected / total_testable, 4) if total_testable > 0 else 0.0
    )
    untestable_rate_all = (
        round(total_not_testable / total_hypotheses, 4) if total_hypotheses > 0 else 0.0
    )

    mean_contrast_c = round(float(np.mean(supported_effects)), 4) if supported_effects else 0.0
    median_contrast_c = round(float(np.median(supported_effects)), 4) if supported_effects else 0.0

    return {
        "total_cells_investigated": total_cells,
        "skipped_stale_traces": skipped_stale_traces,
        "timeline_vs_work_card_mismatches": consistency_mismatches,
        "execution_modes": agent_execution_modes,
        "test_methodology": (
            "1,000-iteration Monte Carlo permutation test + 1 km spatial-cluster sensitivity "
            "+ confounder SMD balance prerequisites"
        ),
        "total_hypotheses_proposed": total_hypotheses,
        "total_testable_hypotheses": total_testable,
        "total_hypotheses_supported": total_supported,
        "total_hypotheses_rejected": total_rejected,
        "total_hypotheses_not_testable": total_not_testable,
        "support_rate_all": support_rate_all,
        "support_rate_among_testable": support_rate_testable,
        "rejection_rate_among_testable": rejection_rate_among_testable,
        "untestable_rate_all": untestable_rate_all,
        "rejection_reasons_breakdown": rejection_reasons,
        "not_testable_reasons_breakdown": not_testable_reasons,
        "balance_quality_across_tested_hypotheses": balance_quality_counts,
        "associated_contrast_c": {
            "mean": mean_contrast_c,
            "median": median_contrast_c,
            "min": round(float(np.min(supported_effects)), 4) if supported_effects else 0.0,
            "max": round(float(np.max(supported_effects)), 4) if supported_effects else 0.0,
            "interpretation": "Observed matched-cell temperature contrast in °C (association only, not verified causal cooling outcome).",
        },
        "confidence_distribution": confidence_counts,
        "critic_execution_modes": critic_execution_modes,
        "critic_second_opinion": critic_verdicts,
        "average_steps_per_cell": round(float(np.mean(step_counts)), 2) if step_counts else 0.0,
    }


def evaluate_telemetry_usage(calls_path: str = CALLS_LOG) -> Dict[str, Any]:
    """Aggregate token consumption, cost, and execution modes strictly separating live API vs estimated offline."""
    total_calls = 0
    calls_by_model: Dict[str, int] = {}
    calls_by_execution_mode: Dict[str, int] = {}
    actual_api_in = 0
    actual_api_out = 0
    estimated_offline_tokens = 0
    live_cost_usd = 0.0
    live_latencies: List[float] = []
    offline_latencies: List[float] = []

    if os.path.exists(calls_path):
        with open(calls_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue

                total_calls += 1
                m = rec.get("model", "unknown")
                calls_by_model[m] = calls_by_model.get(m, 0) + 1
                mode = rec.get("execution_mode") or "legacy_unverified"
                calls_by_execution_mode[mode] = calls_by_execution_mode.get(mode, 0) + 1

                is_live = (mode == "live_api") and (rec.get("is_live_api", True) is True)
                token_source = rec.get("token_source") or (
                    "api_usage" if is_live else "estimated_offline"
                )
                if is_live and token_source == "api_usage":
                    actual_api_in += int(rec.get("actual_api_input_tokens", rec.get("input_tokens", 0)) or 0)
                    actual_api_out += int(rec.get("actual_api_output_tokens", rec.get("output_tokens", 0)) or 0)
                    live_cost_usd += float(rec.get("cost_usd", 0.0) or 0.0)
                    if "latency_ms" in rec:
                        live_latencies.append(float(rec["latency_ms"]))
                else:
                    estimated_offline_tokens += int(
                        rec.get("estimated_tokens", rec.get("total_tokens", 0)) or 0
                    )
                    if "latency_ms" in rec:
                        offline_latencies.append(float(rec["latency_ms"]))

    live_calls = calls_by_execution_mode.get("live_api", 0)
    return {
        "total_calls": total_calls,
        "live_api_calls": live_calls,
        "offline_emulator_calls": calls_by_execution_mode.get("offline_emulator", 0),
        "simulated_fallback_calls": calls_by_execution_mode.get("simulated_fallback", 0),
        "other_or_legacy_calls": total_calls
        - live_calls
        - calls_by_execution_mode.get("offline_emulator", 0)
        - calls_by_execution_mode.get("simulated_fallback", 0),
        "calls_by_model": calls_by_model,
        "calls_by_execution_mode": calls_by_execution_mode,
        "actual_api_input_tokens": actual_api_in,
        "actual_api_output_tokens": actual_api_out,
        "actual_api_tokens": actual_api_in + actual_api_out,
        "estimated_offline_tokens": estimated_offline_tokens,
        "live_cost_usd": round(live_cost_usd, 6),
        "live_mean_latency_ms": round(float(np.mean(live_latencies)), 2) if live_latencies else None,
        "offline_mean_local_ms": round(float(np.mean(offline_latencies)), 2) if offline_latencies else 0.0,
        "telemetry_source": "logs/calls.jsonl" if total_calls > 0 else "none (no calls recorded)",
    }


def load_provenance_summary(provenance_path: str = PROVENANCE_PATH) -> Dict[str, Any]:
    """Load machine-readable satellite & supporting source metadata."""
    if not os.path.exists(provenance_path):
        return {"error": f"Provenance report not found at {provenance_path}"}
    with open(provenance_path, "r", encoding="utf-8") as f:
        prov = json.load(f)
    sources = prov.get("sources", {})
    landsat = sources.get("landsat_c2_l2", {})
    wc = sources.get("esa_worldcover", {})
    dem = sources.get("cop_dem_glo_30", {})
    wp = sources.get("worldpop", {})
    return {
        "data_mode": prov.get("data_mode"),
        "dataset_version": prov.get("dataset_version"),
        "generated_at_utc": prov.get("generated_at_utc"),
        "crs": prov.get("target_crs"),
        "cell_size_m": prov.get("cell_size_meters"),
        "total_cells_exported": prov.get("total_cells_exported"),
        "landsat_scene_count": len(landsat.get("scene_or_asset_ids", [])),
        "landsat_date_range_queried": landsat.get("date_range_queried"),
        "landsat_acquisition_range": [
            min(landsat.get("acquisition_dates", [])) if landsat.get("acquisition_dates") else None,
            max(landsat.get("acquisition_dates", [])) if landsat.get("acquisition_dates") else None,
        ],
        "supporting_historical_sources": {
            "esa_worldcover": {
                "collection": wc.get("collection_or_product"),
                "scene_or_asset_ids": wc.get("scene_or_asset_ids", []),
                "temporal_coverage_periods": wc.get("temporal_coverage_periods"),
                "product_release_dates": wc.get("product_release_dates"),
                "contemporary_with_2026_lst": False,
            },
            "cop_dem_glo_30": {
                "collection": dem.get("collection_or_product"),
                "scene_or_asset_ids": dem.get("scene_or_asset_ids", []),
                "product_release_dates": dem.get("product_release_dates"),
                "contemporary_with_2026_lst": False,
            },
            "worldpop": {
                "product": wp.get("collection_or_product"),
                "reference_year": wp.get("reference_year"),
                "contemporary_with_2026_lst": False,
            },
        },
        "quality_validation": prov.get("quality_validation", {}),
    }


def evaluate_domain_sanity_checks(df: pd.DataFrame) -> Dict[str, Any]:
    """Observational check: highest-tree cells vs highest-built cells in observed LST."""
    tree_col = "tree_frac" if "tree_frac" in df.columns else "tree_fraction"
    built_col = "built_frac" if "built_frac" in df.columns else "built_fraction"
    lst_col = "lst_c" if "lst_c" in df.columns else "observed_lst_c"

    high_trees = df.nlargest(100, tree_col)[lst_col]
    high_built = df.nlargest(100, built_col)[lst_col]

    tree_mean_lst = float(high_trees.mean())
    built_mean_lst = float(high_built.mean())
    delta_lst = built_mean_lst - tree_mean_lst

    t_stat, p_val = stats.ttest_ind(high_built, high_trees, equal_var=False)
    passed = bool(delta_lst > 1.0 and p_val < 0.001)

    return {
        "sample_size_per_group": 100,
        "high_tree_cells_mean_lst_c": round(tree_mean_lst, 2),
        "high_built_cells_mean_lst_c": round(built_mean_lst, 2),
        "temperature_gap_c": round(delta_lst, 2),
        "t_statistic": round(float(t_stat), 4),
        "p_value": float(p_val),
        "sanity_check_passed": passed,
        "note": (
            "Observational temperature contrast across land-cover extremes; does not imply "
            "isolated causality (omitted cropland/shrubland classes 20/40 are warmer in Apr-Jun imagery)."
        ),
    }


def run_full_evaluation() -> Dict[str, Any]:
    print("=" * 70)
    print("HOTSPOT DETECTIVE - QUANTITATIVE EVALUATION & BENCHMARK REPORT")
    print("=" * 70)

    os.makedirs("eval", exist_ok=True)

    df = pd.read_parquet(PARQUET_PATH)
    dataset_version = read_dataset_version(Path(PARQUET_PATH))
    data_mode = str(df["data_mode"].iloc[0]) if "data_mode" in df.columns and len(df) > 0 else "unknown"
    print(f"[1/5] Evaluated dataset ({dataset_version}, mode={data_mode}): {len(df):,} grid cells in Jaipur bounding box.")

    baseline_metrics = evaluate_baseline_model(df)
    print(
        f"      Random 5-fold CV R^2={baseline_metrics['random_cv_r2']:.4f} (MAE={baseline_metrics['random_cv_mae_c']:.3f}°C) | "
        f"Contiguous Spatial CV R^2={baseline_metrics['contiguous_spatial_cv_r2']:.4f} (MAE={baseline_metrics['contiguous_spatial_cv_mae_c']:.3f}°C) | "
        f"Checkerboard Spatial CV R^2={baseline_metrics['checkerboard_spatial_cv_r2']:.4f} | "
        f"Moran's I={baseline_metrics['residual_morans_i']:.4f}"
    )

    agent_metrics = evaluate_agent_traces(expected_dataset_version=dataset_version)
    print(f"[2/5] Agent Traces: {agent_metrics['total_cells_investigated']} version-matched priority cells.")
    print(f"      Outcomes: supported={agent_metrics['total_hypotheses_supported']}, "
          f"rejected={agent_metrics['total_hypotheses_rejected']}, "
          f"not_testable={agent_metrics['total_hypotheses_not_testable']} "
          f"(total={agent_metrics['total_hypotheses_proposed']})")
    print(f"      Rates: support_all={agent_metrics['support_rate_all']*100:.1f}%, "
          f"rejection_among_testable={agent_metrics['rejection_rate_among_testable']*100:.1f}%, "
          f"untestable_all={agent_metrics['untestable_rate_all']*100:.1f}%")
    print(f"      Critic modes: {agent_metrics['critic_execution_modes']} | verdicts: {agent_metrics['critic_second_opinion']}")

    telemetry_metrics = evaluate_telemetry_usage()
    print(
        f"[3/5] Telemetry: {telemetry_metrics['total_calls']} calls "
        f"(live_api={telemetry_metrics['live_api_calls']}, emulator={telemetry_metrics['offline_emulator_calls']}, "
        f"fallback={telemetry_metrics['simulated_fallback_calls']}) | "
        f"actual_api_tokens={telemetry_metrics['actual_api_tokens']:,}, "
        f"estimated_offline_tokens={telemetry_metrics['estimated_offline_tokens']:,} | "
        f"live_cost=${telemetry_metrics['live_cost_usd']:.4f}"
    )

    provenance_summary = load_provenance_summary()
    print(f"[4/5] Provenance: {provenance_summary.get('landsat_scene_count')} Landsat scenes "
          f"({provenance_summary.get('landsat_acquisition_range')})")

    sanity_metrics = evaluate_domain_sanity_checks(df)
    print(f"[5/5] Land-Cover Contrast: Built ({sanity_metrics['high_built_cells_mean_lst_c']}°C) vs Trees ({sanity_metrics['high_tree_cells_mean_lst_c']}°C) -> +{sanity_metrics['temperature_gap_c']}°C")

    full_report = {
        "dataset_version": dataset_version,
        "data_mode": data_mode,
        "dataset_size": len(df),
        "provenance_summary": provenance_summary,
        "baseline_model": baseline_metrics,
        "agent_performance": agent_metrics,
        "telemetry_usage": telemetry_metrics,
        "domain_sanity_check": sanity_metrics,
    }

    with open(REPORT_OUTPUT, "w", encoding="utf-8") as f:
        json.dump(full_report, f, indent=2)

    print("=" * 70)
    print(f"Report saved successfully to {REPORT_OUTPUT}")
    print("=" * 70)
    return full_report


if __name__ == "__main__":
    run_full_evaluation()
