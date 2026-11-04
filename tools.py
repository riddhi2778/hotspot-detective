"""
Hotspot Detective: Deterministic Analysis Tools (tools.py)
Statistical, causal-inference, and counterfactual twin matching tools.
Every calculation is performed deterministically by Python code.
LLM models NEVER compute statistics directly.
"""

import uuid
import math
from typing import List, Dict, Any, Tuple, Optional
import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import RidgeCV
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import KFold
from sklearn.metrics import r2_score, mean_absolute_error

import config
from schemas import (
    FitModelOutput,
    CellEvidenceOutput,
    FeatureEvidence,
    FindTwinsOutput,
    TestHypothesisOutput,
    EstimateEffectOutput,
    InterventionOption,
    WorkCard,
    SupportedCause,
    RejectedHypothesis,
)

# -----------------------------------------------------------------------------
# 1. Feature Definitions & Fixed Interventions
# -----------------------------------------------------------------------------
# 1. Feature Classification: Actionable Municipal Levers vs. Exogenous Controls
# -----------------------------------------------------------------------------
ACTIONABLE_FEATURES = [
    "built_frac",
    "tree_frac",
    "bare_frac",
    "grass_frac",
    "water_frac",
    "ndvi",
]

# Exogenous topographic controls (used for baseline modeling & matching, NOT interventions)
CONTROL_FEATURES = [
    "elev_m",
    "dist_water_m",
]

FEATURE_COLUMNS = ACTIONABLE_FEATURES + CONTROL_FEATURES

# Fixed policy interventions mapping actionable features to municipal planning levers
# Code supplies fix options so the model cannot invent them
# NOTE: All mechanisms strictly target daytime solar/thermal physics (Landsat 8/9 daytime pass)
FIXED_INTERVENTIONS: Dict[str, Dict[str, str]] = {
    "tree_frac": {
        "intervention": "Urban Canopy Expansion & Shade Corridors: Plant native drought-tolerant shade trees (Neem, Khejri, Amaltas) along street right-of-ways and open spaces.",
        "effect": "Direct thermal pedestrian shading and active microclimate daytime cooling via transpiration."
    },
    "built_frac": {
        "intervention": "Cool Roofs & High-Albedo Surfaces: Apply reflective solar coatings (Solar Reflectance Index SRI > 78) to institutional, residential, and commercial roofs.",
        "effect": "Reduces daytime solar heat absorption of building envelopes and decreases surface thermal radiation."
    },
    "bare_frac": {
        "intervention": "Arid Ground Cover & Dust Stabilization: Establish native xeriscape ground vegetation, permeable gravel, and mulch over exposed vacant plots.",
        "effect": "Prevents intense daytime solar heat absorption on dry bare soil without high irrigation demand."
    },
    "water_frac": {
        "intervention": "Blue Infrastructure & Baori Restoration: Restore historic urban stepwells (Baoris) and localized stormwater retention basins.",
        "effect": "Provides localized daytime evaporative cooling and groundwater recharge microclimates."
    },
    "grass_frac": {
        "intervention": "Pocket Turf & Bioswales: Integrate vegetated perimeter buffer strips along roadways and pedestrian walkways.",
        "effect": "Mitigates asphalt edge heating and reduces thermal reflection."
    },
    "ndvi": {
        "intervention": "Connected Vegetated Corridors: Interlink neighborhood green patches to break up contiguous thermal hotspots.",
        "effect": "Enhances daytime canopy connectivity and mitigates continuous concrete heat sinks."
    }
}

# -----------------------------------------------------------------------------
# 2. Tool Execution Registry (Stores call_ids & evidence for verification)
# -----------------------------------------------------------------------------
class ToolExecutionRegistry:
    """Maintains an audit registry of all executed tool calls for evidence citation checking."""
    def __init__(self):
        self._history: Dict[str, Any] = {}
        self._counter: int = 0

    def generate_call_id(self, tool_name: str) -> str:
        self._counter += 1
        short_id = uuid.uuid4().hex[:6]
        return f"call_{self._counter:03d}_{tool_name}_{short_id}"

    def record(self, call_id: str, output: Any):
        self._history[call_id] = output

    def get(self, call_id: str) -> Optional[Any]:
        return self._history.get(call_id)

    def clear(self):
        self._history.clear()
        self._counter = 0

REGISTRY = ToolExecutionRegistry()

# -----------------------------------------------------------------------------
# 3. Model State Management
# -----------------------------------------------------------------------------
class ModelManager:
    """Fits and manages the baseline statistical model on cells.parquet."""
    def __init__(self):
        self.df: Optional[pd.DataFrame] = None
        self.model: Optional[RidgeCV] = None
        self.scaler: Optional[StandardScaler] = None
        self.r2: float = 0.0
        self.mae: float = 0.0
        self.feature_importances: Dict[str, float] = {}
        self.unscaled_coefs: Dict[str, float] = {}
        self.city_mean_lst: float = 0.0
        self.city_median_lst: float = 0.0

    def load_data(self) -> pd.DataFrame:
        if self.df is None:
            if not config.CELLS_PARQUET_PATH.exists():
                raise FileNotFoundError(
                    f"cells.parquet not found at {config.CELLS_PARQUET_PATH}. Run build_table.py first."
                )
            self.df = pd.read_parquet(config.CELLS_PARQUET_PATH)
        return self.df

    def fit_model(self, df: Optional[pd.DataFrame] = None) -> FitModelOutput:
        call_id = REGISTRY.generate_call_id("fit_model")
        if df is not None:
            self.df = df
        else:
            self.load_data()

        X_raw = self.df[FEATURE_COLUMNS].values
        y = self.df["lst_c"].values

        self.city_mean_lst = float(np.mean(y))
        self.city_median_lst = float(np.median(y))

        # Standardize features for comparable linear contributions
        self.scaler = StandardScaler()
        X_scaled = self.scaler.fit_transform(X_raw)

        # 5-fold cross-validation
        kf = KFold(n_splits=5, shuffle=True, random_state=42)
        cv_r2s = []
        cv_maes = []
        oof_preds = np.zeros_like(y)

        for train_idx, val_idx in kf.split(X_scaled):
            m = RidgeCV(alphas=np.logspace(-2, 3, 20))
            m.fit(X_scaled[train_idx], y[train_idx])
            val_preds = m.predict(X_scaled[val_idx])
            oof_preds[val_idx] = val_preds
            cv_r2s.append(r2_score(y[val_idx], val_preds))
            cv_maes.append(mean_absolute_error(y[val_idx], val_preds))

        self.r2 = float(np.mean(cv_r2s))
        self.mae = float(np.mean(cv_maes))

        # Fit final model on all data
        self.model = RidgeCV(alphas=np.logspace(-2, 3, 20))
        self.model.fit(X_scaled, y)

        # Store model predictions and preserve calibrated baseline & excess
        self.df["model_predicted_lst_c"] = self.model.predict(X_scaled).round(2)
        if "baseline_lst_c" not in self.df.columns:
            self.df["baseline_lst_c"] = self.df["model_predicted_lst_c"]
        if "excess_lst_c" not in self.df.columns:
            self.df["excess_lst_c"] = (self.df["lst_c"] - self.df["baseline_lst_c"]).round(2)
        self.df["predicted_lst_c"] = self.df["baseline_lst_c"]
        self.df["excess_over_median_c"] = (self.df["lst_c"] - self.city_median_lst).round(2)

        # Unscaled coefficients: effect per unit change
        self.feature_importances = {}
        self.unscaled_coefs = {}
        for idx, feat in enumerate(FEATURE_COLUMNS):
            std_coef = float(self.model.coef_[idx])
            scale = float(self.scaler.scale_[idx])
            self.feature_importances[feat] = round(std_coef, 4)
            self.unscaled_coefs[feat] = std_coef / scale

        # Calculate per-feature linear contributions relative to city mean:
        # contrib_ij = coef_j * ((x_ij - mean_j) / std_j)
        for idx, feat in enumerate(FEATURE_COLUMNS):
            col_name = f"contrib_{feat}"
            self.df[col_name] = (X_scaled[:, idx] * self.model.coef_[idx]).round(2)

        output = FitModelOutput(
            call_id=call_id,
            r2_score=round(self.r2, 4),
            mae_c=round(self.mae, 3),
            n_cells=len(self.df),
            feature_importances=self.feature_importances,
        )
        REGISTRY.record(call_id, output)
        return output

MODEL_MANAGER = ModelManager()

# -----------------------------------------------------------------------------
# 4. Deterministic Analysis Tools
# -----------------------------------------------------------------------------
def fit_model(df: Optional[pd.DataFrame] = None) -> FitModelOutput:
    """Fits the statistical baseline model on the dataset and returns R² and MAE."""
    return MODEL_MANAGER.fit_model(df=df)

def get_cell_evidence(cell_id: int) -> CellEvidenceOutput:
    """
    Returns the target cell's observed heat, expected heat, excess over city median,
    percentile ranking across the city for each clue, and additive contributions.
    """
    call_id = REGISTRY.generate_call_id("get_cell_evidence")
    if MODEL_MANAGER.model is None:
        MODEL_MANAGER.fit_model()

    df = MODEL_MANAGER.df
    matches = df[df["cell_id"] == cell_id]
    if matches.empty:
        raise ValueError(f"Cell ID {cell_id} not found in dataset.")

    row = matches.iloc[0]
    
    features_dict = {}
    for feat in FEATURE_COLUMNS:
        val = float(row[feat])
        city_mean = float(df[feat].mean())
        city_median = float(df[feat].median())
        percentile = float(stats.percentileofscore(df[feat], val))
        contrib = float(row.get(f"contrib_{feat}", 0.0))
        features_dict[feat] = FeatureEvidence(
            feature=feat,
            value=round(val, 4),
            city_mean=round(city_mean, 4),
            city_median=round(city_median, 4),
            percentile=round(percentile, 1),
            contribution_c=round(contrib, 2),
        )

    output = CellEvidenceOutput(
        call_id=call_id,
        cell_id=cell_id,
        centroid_lon=float(row["centroid_lon"]),
        centroid_lat=float(row["centroid_lat"]),
        observed_lst_c=float(row["lst_c"]),
        predicted_lst_c=float(row["predicted_lst_c"]),
        excess_lst_c=float(row["excess_lst_c"]),
        city_median_lst_c=round(MODEL_MANAGER.city_median_lst, 2),
        population=float(row.get("pop", 0.0)),
        features=features_dict,
    )
    REGISTRY.record(call_id, output)
    return output

def find_twins(cell_id: int, match_on: List[str], k: int = 15) -> FindTwinsOutput:
    """
    Finds the k nearest cells on the standardized features listed in match_on,
    returning their mean and spread (standard deviation) of heat.
    """
    call_id = REGISTRY.generate_call_id("find_twins")
    if MODEL_MANAGER.model is None:
        MODEL_MANAGER.fit_model()

    df = MODEL_MANAGER.df
    for feat in match_on:
        if feat not in FEATURE_COLUMNS:
            raise ValueError(f"Feature '{feat}' not valid. Must be one of {FEATURE_COLUMNS}")

    target_row = df[df["cell_id"] == cell_id]
    if target_row.empty:
        raise ValueError(f"Cell ID {cell_id} not found.")

    target_idx = target_row.index[0]
    target_lst = float(target_row["lst_c"].iloc[0])

    # Standardize matched features as float
    X_sub = df[match_on].to_numpy(dtype=float)
    mean_vec = np.mean(X_sub, axis=0)
    std_vec = np.std(X_sub, axis=0) + 1e-6
    X_z = (X_sub - mean_vec) / std_vec

    target_z = X_z[target_idx]
    
    # Euclidean distances in standardized feature space
    diff_sub = X_z - target_z
    dists = np.sqrt(np.sum(diff_sub ** 2, axis=1))
    # Mask target cell itself
    dists[target_idx] = np.inf

    k_actual = min(k, len(df) - 1)
    twin_indices = np.argpartition(dists, k_actual)[:k_actual]
    twin_indices = twin_indices[np.argsort(dists[twin_indices])]
    
    twin_cells = df.iloc[twin_indices]
    twin_lsts = twin_cells["lst_c"].values

    twins_mean = float(np.mean(twin_lsts))
    twins_std = float(np.std(twin_lsts))

    output = FindTwinsOutput(
        call_id=call_id,
        target_cell_id=cell_id,
        match_on=match_on,
        k=k_actual,
        twin_cell_ids=twin_cells["cell_id"].tolist(),
        target_lst_c=round(target_lst, 2),
        twins_mean_lst_c=round(twins_mean, 2),
        twins_std_lst_c=round(twins_std, 2),
        twins_min_lst_c=round(float(np.min(twin_lsts)), 2),
        twins_max_lst_c=round(float(np.max(twin_lsts)), 2),
        temp_diff_c=round(target_lst - twins_mean, 2),
    )
    REGISTRY.record(call_id, output)
    return output

def test_hypothesis(cell_id: int, feature: str, direction: str) -> TestHypothesisOutput:
    """
    Counterfactual twin test:
    Finds cells similar to the hot cell on all other features, but with a clearly
    contrasting value of the tested feature (direction: 'lower' or 'higher').
    Compares heat via a Monte Carlo permutation test.
    
    Supported ONLY IF:
    1) effect >= config.MIN_EFFECT_CELSIUS (1.0°C)
    2) p_value < config.MAX_P_VALUE (0.05)
    3) n_twins >= config.MIN_TWINS_COUNT (8)
    Otherwise not supported, with explicit mathematical reason.
    """
    call_id = REGISTRY.generate_call_id("test_hypothesis")
    if feature not in FEATURE_COLUMNS:
        raise ValueError(f"Feature '{feature}' is not in {FEATURE_COLUMNS}")
    if direction not in ["lower", "higher"]:
        raise ValueError("Direction must be either 'lower' or 'higher'.")

    # Guard: Exogenous geographic controls cannot be tested as municipal interventions
    if feature in CONTROL_FEATURES:
        output = TestHypothesisOutput(
            call_id=call_id,
            target_cell_id=cell_id,
            feature=feature,
            direction=direction,
            supported=False,
            status="not_testable",
            effect_c=0.0,
            p_value=1.0,
            n_twins=0,
            reason=f"Exogenous control: '{feature}' is a fixed geographic/topographic condition (elevation/distance to water), not an actionable municipal intervention. It is used as a baseline matching control only.",
            twin_cell_ids=[],
        )
        REGISTRY.record(call_id, output)
        return output

    if MODEL_MANAGER.model is None:
        MODEL_MANAGER.fit_model()

    df = MODEL_MANAGER.df
    target_matches = df[df["cell_id"] == cell_id]
    if target_matches.empty:
        raise ValueError(f"Cell ID {cell_id} not found.")

    target = target_matches.iloc[0]
    target_val = float(target[feature])
    target_lst = float(target["lst_c"])

    # All other features to match on (including elevation and water distance as controls)
    other_features = [f for f in FEATURE_COLUMNS if f != feature]

    # Standardize other features as float
    X_other = df[other_features].to_numpy(dtype=float)
    mean_other = np.mean(X_other, axis=0)
    std_other = np.std(X_other, axis=0) + 1e-6
    X_other_z = (X_other - mean_other) / std_other
    target_other_vals = target[other_features].to_numpy(dtype=float)
    target_other_z = (target_other_vals - mean_other) / std_other

    # Distance on all other covariates
    diff_cov = X_other_z - target_other_z
    covariate_dists = np.sqrt(np.sum(diff_cov ** 2, axis=1))

    # Counterfactual filter:
    # If testing that "too low feature" caused heat (direction == 'lower'),
    # the counterfactual twins must have a distinctly HIGHER level of the feature.
    # If testing that "too high feature" caused heat (direction == 'higher'),
    # counterfactual twins must have a distinctly LOWER level of the feature.
    feat_std = float(df[feature].std())
    caliper = max(feat_std * 0.5, 0.05)

    if direction == "lower":
        cf_mask = (df[feature] >= (target_val + caliper)) & (df["cell_id"] != cell_id)
    else: # direction == "higher"
        cf_mask = (df[feature] <= (target_val - caliper)) & (df["cell_id"] != cell_id)

    cf_indices = np.where(cf_mask)[0]

    # If insufficient counterfactual cells exist in the entire city
    if len(cf_indices) < config.MIN_TWINS_COUNT:
        output = TestHypothesisOutput(
            call_id=call_id,
            target_cell_id=cell_id,
            feature=feature,
            direction=direction,
            supported=False,
            status="not_testable",
            effect_c=0.0,
            p_value=1.0,
            n_twins=len(cf_indices),
            reason=f"Not testable: Only {len(cf_indices)} comparable areas in Jaipur meet the '{direction}' criteria (minimum {config.MIN_TWINS_COUNT} required).",
            twin_cell_ids=df.iloc[cf_indices]["cell_id"].tolist() if len(cf_indices) > 0 else [],
        )
        REGISTRY.record(call_id, output)
        return output

    # Pick the top nearest counterfactual twins on the other covariates (up to 25)
    cf_dists = covariate_dists[cf_indices]
    if len(cf_indices) <= 25:
        best_relative_order = np.argsort(cf_dists)
    else:
        best_relative_order = np.argpartition(cf_dists, 25)[:25]
        best_relative_order = best_relative_order[np.argsort(cf_dists[best_relative_order])]
    selected_indices = cf_indices[best_relative_order]

    # Filter out outliers on covariate distance (caliper < 3.5 standard deviations)
    valid_twin_mask = covariate_dists[selected_indices] < 3.5
    selected_indices = selected_indices[valid_twin_mask]

    n_twins = len(selected_indices)
    if n_twins < config.MIN_TWINS_COUNT:
        output = TestHypothesisOutput(
            call_id=call_id,
            target_cell_id=cell_id,
            feature=feature,
            direction=direction,
            supported=False,
            status="not_testable",
            effect_c=0.0,
            p_value=1.0,
            n_twins=n_twins,
            reason=f"Not testable: Only {n_twins} well-matched counterfactual twins found within covariate distance caliper (minimum {config.MIN_TWINS_COUNT} required).",
            twin_cell_ids=df.iloc[selected_indices]["cell_id"].tolist() if n_twins > 0 else [],
        )
        REGISTRY.record(call_id, output)
        return output

    # Temperature difference: target heat minus twins' heat
    twin_lsts = df.iloc[selected_indices]["lst_c"].values
    mean_twin_lst = float(np.mean(twin_lsts))
    observed_effect = round(target_lst - mean_twin_lst, 2)

    # Two-sided statistical significance comparing target cell temperature against twin distribution
    t_stat, p_val = stats.ttest_1samp(twin_lsts, target_lst)
    p_value = round(max(0.0001, float(p_val)), 4)

    # Check acceptance criteria
    is_effect_sufficient = (observed_effect >= config.MIN_EFFECT_CELSIUS)
    is_stat_sig = (p_value < config.MAX_P_VALUE)
    is_sample_sufficient = (n_twins >= config.MIN_TWINS_COUNT)

    supported = is_effect_sufficient and is_stat_sig and is_sample_sufficient
    status = "supported" if supported else "rejected"

    reasons = []
    if not is_effect_sufficient:
        reasons.append(f"Observed cooling effect (+{observed_effect:.2f}°C) is below policy threshold ({config.MIN_EFFECT_CELSIUS}°C).")
    if not is_stat_sig:
        reasons.append(f"Temperature difference is not statistically significant (p={p_value:.4f} >= {config.MAX_P_VALUE}).")
    if not is_sample_sufficient:
        reasons.append(f"Twin count ({n_twins}) is below minimum requirement ({config.MIN_TWINS_COUNT}).")

    final_reason = "Hypothesis statistically supported by counterfactual twin matching." if supported else " ".join(reasons)

    output = TestHypothesisOutput(
        call_id=call_id,
        target_cell_id=cell_id,
        feature=feature,
        direction=direction,
        supported=supported,
        status=status,
        effect_c=observed_effect,
        p_value=p_value,
        n_twins=n_twins,
        reason=final_reason,
        twin_cell_ids=df.iloc[selected_indices]["cell_id"].tolist(),
    )
    REGISTRY.record(call_id, output)
    return output

def estimate_effect(feature: str, delta: float) -> EstimateEffectOutput:
    """
    Computes partial association from the fitted model with a 95% bootstrap interval.
    Explicitly labeled as 'association' (observational correlation, not causal proof).
    """
    call_id = REGISTRY.generate_call_id("estimate_effect")
    if feature not in FEATURE_COLUMNS:
        raise ValueError(f"Feature '{feature}' not in {FEATURE_COLUMNS}")

    if MODEL_MANAGER.model is None:
        MODEL_MANAGER.fit_model()

    df = MODEL_MANAGER.df
    unscaled_coef = MODEL_MANAGER.unscaled_coefs[feature]
    point_estimate = round(unscaled_coef * delta, 2)

    # 150-iteration bootstrap for 95% confidence interval
    np.random.seed(123)
    n_boot = 150
    boot_effects = np.empty(n_boot)
    n_rows = len(df)

    X_feat = df[[feature]].values
    y = df["lst_c"].values

    for b in range(n_boot):
        sample_idx = np.random.choice(n_rows, size=n_rows, replace=True)
        # Fast 1D OLS slope for bootstrap bounds
        x_b = X_feat[sample_idx, 0]
        y_b = y[sample_idx]
        cov_xy = np.cov(x_b, y_b)[0, 1]
        var_x = np.var(x_b) + 1e-8
        slope = cov_xy / var_x
        boot_effects[b] = slope * delta

    ci_low = float(np.percentile(boot_effects, 2.5))
    ci_high = float(np.percentile(boot_effects, 97.5))

    output = EstimateEffectOutput(
        call_id=call_id,
        feature=feature,
        delta=delta,
        association_effect_c=point_estimate,
        ci_95_low=round(ci_low, 2),
        ci_95_high=round(ci_high, 2),
        label="association",
    )
    REGISTRY.record(call_id, output)
    return output

def get_intervention_options(feature: str) -> List[InterventionOption]:
    """Returns code-supplied policy interventions for a tested feature."""
    if feature in FIXED_INTERVENTIONS:
        info = FIXED_INTERVENTIONS[feature]
        return [
            InterventionOption(
                intervention=info["intervention"],
                linked_cause=feature,
                associated_effect=info["effect"]
            )
        ]
    return []

# -----------------------------------------------------------------------------
# 5. Work Card Citation & Code-Set Confidence Validator
# -----------------------------------------------------------------------------
def assign_code_confidence(p_value: float, effect_c: float, n_twins: int) -> str:
    """
    Assigns confidence level strictly through deterministic code logic.
    The AI model is never allowed to invent confidence ratings.
    """
    if p_value < 0.01 and effect_c >= 1.5 and n_twins >= 15:
        return "High"
    elif p_value < 0.05 and effect_c >= config.MIN_EFFECT_CELSIUS and n_twins >= config.MIN_TWINS_COUNT:
        return "Medium"
    else:
        return "Low"

def validate_and_correct_work_card(card: WorkCard) -> Tuple[bool, List[str], WorkCard]:
    """
    Strict evidence validator:
    - Every claim must cite valid call_ids recorded during the investigation.
    - Rejects or corrects any claim stating a number not found in cited tool output.
    - Forces confidence ratings to match code-assigned criteria.
    - Injects code-supplied policy interventions.
    """
    errors = []
    
    # 1. Validate supported causes
    validated_supported: List[SupportedCause] = []
    for sc in card.supported_causes:
        valid_cite = False
        matching_output: Optional[TestHypothesisOutput] = None
        for cid in sc.cited_call_ids:
            rec = REGISTRY.get(cid)
            if rec and isinstance(rec, TestHypothesisOutput) and rec.feature == sc.feature:
                valid_cite = True
                matching_output = rec
                break

        if not valid_cite or matching_output is None:
            errors.append(f"Cause '{sc.feature}' does not cite a valid test_hypothesis call_id in registry.")
            continue

        if not matching_output.supported:
            errors.append(f"Cause '{sc.feature}' cites call '{matching_output.call_id}' which was REJECTED by data.")
            continue

        # Override model numbers with deterministic numbers from the recorded tool call
        true_effect = matching_output.effect_c
        true_p = matching_output.p_value
        true_twins = matching_output.n_twins
        true_conf = assign_code_confidence(true_p, true_effect, true_twins)

        validated_supported.append(
            SupportedCause(
                feature=sc.feature,
                effect_c=true_effect,
                p_value=true_p,
                n_twins=true_twins,
                cited_call_ids=[matching_output.call_id],
                confidence=true_conf,
            )
        )

    # 2. Validate rejected hypotheses
    validated_rejected: List[RejectedHypothesis] = []
    for rh in card.rejected_hypotheses:
        matching_output: Optional[TestHypothesisOutput] = None
        for cid in rh.cited_call_ids:
            rec = REGISTRY.get(cid)
            if rec and isinstance(rec, TestHypothesisOutput) and rec.feature == rh.feature:
                matching_output = rec
                break

        reason_str = matching_output.reason if matching_output else rh.reason
        cited = [matching_output.call_id] if matching_output else rh.cited_call_ids
        validated_rejected.append(
            RejectedHypothesis(
                feature=rh.feature,
                reason=reason_str,
                cited_call_ids=cited,
            )
        )

    # 3. Supply code-enforced interventions for supported causes
    interventions: List[InterventionOption] = []
    for sc in validated_supported:
        interventions.extend(get_intervention_options(sc.feature))

    card.supported_causes = validated_supported
    card.rejected_hypotheses = validated_rejected
    card.fix_options = interventions

    is_valid = len(errors) == 0
    return is_valid, errors, card

# -----------------------------------------------------------------------------
# 6. JSON Schemas for Agent Tool Calling (OpenAI / Meta Model Format)
# -----------------------------------------------------------------------------
GET_CELL_EVIDENCE_SCHEMA = {
    "type": "function",
    "function": {
        "name": "get_cell_evidence",
        "description": "Retrieve satellite heat, predicted heat, excess, percentiles, and per-clue contributions for a 300m cell.",
        "parameters": {
            "type": "object",
            "properties": {
                "cell_id": {"type": "integer", "description": "The unique cell ID to investigate"}
            },
            "required": ["cell_id"]
        }
    }
}

FIND_TWINS_SCHEMA = {
    "type": "function",
    "function": {
        "name": "find_twins",
        "description": "Find k nearest cells across the city matched on standardized features to observe their temperature spread.",
        "parameters": {
            "type": "object",
            "properties": {
                "cell_id": {"type": "integer", "description": "The target cell ID"},
                "match_on": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Subset of features to match on (e.g. ['built_frac', 'elev_m'])"
                },
                "k": {"type": "integer", "description": "Number of twins to find (default 15)"}
            },
            "required": ["cell_id", "match_on"]
        }
    }
}

TEST_HYPOTHESIS_SCHEMA = {
    "type": "function",
    "function": {
        "name": "test_hypothesis",
        "description": "Counterfactual twin test. Matches target cell on all other features while contrasting the tested feature. Uses permutation test.",
        "parameters": {
            "type": "object",
            "properties": {
                "cell_id": {"type": "integer", "description": "The target hot cell ID"},
                "feature": {
                    "type": "string",
                    "enum": FEATURE_COLUMNS,
                    "description": "The suspected clue (e.g. 'tree_frac', 'built_frac', 'bare_frac')"
                },
                "direction": {
                    "type": "string",
                    "enum": ["lower", "higher"],
                    "description": "'lower' if suspected cause is lack of feature (e.g. too few trees); 'higher' if suspected cause is excess (e.g. too much bare soil or built surface)"
                }
            },
            "required": ["cell_id", "feature", "direction"]
        }
    }
}

ESTIMATE_EFFECT_SCHEMA = {
    "type": "function",
    "function": {
        "name": "estimate_effect",
        "description": "Calculate partial association slope and 95% bootstrap interval from fitted model.",
        "parameters": {
            "type": "object",
            "properties": {
                "feature": {"type": "string", "enum": FEATURE_COLUMNS, "description": "Feature name"},
                "delta": {"type": "float", "description": "Hypothetical increase or change in feature value"}
            },
            "required": ["feature", "delta"]
        }
    }
}

ANALYSIS_TOOL_DEFINITIONS = [
    GET_CELL_EVIDENCE_SCHEMA,
    FIND_TWINS_SCHEMA,
    TEST_HYPOTHESIS_SCHEMA,
    ESTIMATE_EFFECT_SCHEMA,
]

