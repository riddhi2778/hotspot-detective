"""
Unit tests for deterministic analysis tools (tools.py)
Validates baseline model, cell evidence retrieval, twin search, and counterfactual hypothesis testing.
Includes the required acceptance test: Planted true cause passes and decoy feature is rejected.
"""

import pytest
import numpy as np
import pandas as pd

import config
import tools
from schemas import (
    WorkCard,
    SupportedCause,
    RejectedHypothesis,
    NotTestableHypothesis,
)

def test_fit_model_and_evidence():
    """Verify fit_model computes R², MAE, and stores valid additive contributions."""
    fit_res = tools.fit_model()
    assert fit_res.call_id.startswith("call_")
    assert fit_res.n_cells == 11312
    assert fit_res.r2_score > 0.40
    assert fit_res.mae_c < 2.5

    # Test get_cell_evidence for a sample cell
    sample_id = 500
    ev = tools.get_cell_evidence(sample_id)
    assert ev.cell_id == sample_id
    assert ev.call_id in tools.REGISTRY._history
    assert len(ev.features) == len(tools.FEATURE_COLUMNS)
    assert 0.0 <= ev.features["built_frac"].percentile <= 100.0

def test_find_twins():
    """Verify find_twins locates k nearest cells on matched covariates."""
    sample_id = 250
    twins_out = tools.find_twins(
        cell_id=sample_id,
        match_on=["built_frac", "elev_m"],
        k=12
    )
    assert twins_out.k == 12
    assert len(twins_out.twin_cell_ids) == 12
    assert sample_id not in twins_out.twin_cell_ids
    assert twins_out.call_id.startswith("call_")
    assert twins_out.twins_std_lst_c >= 0.0

def test_synthetic_planted_cause_vs_decoy_acceptance():
    """
    CRITICAL ACCEPTANCE TEST:
    On synthetic data where the true data-generating process is known:
    - Planted True Cause: tree_frac strongly cools (-9.0°C * tree_frac).
    - Decoy Feature: grass_frac has 0.0 effect on heat.
    The twin test must SUPPORT the planted cause and REJECT the decoy feature.
    """
    np.random.seed(42)
    n_samples = 400

    # Covariates
    built_frac = np.random.uniform(0.1, 0.8, n_samples)
    elev_m = np.random.uniform(380, 500, n_samples)
    bare_frac = np.random.uniform(0.05, 0.4, n_samples)
    water_frac = np.full(n_samples, 0.01)
    dist_water_m = np.random.uniform(500, 5000, n_samples)

    # Tested features:
    # 1. Planted true cause (trees): strongly decreases heat
    tree_frac = np.random.uniform(0.02, 0.50, n_samples)
    # 2. Decoy feature (grass): purely noise, zero true effect on heat
    grass_frac = np.random.uniform(0.02, 0.35, n_samples)

    ndvi = tree_frac * 0.6 + grass_frac * 0.2 - built_frac * 0.1

    # True heat equation: only built, bare, and trees drive temperature
    base_heat = 43.0
    lst_c = (
        base_heat
        + 4.0 * built_frac
        + 3.5 * bare_frac
        - 10.0 * tree_frac           # True causal effect: 10°C cooling for full canopy
        + 0.0 * grass_frac           # Decoy: exact zero effect
        + np.random.normal(0, 0.35, n_samples)
    )

    synth_df = pd.DataFrame({
        "cell_id": np.arange(n_samples),
        "centroid_lon": np.linspace(75.7, 75.9, n_samples),
        "centroid_lat": np.linspace(26.8, 27.0, n_samples),
        "built_frac": built_frac,
        "bare_frac": bare_frac,
        "tree_frac": tree_frac,
        "grass_frac": grass_frac,
        "water_frac": water_frac,
        "elev_m": elev_m,
        "dist_water_m": dist_water_m,
        "ndvi": ndvi,
        "lst_c": lst_c,
        "pop": np.random.uniform(500, 5000, n_samples),
    })

    # Fit tools on synthetic dataset
    tools.fit_model(df=synth_df)

    # Pick a target hot cell: very low trees (0.03), average built (0.45)
    hot_candidates = synth_df[(synth_df["tree_frac"] < 0.05) & (synth_df["built_frac"] > 0.40)]
    target_id = int(hot_candidates.iloc[0]["cell_id"])

    # Test 1: Planted True Cause ("tree_frac", direction="lower")
    true_test = tools.test_hypothesis(
        cell_id=target_id,
        feature="tree_frac",
        direction="lower"
    )
    # Must be statistically supported: twins with more trees are cooler
    assert true_test.supported is True, (
        f"Planted true cause was not supported! effect={true_test.effect_c}, p={true_test.p_value}, reason={true_test.reason}"
    )
    assert true_test.effect_c >= config.MIN_EFFECT_CELSIUS
    assert true_test.p_value < config.MAX_P_VALUE
    assert true_test.n_twins >= config.MIN_TWINS_COUNT

    # Test 2: Decoy Feature ("grass_frac", direction="lower")
    decoy_test = tools.test_hypothesis(
        cell_id=target_id,
        feature="grass_frac",
        direction="lower"
    )
    # Must be REJECTED: twins with different grass are not significantly cooler
    assert decoy_test.supported is False, (
        f"Decoy feature was mistakenly supported! effect={decoy_test.effect_c}, p={decoy_test.p_value}"
    )
    assert ("below policy threshold" in decoy_test.reason or "not statistically significant" in decoy_test.reason)

def test_work_card_validator_and_confidence():
    """Verify that validator overrides hallucinated numbers and sets code confidence."""
    # Reset model on real data
    tools.MODEL_MANAGER.df = None
    tools.fit_model()

    target_cell_id = 120
    test_result = tools.test_hypothesis(target_cell_id, "tree_frac", "lower")

    # Construct a draft work card with hallucinated numbers from model
    draft_card = WorkCard(
        cell_id=target_cell_id,
        centroid=(75.8, 26.9),
        observed_heat=49.0,
        excess_heat=3.5,
        population=12000,
        supported_causes=[
            SupportedCause(
                feature="tree_frac",
                effect_c=99.9, # Hallucinated number
                p_value=0.000001, # Hallucinated p-value
                n_twins=999, # Hallucinated twin count
                cited_call_ids=[test_result.call_id],
                confidence="ArbitraryModelConfidence",
            )
        ] if test_result.supported else [],
        rejected_hypotheses=[
            RejectedHypothesis(
                feature="tree_frac",
                reason="Failed",
                cited_call_ids=[test_result.call_id]
            )
        ] if not test_result.supported else [],
        fix_options=[],
    )

    is_valid, errors, validated_card = tools.validate_and_correct_work_card(draft_card)
    assert is_valid is True

    if test_result.supported:
        sc = validated_card.supported_causes[0]
        # Verified that hallucinated numbers were overwritten with tool ground truth
        assert sc.effect_c == test_result.effect_c
        assert sc.p_value == test_result.p_value
        assert sc.n_twins == test_result.n_twins
        # Confidence must be code-assigned ("High", "Medium", or "Low")
        assert sc.confidence in ["High", "Medium", "Low"]
        # Code-enforced policy intervention attached
        assert len(validated_card.fix_options) > 0
        assert "Urban Canopy Expansion" in validated_card.fix_options[0].intervention


def test_fit_model_recomputes_baseline_overriding_stale_columns():
    """Old calibrated baseline_lst_c/excess_lst_c columns must never override Ridge model predictions."""
    df = pd.read_parquet(config.CELLS_PARQUET_PATH).head(250).copy()
    df["baseline_lst_c"] = 48.19
    df["excess_lst_c"] = (df["lst_c"] - 48.19).round(2)

    tools.fit_model(df=df)
    out_df = tools.MODEL_MANAGER.df
    assert out_df["baseline_lst_c"].nunique() > 10
    assert np.allclose(out_df["baseline_lst_c"], out_df["model_predicted_lst_c"])
    assert np.allclose(out_df["excess_lst_c"], (out_df["lst_c"] - out_df["model_predicted_lst_c"]).round(2))
    assert np.allclose(out_df["excess_over_median_c"], (out_df["lst_c"] - tools.MODEL_MANAGER.city_median_lst).round(2))


def test_permutation_test_balance_and_no_global_seed_mutation():
    """Verify permutation method metadata, confounder SMD diagnostics, and local RNG isolation."""
    tools.MODEL_MANAGER.df = None
    tools.fit_model()

    res = tools.test_hypothesis(120, "tree_frac", "lower")
    assert res.test_method == "monte_carlo_permutation"
    assert res.confounder_balance_smd is not None
    expected_covs = {f for f in tools.FEATURE_COLUMNS if f not in ("tree_frac", "ndvi")}
    assert set(res.confounder_balance_smd.keys()) == expected_covs
    assert res.max_abs_smd is not None and res.max_abs_smd >= 0.0
    mean_smd = float(np.mean(list(res.confounder_balance_smd.values())))
    assert res.balance_passed == ((res.max_abs_smd <= 1.0) and (round(mean_smd, 3) <= 0.50))

    # Ensure estimate_effect does not mutate numpy global RNG state
    np.random.seed(999)
    expected_next = np.random.random()
    np.random.seed(999)
    est = tools.estimate_effect("tree_frac", 0.1)
    actual_next = np.random.random()
    assert actual_next == expected_next
    assert est.label == "observational_association"
    assert est.ci_95_low <= est.ci_95_high


def test_hypothesis_outcome_classification_three_states():
    """Verify supported, rejected, and not_testable (exogenous, insufficient twins, failed balance) are strictly separated."""
    rng = np.random.default_rng(77)
    n = 300
    built = rng.uniform(0.1, 0.8, n)
    elev = rng.uniform(350, 500, n)
    bare = rng.uniform(0.05, 0.4, n)
    tree = rng.uniform(0.02, 0.5, n)
    grass = rng.uniform(0.02, 0.35, n)
    water = np.full(n, 0.01)
    dist_w = rng.uniform(200, 4000, n)
    ndvi = 0.5 * tree + 0.15 * grass - 0.1 * built
    lst = 42.0 + 4.5 * built + 3.0 * bare - 10.0 * tree + rng.normal(0, 0.3, n)

    df = pd.DataFrame({
        "cell_id": np.arange(n),
        "centroid_lon": np.linspace(75.7, 75.9, n),
        "centroid_lat": np.linspace(26.8, 27.0, n),
        "built_frac": built,
        "bare_frac": bare,
        "tree_frac": tree,
        "grass_frac": grass,
        "water_frac": water,
        "elev_m": elev,
        "dist_water_m": dist_w,
        "ndvi": ndvi,
        "lst_c": lst,
        "pop": rng.uniform(100, 1000, n),
    })
    tools.fit_model(df=df)
    target_id = int(df[(df["tree_frac"] < 0.06) & (df["built_frac"] > 0.35)].iloc[0]["cell_id"])

    # 1. Supported
    res_sup = tools.test_hypothesis(target_id, "tree_frac", "lower")
    assert res_sup.status == "supported"
    assert res_sup.supported is True

    # 2. Rejected (balanced test on zero-effect decoy)
    res_rej = tools.test_hypothesis(target_id, "grass_frac", "lower")
    assert res_rej.status == "rejected"
    assert res_rej.supported is False
    assert res_rej.balance_passed is True

    # 3. Not testable: exogenous control (unavailable/not-computed semantics)
    res_ctrl = tools.test_hypothesis(target_id, "dist_water_m", "higher")
    assert res_ctrl.status == "not_testable"
    assert res_ctrl.supported is False
    assert res_ctrl.is_measured is False
    assert res_ctrl.effect_c is None
    assert res_ctrl.p_value is None

    # 4. Not testable: insufficient contrasting observations (constant water_frac)
    res_insuff = tools.test_hypothesis(target_id, "water_frac", "lower")
    assert res_insuff.status == "not_testable"
    assert res_insuff.supported is False
    assert res_insuff.is_measured is False
    assert res_insuff.effect_c is None
    assert res_insuff.p_value is None

    # 5. Not testable: failed covariate balance prerequisite (max |SMD| > 1.0)
    df_conf = df.copy()
    low_bare = df_conf["bare_frac"] <= 0.22
    df_conf.loc[low_bare, "built_frac"] = rng.uniform(0.05, 0.15, int(low_bare.sum()))
    df_conf.loc[~low_bare, "built_frac"] = rng.uniform(0.70, 0.85, int((~low_bare).sum()))
    df_conf.loc[low_bare, "elev_m"] = rng.uniform(320, 350, int(low_bare.sum()))
    df_conf.loc[~low_bare, "elev_m"] = rng.uniform(470, 510, int((~low_bare).sum()))
    tools.fit_model(df=df_conf)
    cid_conf = int(df_conf[(df_conf["bare_frac"] >= 0.23) & (df_conf["bare_frac"] <= 0.27)].iloc[0]["cell_id"])
    res_unbal = tools.test_hypothesis(cid_conf, "bare_frac", "higher")
    assert res_unbal.n_twins >= config.MIN_TWINS_COUNT
    assert res_unbal.balance_passed is False
    assert res_unbal.balance_quality == "poor_incomparable"
    assert res_unbal.status == "not_testable"
    assert res_unbal.supported is False
    assert res_unbal.is_measured is False
    assert res_unbal.effect_c is None
    assert res_unbal.p_value is None

    # 6. Not testable: missing/NaN target value
    df_nan = df.copy()
    df_nan.loc[df_nan["cell_id"] == target_id, "bare_frac"] = np.nan
    tools.MODEL_MANAGER.df = df_nan
    res_nan = tools.test_hypothesis(target_id, "bare_frac", "higher")
    assert res_nan.status == "not_testable"
    assert res_nan.supported is False
    assert res_nan.is_measured is False
    assert res_nan.effect_c is None
    assert res_nan.p_value is None

    # 7. Not testable: insufficient spatially independent 1 km clusters (< 3 clusters)
    df_clust = df.copy()
    # Collapse all coordinates into a single tiny 200m x 200m square -> only 1 cluster
    df_clust["centroid_lon"] = 75.75 + rng.uniform(0.0, 0.001, n)
    df_clust["centroid_lat"] = 26.85 + rng.uniform(0.0, 0.001, n)
    tools.fit_model(df=df_clust)
    res_clust = tools.test_hypothesis(target_id, "tree_frac", "lower")
    assert res_clust.n_spatial_clusters_twins is not None and res_clust.n_spatial_clusters_twins < config.MIN_SPATIAL_CLUSTERS
    assert res_clust.status == "not_testable"
    assert res_clust.is_measured is False
    assert res_clust.effect_c is None
    assert res_clust.p_value is None


def test_work_card_validation_negative_cases():
    """Validator must reject fabricated call_ids, wrong cells/features/statuses, and model-invented reasons."""
    tools.MODEL_MANAGER.df = None
    tools.fit_model()

    ev_120 = tools.get_cell_evidence(120)
    sup_120 = tools.test_hypothesis(120, "tree_frac", "lower")
    assert sup_120.status == "supported"
    nt_120 = tools.test_hypothesis(120, "dist_water_m", "higher")
    assert nt_120.status == "not_testable"
    other_cell = tools.test_hypothesis(500, "tree_frac", "lower")

    # Negative case A: fabricated call_id + unrelated non-test tool call + mismatched feature + wrong cell_id + status confusion
    bad_card = WorkCard(
        cell_id=120,
        centroid=(75.8, 26.9),
        observed_heat=49.0,
        excess_heat=3.0,
        supported_causes=[
            SupportedCause(
                feature="tree_frac", effect_c=5.0, p_value=0.001, n_twins=20,
                cited_call_ids=["call_fabricated_999"], confidence="High"
            ),
            SupportedCause(
                feature="tree_frac", effect_c=5.0, p_value=0.001, n_twins=20,
                cited_call_ids=[ev_120.call_id], confidence="High"
            ),
            SupportedCause(
                feature="tree_frac", effect_c=5.0, p_value=0.001, n_twins=20,
                cited_call_ids=[other_cell.call_id], confidence="High"
            ),
            SupportedCause(
                feature="built_frac", effect_c=5.0, p_value=0.001, n_twins=20,
                cited_call_ids=[sup_120.call_id], confidence="High"
            ),
        ],
        rejected_hypotheses=[
            RejectedHypothesis(
                feature="dist_water_m",
                reason="Model invented rejection reason",
                cited_call_ids=[nt_120.call_id],  # not_testable illegally placed in rejected
            ),
            RejectedHypothesis(
                feature="bare_frac",
                reason="Invented fake rejection",
                cited_call_ids=["call_fake_reject"],
            ),
        ],
        not_testable_hypotheses=[
            NotTestableHypothesis(
                feature="dist_water_m",
                reason="Model-invented reason that must be overwritten",
                cited_call_ids=[nt_120.call_id],
            ),
        ],
        fix_options=[],
    )

    is_valid, errors, validated = tools.validate_and_correct_work_card(bad_card)
    assert is_valid is False
    assert len(errors) == 6
    # All invalid/unsupported/misclassified claims were dropped rather than silently kept
    assert validated.supported_causes == []
    assert validated.rejected_hypotheses == []
    # Valid not_testable claim survived AND its model-invented reason was overwritten by code reason
    assert len(validated.not_testable_hypotheses) == 1
    assert validated.not_testable_hypotheses[0].reason == nt_120.reason
    assert validated.evidence_validated is False
    assert len(validated.validation_errors) == 6


def test_spatial_cv_morans_i_and_collinearity_diagnostics():
    """Verify spatial CV fold reporting, Moran's I spatial autocorrelation, study-area stats, and omitted WorldCover specs."""
    tools.MODEL_MANAGER.df = None
    fit_out = tools.fit_model()

    assert len(fit_out.random_cv_r2_folds) == 5
    assert len(fit_out.random_cv_mae_folds) == 5
    assert len(fit_out.spatial_cv_r2_folds) == 5
    assert len(fit_out.spatial_cv_mae_folds) == 5
    assert len(fit_out.spatial_checkerboard_cv_r2_folds) == 5
    assert fit_out.spatial_cv_r2 is not None
    assert fit_out.spatial_cv_mae_c is not None
    assert fit_out.geographic_generalization_gap_r2 is not None
    assert fit_out.spatial_cv_r2 < fit_out.r2_score
    assert fit_out.geographic_generalization_gap_r2 > 0.0
    assert fit_out.residual_morans_i is not None and fit_out.residual_morans_i > 0.3

    diag = fit_out.collinearity_and_spec_diagnostics
    assert "feature_vifs" in diag
    assert "unmodeled_wc_frac_summary" in diag
    assert diag["unmodeled_wc_frac_summary"]["mean"] > 0.25
    specs = diag["specification_comparison"]
    assert "baseline_8_features" in specs
    assert "with_unmodeled_wc_frac" in specs
    assert "built_as_omitted_reference" in specs
    assert "urban_subset_pop_ge_300" in specs
    assert fit_out.study_area_baseline_stats["n_cells"] == 11312
    assert "urban_pop_ge_300_median_lst_c" in fit_out.study_area_baseline_stats


def test_estimate_effect_consistency_and_spatial_bootstrap():
    """Verify point estimate and CI use consistent Ridge estimator + spatial block bootstrap without leakage or global seed mutation."""
    tools.MODEL_MANAGER.df = None
    tools.fit_model()

    np.random.seed(777)
    expected_rand = np.random.random()
    np.random.seed(777)

    est = tools.estimate_effect("tree_frac", 0.1)
    assert np.random.random() == expected_rand
    assert est.label == "observational_association"
    assert "Ridge" in est.estimator_method
    assert "spatial block bootstrap" in est.uncertainty_method
    assert est.n_spatial_blocks >= 4
    assert est.ci_95_low <= est.association_effect_c <= est.ci_95_high

    # Verify noise-only dataset yields CV R² near zero (confirming no preprocessing/hyperparameter leakage)
    rng = np.random.default_rng(99)
    n_noise = 200
    noise_df = pd.DataFrame({f: rng.normal(size=n_noise) for f in tools.FEATURE_COLUMNS})
    noise_df["cell_id"] = np.arange(n_noise)
    noise_df["centroid_lon"] = rng.uniform(75.7, 75.9, n_noise)
    noise_df["centroid_lat"] = rng.uniform(26.8, 27.0, n_noise)
    noise_df["lst_c"] = rng.normal(45.0, 2.0, n_noise)
    noise_df["pop"] = rng.uniform(100, 1000, n_noise)
    noise_fit = tools.fit_model(df=noise_df)
    assert noise_fit.r2_score < 0.05
    assert noise_fit.spatial_cv_r2 is not None and noise_fit.spatial_cv_r2 < 0.05

    # Verify negative built_frac coefficient stays faithfully preserved without manual overriding
    tools.MODEL_MANAGER.df = None
    real_fit = tools.fit_model()
    assert real_fit.feature_importances["built_frac"] < 0.0

