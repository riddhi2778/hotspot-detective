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
from sklearn.linear_model import Ridge, RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.cluster import KMeans
from sklearn.model_selection import KFold, GroupKFold
from sklearn.metrics import r2_score, mean_absolute_error
from scipy.spatial import cKDTree
from scipy.spatial.distance import cdist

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
    NotTestableHypothesis,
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
        self.fitted_alpha: float = 1.0
        self.r2: float = 0.0
        self.mae: float = 0.0
        self.spatial_r2: Optional[float] = None
        self.spatial_mae: Optional[float] = None
        self.feature_importances: Dict[str, float] = {}
        self.unscaled_coefs: Dict[str, float] = {}
        self.city_mean_lst: float = 0.0
        self.city_median_lst: float = 0.0
        self.last_fit_output: Optional[FitModelOutput] = None

    def load_data(self) -> pd.DataFrame:
        if self.df is None:
            if not config.CELLS_PARQUET_PATH.exists():
                raise FileNotFoundError(
                    f"cells.parquet not found at {config.CELLS_PARQUET_PATH}. Run build_table.py first."
                )
            self.df = pd.read_parquet(config.CELLS_PARQUET_PATH)
        return self.df

    @staticmethod
    def _eval_ridge_cv(
        X_raw: np.ndarray,
        y: np.ndarray,
        splits: List[Tuple[np.ndarray, np.ndarray]],
    ) -> Tuple[List[float], List[float], float, float]:
        r2s: List[float] = []
        maes: List[float] = []
        alphas = np.logspace(-2, 3, 20)
        for train_idx, val_idx in splits:
            if len(train_idx) < 5 or len(val_idx) < 2:
                continue
            pipe = make_pipeline(StandardScaler(), RidgeCV(alphas=alphas))
            pipe.fit(X_raw[train_idx], y[train_idx])
            val_preds = pipe.predict(X_raw[val_idx])
            r2s.append(round(float(r2_score(y[val_idx], val_preds)), 4))
            maes.append(round(float(mean_absolute_error(y[val_idx], val_preds)), 3))
        mean_r2 = round(float(np.mean(r2s)), 4) if r2s else 0.0
        mean_mae = round(float(np.mean(maes)), 3) if maes else 0.0
        return r2s, maes, mean_r2, mean_mae

    @staticmethod
    def _compute_morans_i(residuals: np.ndarray, coords_m: np.ndarray, k: int = 8) -> Optional[float]:
        if len(residuals) < 10:
            return None
        res_z = residuals - float(np.mean(residuals))
        denom = float(np.sum(res_z ** 2))
        if denom <= 1e-12:
            return None
        k_use = min(k, len(residuals) - 1)
        tree = cKDTree(coords_m)
        _, nbrs = tree.query(coords_m, k=k_use + 1)
        nbrs = nbrs[:, 1:]
        num = float(np.sum(res_z[:, None] * res_z[nbrs]))
        return round((len(residuals) / float(len(residuals) * k_use)) * (num / denom), 4)

    @staticmethod
    def _compute_collinearity_diagnostics(df: pd.DataFrame) -> Dict[str, Any]:
        if len(df) < 30:
            return {}
        vifs: Dict[str, Optional[float]] = {}
        from sklearn.linear_model import LinearRegression
        for col in FEATURE_COLUMNS:
            col_vals = df[col].to_numpy(dtype=float)
            if float(np.std(col_vals)) <= 1e-12:
                vifs[col] = None
                continue
            others = [c for c in FEATURE_COLUMNS if c != col]
            r2_j = float(LinearRegression().fit(df[others].to_numpy(dtype=float), col_vals).score(df[others].to_numpy(dtype=float), col_vals))
            vifs[col] = None if r2_j >= 1.0 - 1e-9 else round(1.0 / (1.0 - r2_j), 2)

        wc_cols = ["built_frac", "bare_frac", "tree_frac", "grass_frac", "water_frac"]
        wc_sum = df[wc_cols].sum(axis=1).to_numpy(dtype=float)
        unmodeled_wc = np.clip(1.0 - wc_sum, 0.0, 1.0)
        lst = df["lst_c"].to_numpy(dtype=float)

        alphas = np.logspace(-2, 3, 20)
        specs: Dict[str, Any] = {}

        def _fit_spec(sub_df: pd.DataFrame, cols: List[str], extra_unmod: Optional[np.ndarray] = None) -> Dict[str, Any]:
            if extra_unmod is not None:
                X_s = np.column_stack([sub_df[cols].to_numpy(dtype=float), extra_unmod])
                names = cols + ["unmodeled_wc_frac"]
            else:
                X_s = sub_df[cols].to_numpy(dtype=float)
                names = list(cols)
            y_s = sub_df["lst_c"].to_numpy(dtype=float)
            pipe = make_pipeline(StandardScaler(), RidgeCV(alphas=alphas)).fit(X_s, y_s)
            coefs = {n: round(float(c), 4) for n, c in zip(names, pipe.named_steps["ridgecv"].coef_)}
            return {"n_cells": int(len(sub_df)), "in_sample_r2": round(float(pipe.score(X_s, y_s)), 4), "standardized_coefs": coefs}

        specs["baseline_8_features"] = _fit_spec(df, FEATURE_COLUMNS)
        if float(np.std(unmodeled_wc)) > 1e-6:
            specs["with_unmodeled_wc_frac"] = _fit_spec(df, FEATURE_COLUMNS, unmodeled_wc)
            specs["built_as_omitted_reference"] = _fit_spec(
                df, [c for c in FEATURE_COLUMNS if c != "built_frac"], unmodeled_wc
            )
        if "pop" in df.columns and int((df["pop"] >= 300).sum()) >= 30:
            specs["urban_subset_pop_ge_300"] = _fit_spec(df[df["pop"] >= 300], FEATURE_COLUMNS)

        corr_unmod = (
            round(float(np.corrcoef(unmodeled_wc, lst)[0, 1]), 4)
            if float(np.std(unmodeled_wc)) > 1e-9 and float(np.std(lst)) > 1e-9
            else None
        )
        return {
            "feature_vifs": vifs,
            "unmodeled_wc_frac_summary": {
                "mean": round(float(np.mean(unmodeled_wc)), 4),
                "median": round(float(np.median(unmodeled_wc)), 4),
                "max": round(float(np.max(unmodeled_wc)), 4),
                "corr_with_lst_c": corr_unmod,
            },
            "specification_comparison": specs,
            "source_limitation": (
                "Exported dataset includes 5 WorldCover classes (10, 30, 50, 60, 80); omitted WorldCover classes "
                "(predominantly class 20 shrubland and class 40 cropland) are combined in exact residual unmodeled_wc_frac "
                "and cannot be split separately without modifying the raster pipeline or cells.parquet."
            ),
        }

    def fit_model(self, df: Optional[pd.DataFrame] = None) -> FitModelOutput:
        call_id = REGISTRY.generate_call_id("fit_model")
        if df is not None:
            self.df = df.copy()
        else:
            self.df = None
            self.df = self.load_data().copy()

        X_raw = self.df[FEATURE_COLUMNS].to_numpy(dtype=float)
        y = self.df["lst_c"].to_numpy(dtype=float)

        self.city_mean_lst = float(np.mean(y))
        self.city_median_lst = float(np.median(y))

        # 1. Leak-free 5-fold random CV (StandardScaler & RidgeCV strictly inside each fold)
        n_splits = min(5, max(2, len(self.df) // 5))
        kf = KFold(n_splits=n_splits, shuffle=True, random_state=42)
        rand_r2_folds, rand_mae_folds, rand_r2, rand_mae = self._eval_ridge_cv(
            X_raw, y, list(kf.split(X_raw))
        )
        self.r2 = rand_r2
        self.mae = rand_mae

        # 2. Spatially blocked CV (both contiguous KMeans regions and 5x5 grid blocks)
        sp_r2_folds: List[float] = []
        sp_mae_folds: List[float] = []
        sp_r2: Optional[float] = None
        sp_mae: Optional[float] = None
        cb_r2_folds: List[float] = []
        cb_mae_folds: List[float] = []
        cb_r2: Optional[float] = None
        cb_mae: Optional[float] = None
        spatial_cv_method: Optional[str] = None
        morans_i: Optional[float] = None

        has_coords = {"centroid_lon", "centroid_lat"}.issubset(self.df.columns) and len(self.df) >= 25
        coords_m = None
        if has_coords:
            lon = self.df["centroid_lon"].to_numpy(dtype=float)
            lat = self.df["centroid_lat"].to_numpy(dtype=float)
            coords_m = np.column_stack([lon * 99000.0, lat * 111000.0])

            km_n = min(5, max(2, len(self.df) // 20))
            if km_n >= 2:
                km_groups = KMeans(n_clusters=km_n, random_state=42, n_init=10).fit_predict(
                    np.column_stack([lon, lat])
                )
                if len(np.unique(km_groups)) >= 2:
                    gkf_splits = list(GroupKFold(n_splits=min(km_n, len(np.unique(km_groups)))).split(X_raw, y, groups=km_groups))
                    sp_r2_folds, sp_mae_folds, sp_r2, sp_mae = self._eval_ridge_cv(X_raw, y, gkf_splits)
                    spatial_cv_method = f"{len(sp_r2_folds)}-region contiguous spatial GroupKFold"

            lon_b = pd.qcut(self.df["centroid_lon"], q=min(5, len(self.df) // 10 or 2), labels=False, duplicates="drop")
            lat_b = pd.qcut(self.df["centroid_lat"], q=min(5, len(self.df) // 10 or 2), labels=False, duplicates="drop")
            block_ids = (lat_b.to_numpy(dtype=int) * 5 + lon_b.to_numpy(dtype=int))
            n_cb = min(5, len(np.unique(block_ids)))
            if n_cb >= 2:
                cb_splits = list(GroupKFold(n_splits=n_cb).split(X_raw, y, groups=block_ids))
                cb_r2_folds, cb_mae_folds, cb_r2, cb_mae = self._eval_ridge_cv(X_raw, y, cb_splits)

        self.spatial_r2 = sp_r2
        self.spatial_mae = sp_mae

        # 3. Fit final scaler and Ridge model on full study-area dataset
        self.scaler = StandardScaler()
        X_scaled = self.scaler.fit_transform(X_raw)
        self.model = RidgeCV(alphas=np.logspace(-2, 3, 20))
        self.model.fit(X_scaled, y)
        self.fitted_alpha = float(self.model.alpha_)

        raw_preds = self.model.predict(X_scaled)
        if coords_m is not None:
            morans_i = self._compute_morans_i(y - raw_preds, coords_m, k=8)

        # Always compute fresh model predictions and distinguish residual heat vs study-area median excess
        model_preds = raw_preds.round(2)
        self.df["model_predicted_lst_c"] = model_preds
        self.df["baseline_lst_c"] = model_preds
        self.df["predicted_lst_c"] = model_preds
        self.df["residual_excess_lst_c"] = (self.df["lst_c"] - model_preds).round(2)
        self.df["excess_lst_c"] = self.df["residual_excess_lst_c"]
        self.df["excess_over_median_c"] = (self.df["lst_c"] - self.city_median_lst).round(2)

        # Unscaled coefficients: effect per unit change
        self.feature_importances = {}
        self.unscaled_coefs = {}
        for idx, feat in enumerate(FEATURE_COLUMNS):
            std_coef = float(self.model.coef_[idx])
            scale = float(self.scaler.scale_[idx])
            self.feature_importances[feat] = round(std_coef, 4)
            self.unscaled_coefs[feat] = (std_coef / scale) if scale > 1e-12 else 0.0

        # Calculate per-feature linear contributions relative to study-area mean:
        for idx, feat in enumerate(FEATURE_COLUMNS):
            col_name = f"contrib_{feat}"
            self.df[col_name] = (X_scaled[:, idx] * self.model.coef_[idx]).round(2)

        baseline_stats: Dict[str, Any] = {
            "study_area_label": "Jaipur Bounding-Box Study Area (BBOX_WGS84, not official municipal boundary)",
            "n_cells": int(len(self.df)),
            "study_area_mean_lst_c": round(self.city_mean_lst, 2),
            "study_area_median_lst_c": round(self.city_median_lst, 2),
        }
        if "pop" in self.df.columns and len(self.df) > 0:
            urb = self.df[self.df["pop"] >= 300]["lst_c"]
            rur = self.df[self.df["pop"] < 300]["lst_c"]
            if len(urb) > 0:
                baseline_stats["urban_pop_ge_300_count"] = int(len(urb))
                baseline_stats["urban_pop_ge_300_median_lst_c"] = round(float(urb.median()), 2)
            if len(rur) > 0:
                baseline_stats["periurban_pop_lt_300_count"] = int(len(rur))
                baseline_stats["periurban_pop_lt_300_median_lst_c"] = round(float(rur.median()), 2)
            baseline_stats["interpretation_note"] = (
                "Peri-urban and dry cropland/shrubland cells within the rectangular bounding box raise the "
                "study-area median LST and influence land-cover contrasts relative to the denser urban core."
            )

        collinearity_diag = self._compute_collinearity_diagnostics(self.df)
        gap_r2 = round(self.r2 - sp_r2, 4) if sp_r2 is not None else None

        output = FitModelOutput(
            call_id=call_id,
            r2_score=round(self.r2, 4),
            mae_c=round(self.mae, 3),
            n_cells=len(self.df),
            feature_importances=self.feature_importances,
            random_cv_r2_folds=rand_r2_folds,
            random_cv_mae_folds=rand_mae_folds,
            spatial_cv_r2=sp_r2,
            spatial_cv_mae_c=sp_mae,
            spatial_cv_r2_folds=sp_r2_folds,
            spatial_cv_mae_folds=sp_mae_folds,
            spatial_checkerboard_cv_r2=cb_r2,
            spatial_checkerboard_cv_mae_c=cb_mae,
            spatial_checkerboard_cv_r2_folds=cb_r2_folds,
            spatial_checkerboard_cv_mae_folds=cb_mae_folds,
            spatial_cv_method=spatial_cv_method,
            residual_morans_i=morans_i,
            geographic_generalization_gap_r2=gap_r2,
            collinearity_and_spec_diagnostics=collinearity_diag,
            study_area_baseline_stats=baseline_stats,
        )
        self.last_fit_output = output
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
        excess_over_median_c=float(row["excess_over_median_c"]),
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

def _compute_smd_profile(
    df: pd.DataFrame,
    group_a: np.ndarray,
    group_b: np.ndarray,
    covariates: List[str],
) -> Tuple[Dict[str, float], float, float]:
    """Compute standardized mean difference (|mean_a - mean_b| / study_area_sd) for each covariate."""
    smd_dict: Dict[str, float] = {}
    for feat_c in covariates:
        g1 = df.iloc[group_a][feat_c].to_numpy(dtype=float)
        g2 = df.iloc[group_b][feat_c].to_numpy(dtype=float)
        city_sd = float(df[feat_c].std())
        if city_sd <= 1e-9:
            smd_dict[feat_c] = 0.0
        else:
            smd_dict[feat_c] = round(abs(float(np.mean(g1)) - float(np.mean(g2))) / city_sd, 3)
    max_smd = round(max(smd_dict.values()) if smd_dict else 0.0, 3)
    mean_smd = round(float(np.mean(list(smd_dict.values()))) if smd_dict else 0.0, 3)
    return smd_dict, max_smd, mean_smd


def _run_two_group_permutation(
    group_a_vals: np.ndarray,
    group_b_vals: np.ndarray,
    n_perm: int = 1000,
    seed: int = 42,
) -> float:
    """Two-sided Monte Carlo permutation test on group mean difference with local RNG."""
    rng = np.random.default_rng(seed)
    n_a = len(group_a_vals)
    pooled = np.concatenate([group_a_vals, group_b_vals])
    total_n = len(pooled)
    total_sum = float(np.sum(pooled))
    abs_obs = abs(float(np.mean(group_a_vals)) - float(np.mean(group_b_vals)))
    exceed_count = 0
    for _ in range(n_perm):
        perm_idx = rng.choice(total_n, size=n_a, replace=False)
        perm_a_mean = float(np.mean(pooled[perm_idx]))
        perm_b_mean = (total_sum - perm_a_mean * n_a) / float(total_n - n_a)
        if abs(perm_a_mean - perm_b_mean) >= abs_obs - 1e-12:
            exceed_count += 1
    return round(float((exceed_count + 1) / (n_perm + 1)), 4)


def test_hypothesis(cell_id: int, feature: str, direction: str) -> TestHypothesisOutput:
    """
    Matched observational hypothesis test with pre/post confounder balance diagnostics,
    1 km spatial-cluster independence sensitivity, and explicit not_testable semantics.

    Supported ONLY IF:
    1) Actionable feature with finite target and pool observations
    2) n_twins >= config.MIN_TWINS_COUNT and >= config.MIN_SPATIAL_CLUSTERS per group
    3) Post-match covariate balance passes (max |SMD| <= config.MAX_CONFOUNDER_SMD, mean |SMD| <= config.MEAN_CONFOUNDER_SMD)
    4) effect_c >= config.MIN_EFFECT_CELSIUS
    5) Both cell-level and spatial-cluster permutation p_values < config.MAX_P_VALUE
    """
    call_id = REGISTRY.generate_call_id("test_hypothesis")
    if feature not in FEATURE_COLUMNS:
        raise ValueError(f"Feature '{feature}' is not in {FEATURE_COLUMNS}")
    if direction not in ["lower", "higher"]:
        raise ValueError("Direction must be either 'lower' or 'higher'.")

    unmeasured_note = (
        "Omitted confounders remain unmeasured: canyon H/W geometry, building materials, HVAC/traffic heat, "
        "irrigation moisture, and omitted WorldCover classes 20/40; matches reflect ~10:30 AM LST observations."
    )

    # Guard: Exogenous geographic controls cannot be tested as municipal interventions
    if feature in CONTROL_FEATURES:
        output = TestHypothesisOutput(
            call_id=call_id,
            target_cell_id=cell_id,
            feature=feature,
            direction=direction,
            supported=False,
            status="not_testable",
            is_measured=False,
            effect_c=None,
            p_value=None,
            n_twins=0,
            n_same_regime=0,
            unmeasured_confounders_note=unmeasured_note,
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

    if not (np.isfinite(target_val) and np.isfinite(target_lst)):
        output = TestHypothesisOutput(
            call_id=call_id,
            target_cell_id=cell_id,
            feature=feature,
            direction=direction,
            supported=False,
            status="not_testable",
            is_measured=False,
            effect_c=None,
            p_value=None,
            n_twins=0,
            n_same_regime=0,
            test_method="monte_carlo_permutation",
            confounder_balance_smd={},
            max_abs_smd=None,
            balance_passed=False,
            unmeasured_confounders_note=unmeasured_note,
            reason=f"Not testable: Target Cell #{cell_id} is missing finite observation values for '{feature}' or 'lst_c'.",
            twin_cell_ids=[],
        )
        REGISTRY.record(call_id, output)
        return output

    # Match on non-collinear covariates (do not condition on spectral/vegetation mediators of the tested feature)
    if feature in ("tree_frac", "grass_frac"):
        other_features = [f for f in FEATURE_COLUMNS if f not in (feature, "ndvi")]
    elif feature == "ndvi":
        other_features = [f for f in FEATURE_COLUMNS if f not in ("ndvi", "tree_frac", "grass_frac")]
    else:
        other_features = [f for f in FEATURE_COLUMNS if f != feature]

    # Standardize other features as float
    X_other = df[other_features].to_numpy(dtype=float)
    mean_other = np.mean(X_other, axis=0)
    std_other = np.std(X_other, axis=0) + 1e-6
    X_other_z = (X_other - mean_other) / std_other
    target_other_vals = target[other_features].to_numpy(dtype=float)
    target_other_z = (target_other_vals - mean_other) / std_other

    diff_cov = X_other_z - target_other_z
    covariate_dists = np.sqrt(np.sum(diff_cov ** 2, axis=1))
    finite_obs_mask = (
        np.isfinite(df[feature].to_numpy(dtype=float))
        & np.isfinite(df["lst_c"].to_numpy(dtype=float))
        & np.isfinite(covariate_dists)
    )

    feat_std = float(df[feature].std())
    caliper = max(feat_std * 0.5, 0.05)

    if direction == "lower":
        cf_mask = finite_obs_mask & (df[feature] >= (target_val + caliper)) & (df["cell_id"] != cell_id)
    else:
        cf_mask = finite_obs_mask & (df[feature] <= (target_val - caliper)) & (df["cell_id"] != cell_id)

    cf_indices = np.where(cf_mask)[0]
    candidate_pool_size = int(len(cf_indices))

    if candidate_pool_size < config.MIN_TWINS_COUNT:
        output = TestHypothesisOutput(
            call_id=call_id,
            target_cell_id=cell_id,
            feature=feature,
            direction=direction,
            supported=False,
            status="not_testable",
            is_measured=False,
            effect_c=None,
            p_value=None,
            n_twins=candidate_pool_size,
            n_same_regime=1,
            candidate_pool_size=candidate_pool_size,
            caliper_pool_size=0,
            overlap_ratio=round(candidate_pool_size / float(max(1, len(df))), 4),
            unmeasured_confounders_note=unmeasured_note,
            reason=f"Not testable: Only {candidate_pool_size} comparable areas in the study area meet the '{direction}' criteria (minimum {config.MIN_TWINS_COUNT} required).",
            twin_cell_ids=df.iloc[cf_indices]["cell_id"].tolist() if candidate_pool_size > 0 else [],
        )
        REGISTRY.record(call_id, output)
        return output

    # Select up to 20 well-matched contrasting twins; record caliper tier & pool overlap
    tight_cf = cf_indices[covariate_dists[cf_indices] < 2.5]
    if len(tight_cf) >= config.MIN_TWINS_COUNT:
        pool_cf = tight_cf
        caliper_tier = "tight_2.5sd"
    else:
        pool_cf = cf_indices[covariate_dists[cf_indices] < 3.5]
        caliper_tier = "widened_3.5sd"

    caliper_pool_size = int(len(pool_cf))
    pool_dists = covariate_dists[pool_cf]
    max_twins = 20
    if len(pool_cf) <= max_twins:
        best_relative_order = np.argsort(pool_dists)
    else:
        best_relative_order = np.argpartition(pool_dists, max_twins)[:max_twins]
        best_relative_order = best_relative_order[np.argsort(pool_dists[best_relative_order])]
    selected_indices = pool_cf[best_relative_order]

    n_twins = len(selected_indices)
    if n_twins < config.MIN_TWINS_COUNT:
        output = TestHypothesisOutput(
            call_id=call_id,
            target_cell_id=cell_id,
            feature=feature,
            direction=direction,
            supported=False,
            status="not_testable",
            is_measured=False,
            effect_c=None,
            p_value=None,
            n_twins=n_twins,
            n_same_regime=1,
            candidate_pool_size=candidate_pool_size,
            caliper_pool_size=caliper_pool_size,
            caliper_tier=caliper_tier,
            overlap_ratio=round(caliper_pool_size / float(max(1, len(df))), 4),
            test_method="monte_carlo_permutation",
            confounder_balance_smd={},
            max_abs_smd=None,
            balance_passed=False,
            unmeasured_confounders_note=unmeasured_note,
            reason=f"Not testable: Only {n_twins} well-matched contrasting twins found within covariate distance caliper (minimum {config.MIN_TWINS_COUNT} required).",
            twin_cell_ids=df.iloc[selected_indices]["cell_id"].tolist() if n_twins > 0 else [],
        )
        REGISTRY.record(call_id, output)
        return output

    # Build matched target-regime comparison group (target + up to 14 nearest covariate-matched peers)
    target_pos = int(np.where(df["cell_id"].to_numpy() == cell_id)[0][0])
    same_caliper = max(feat_std * 0.25, 0.025)
    same_mask = (
        finite_obs_mask
        & (np.abs(df[feature].to_numpy(dtype=float) - target_val) <= same_caliper)
        & (covariate_dists < 2.5)
        & (df["cell_id"].to_numpy() != cell_id)
    )
    same_candidates = np.where(same_mask)[0]
    if len(same_candidates) > 14:
        same_order = np.argpartition(covariate_dists[same_candidates], 14)[:14]
        same_candidates = same_candidates[same_order]
    same_indices = np.concatenate([[target_pos], same_candidates])
    n_same = len(same_indices)

    # Pre-match vs Post-match covariate balance diagnostics (Standardized Mean Difference)
    pre_smd_dict, pre_max_smd, pre_mean_smd = _compute_smd_profile(df, same_indices, cf_indices, other_features)
    smd_dict, max_abs_smd, mean_abs_smd = _compute_smd_profile(df, same_indices, selected_indices, other_features)

    balance_sensitivity = {
        "strict_0.25_0.15": bool((max_abs_smd <= 0.25) and (mean_abs_smd <= 0.15)),
        "moderate_0.50_0.25": bool((max_abs_smd <= config.STRICT_CONFOUNDER_SMD) and (mean_abs_smd <= config.STRICT_MEAN_CONFOUNDER_SMD)),
        "lenient_1.00_0.50": bool((max_abs_smd <= config.MAX_CONFOUNDER_SMD) and (mean_abs_smd <= config.MEAN_CONFOUNDER_SMD)),
    }
    if balance_sensitivity["strict_0.25_0.15"]:
        balance_quality = "good"
    elif balance_sensitivity["moderate_0.50_0.25"]:
        balance_quality = "acceptable"
    elif balance_sensitivity["lenient_1.00_0.50"]:
        balance_quality = "marginal"
    else:
        balance_quality = "poor_incomparable"
    balance_passed = balance_sensitivity["lenient_1.00_0.50"]

    # Spatial autocorrelation, spatial clustering & separation diagnostics
    has_coords = {"centroid_lon", "centroid_lat"}.issubset(df.columns)
    n_clusters_same: Optional[int] = None
    n_clusters_twins: Optional[int] = None
    min_sep_m: Optional[float] = None
    med_sep_km: Optional[float] = None
    spatial_cluster_p: Optional[float] = None
    cluster_effect_c: Optional[float] = None
    spatial_prereq_ok = True

    if has_coords:
        coords_m = np.column_stack([
            df["centroid_lon"].to_numpy(dtype=float) * 99000.0,
            df["centroid_lat"].to_numpy(dtype=float) * 111000.0,
        ])
        same_coords = coords_m[same_indices]
        twin_coords = coords_m[selected_indices]
        cross_dists = cdist(same_coords, twin_coords)
        min_sep_m = round(float(np.min(cross_dists)), 1)
        med_sep_km = round(float(np.median(cross_dists) / 1000.0), 2)

        def _cluster_means(idxs: np.ndarray) -> np.ndarray:
            bx = np.floor(coords_m[idxs, 0] / 1000.0).astype(int)
            by = np.floor(coords_m[idxs, 1] / 1000.0).astype(int)
            grp: Dict[Tuple[int, int], List[float]] = {}
            lst_vals = df.iloc[idxs]["lst_c"].to_numpy(dtype=float)
            for k_i, key_b in enumerate(zip(bx, by)):
                grp.setdefault((int(key_b[0]), int(key_b[1])), []).append(float(lst_vals[k_i]))
            return np.array([float(np.mean(v)) for v in grp.values()], dtype=float)

        same_cl_means = _cluster_means(same_indices)
        twin_cl_means = _cluster_means(selected_indices)
        n_clusters_same = int(len(same_cl_means))
        n_clusters_twins = int(len(twin_cl_means))

        if n_clusters_same >= 2 and n_clusters_twins >= 2:
            cluster_effect_c = round(float(np.mean(same_cl_means) - np.mean(twin_cl_means)), 2)
            spatial_cluster_p = _run_two_group_permutation(same_cl_means, twin_cl_means, n_perm=1000, seed=42)

        if n_clusters_same < config.MIN_SPATIAL_CLUSTERS or n_clusters_twins < config.MIN_SPATIAL_CLUSTERS:
            spatial_prereq_ok = False

    multiplicity_note = (
        f"Unadjusted two-sided test at alpha={config.MAX_P_VALUE}; exploratory across multiple cells/features "
        f"(stricter reference alpha=0.01 {'met' if (spatial_cluster_p is not None and spatial_cluster_p < 0.01) else 'not evaluated/not met'})."
    )

    shared_diag = dict(
        n_twins=n_twins,
        n_same_regime=n_same,
        n_spatial_clusters_same=n_clusters_same,
        n_spatial_clusters_twins=n_clusters_twins,
        min_twin_separation_m=min_sep_m,
        median_twin_separation_km=med_sep_km,
        candidate_pool_size=candidate_pool_size,
        caliper_pool_size=caliper_pool_size,
        caliper_tier=caliper_tier,
        overlap_ratio=round(caliper_pool_size / float(max(1, len(df))), 4),
        test_method="monte_carlo_permutation",
        pre_match_balance_smd=pre_smd_dict,
        pre_match_max_abs_smd=pre_max_smd,
        pre_match_mean_abs_smd=pre_mean_smd,
        confounder_balance_smd=smd_dict,
        max_abs_smd=max_abs_smd,
        mean_abs_smd=mean_abs_smd,
        balance_passed=balance_passed,
        balance_quality=balance_quality,
        balance_sensitivity=balance_sensitivity,
        multiplicity_note=multiplicity_note,
        unmeasured_confounders_note=unmeasured_note,
        twin_cell_ids=df.iloc[selected_indices]["cell_id"].tolist(),
    )

    # Prerequisite gates: cannot support valid inference -> status='not_testable' without placeholder p=1.0 / effect=0.0
    if not spatial_prereq_ok:
        output = TestHypothesisOutput(
            call_id=call_id,
            target_cell_id=cell_id,
            feature=feature,
            direction=direction,
            supported=False,
            status="not_testable",
            is_measured=False,
            effect_c=None,
            p_value=None,
            spatial_cluster_p_value=None,
            cluster_effect_c=None,
            reason=(
                f"Not testable: Insufficient independent 1 km spatial clusters "
                f"(same={n_clusters_same}, twins={n_clusters_twins}; minimum {config.MIN_SPATIAL_CLUSTERS} required per group) "
                f"to sustain valid spatial permutation inference."
            ),
            **shared_diag,
        )
        REGISTRY.record(call_id, output)
        return output

    if not balance_passed:
        output = TestHypothesisOutput(
            call_id=call_id,
            target_cell_id=cell_id,
            feature=feature,
            direction=direction,
            supported=False,
            status="not_testable",
            is_measured=False,
            effect_c=None,
            p_value=None,
            spatial_cluster_p_value=None,
            cluster_effect_c=None,
            reason=(
                f"Not testable: Post-match confounder balance prerequisite failed "
                f"(max |SMD|={max_abs_smd:.3f} vs {config.MAX_CONFOUNDER_SMD:.2f}, "
                f"mean |SMD|={mean_abs_smd:.3f} vs {config.MEAN_CONFOUNDER_SMD:.2f}; "
                f"pre-match max |SMD|={pre_max_smd:.3f}). Comparable balanced twins unavailable."
            ),
            **shared_diag,
        )
        REGISTRY.record(call_id, output)
        return output

    same_lsts = df.iloc[same_indices]["lst_c"].to_numpy(dtype=float)
    twin_lsts = df.iloc[selected_indices]["lst_c"].to_numpy(dtype=float)
    observed_effect = round(float(np.mean(same_lsts)) - float(np.mean(twin_lsts)), 2)
    p_value = _run_two_group_permutation(same_lsts, twin_lsts, n_perm=1000, seed=42)

    is_effect_sufficient = (observed_effect >= config.MIN_EFFECT_CELSIUS)
    is_cell_sig = (p_value < config.MAX_P_VALUE)
    is_spatial_sig = (spatial_cluster_p is None) or (spatial_cluster_p < config.MAX_P_VALUE)
    supported = is_effect_sufficient and is_cell_sig and is_spatial_sig
    status = "supported" if supported else "rejected"

    if supported:
        spatial_txt = f", 1km-cluster p={spatial_cluster_p:.4f}" if spatial_cluster_p is not None else ""
        marg_txt = (
            f" [Warning: marginal covariate balance max |SMD|={max_abs_smd:.3f} > {config.STRICT_CONFOUNDER_SMD:.2f}]"
            if balance_quality == "marginal"
            else ""
        )
        final_reason = (
            f"Observational temperature association supported by 1,000-iteration Monte Carlo permutation test "
            f"(p={p_value:.4f}{spatial_txt}, N_same={n_same}, N_twins={n_twins}, max |SMD|={max_abs_smd:.3f}, "
            f"balance={balance_quality}); indicates matched observational association, not causal proof.{marg_txt}"
        )
    else:
        reasons = []
        if not is_effect_sufficient:
            reasons.append(
                f"Observed temperature contrast ({observed_effect:+.2f}°C) is below policy threshold ({config.MIN_EFFECT_CELSIUS}°C)."
            )
        if not is_cell_sig:
            reasons.append(
                f"Temperature difference is not statistically significant in permutation test (p={p_value:.4f} >= {config.MAX_P_VALUE})."
            )
        elif not is_spatial_sig:
            reasons.append(
                f"Cell-level p={p_value:.4f} does not hold after 1 km spatial declustering (cluster p={spatial_cluster_p:.4f} >= {config.MAX_P_VALUE})."
            )
        final_reason = " ".join(reasons)

    output = TestHypothesisOutput(
        call_id=call_id,
        target_cell_id=cell_id,
        feature=feature,
        direction=direction,
        supported=supported,
        status=status,
        is_measured=True,
        effect_c=observed_effect,
        p_value=p_value,
        spatial_cluster_p_value=spatial_cluster_p,
        cluster_effect_c=cluster_effect_c,
        reason=final_reason,
        **shared_diag,
    )
    REGISTRY.record(call_id, output)
    return output


def estimate_effect(feature: str, delta: float) -> EstimateEffectOutput:
    """
    Compute methodologically consistent partial linear association and 95% confidence interval.
    Uses the IDENTICAL StandardScaler + Ridge(alpha=fitted_alpha) estimator from fit_model() for both
    the point estimate and B=150 spatial-block bootstrap replicates (falling back to row bootstrap only
    when geographic coordinates are absent or block count < 4). Uses local RNG (no global seed mutation).
    Explicitly labeled as 'observational_association' (not a validated cooling forecast).
    """
    call_id = REGISTRY.generate_call_id("estimate_effect")
    if feature not in FEATURE_COLUMNS:
        raise ValueError(f"Feature '{feature}' not in {FEATURE_COLUMNS}")

    if MODEL_MANAGER.model is None:
        MODEL_MANAGER.fit_model()

    df = MODEL_MANAGER.df
    fidx = FEATURE_COLUMNS.index(feature)
    unscaled_coef = MODEL_MANAGER.unscaled_coefs[feature]
    point_estimate = round(unscaled_coef * delta, 2)
    alpha = float(getattr(MODEL_MANAGER, "fitted_alpha", 1.0))

    X_raw = df[FEATURE_COLUMNS].to_numpy(dtype=float)
    y_vec = df["lst_c"].to_numpy(dtype=float)

    rng = np.random.default_rng(123)
    n_boot = 150
    boot_effects = np.empty(n_boot, dtype=float)

    block_indices: List[np.ndarray] = []
    if {"centroid_lon", "centroid_lat"}.issubset(df.columns) and len(df) >= 50:
        lon_b = pd.qcut(df["centroid_lon"], q=5, labels=False, duplicates="drop")
        lat_b = pd.qcut(df["centroid_lat"], q=5, labels=False, duplicates="drop")
        block_ids = lat_b.to_numpy(dtype=int) * 5 + lon_b.to_numpy(dtype=int)
        block_indices = [np.where(block_ids == b)[0] for b in np.unique(block_ids)]

    use_spatial_blocks = len(block_indices) >= 4
    if use_spatial_blocks:
        n_blocks = len(block_indices)
        for b in range(n_boot):
            chosen = rng.choice(n_blocks, size=n_blocks, replace=True)
            idx = np.concatenate([block_indices[c] for c in chosen])
            sc = StandardScaler().fit(X_raw[idx])
            scale_j = float(sc.scale_[fidx])
            if scale_j <= 1e-12:
                boot_effects[b] = 0.0
            else:
                reg = Ridge(alpha=alpha).fit(sc.transform(X_raw[idx]), y_vec[idx])
                boot_effects[b] = (float(reg.coef_[fidx]) / scale_j) * delta
        uncertainty_method = f"5x5 spatial block bootstrap (B={n_boot}, local RNG seed=123)"
    else:
        n_blocks = 0
        n_rows = len(df)
        for b in range(n_boot):
            idx = rng.integers(0, n_rows, size=n_rows)
            sc = StandardScaler().fit(X_raw[idx])
            scale_j = float(sc.scale_[fidx])
            if scale_j <= 1e-12:
                boot_effects[b] = 0.0
            else:
                reg = Ridge(alpha=alpha).fit(sc.transform(X_raw[idx]), y_vec[idx])
                boot_effects[b] = (float(reg.coef_[fidx]) / scale_j) * delta
        uncertainty_method = f"row bootstrap (B={n_boot}, local RNG seed=123)"

    ci_low = float(np.percentile(boot_effects, 2.5))
    ci_high = float(np.percentile(boot_effects, 97.5))

    output = EstimateEffectOutput(
        call_id=call_id,
        feature=feature,
        delta=delta,
        association_effect_c=point_estimate,
        ci_95_low=round(ci_low, 2),
        ci_95_high=round(ci_high, 2),
        label="observational_association",
        estimator_method=f"StandardScaler + Ridge(alpha={round(alpha, 4)}) matching fit_model",
        uncertainty_method=uncertainty_method,
        n_spatial_blocks=n_blocks,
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
def assign_code_confidence(
    p_value: Optional[float],
    effect_c: Optional[float],
    n_twins: int,
    balance_quality: Optional[str] = None,
) -> str:
    """
    Assigns confidence level strictly through deterministic code logic.
    Returns 'Unavailable' when hypothesis measurements are absent (e.g. not_testable),
    and caps confidence below 'High' when covariate balance is marginal.
    """
    if p_value is None or effect_c is None:
        return "Unavailable"
    if p_value < 0.01 and effect_c >= 1.5 and n_twins >= 15 and balance_quality != "marginal":
        return "High"
    elif p_value < 0.05 and effect_c >= config.MIN_EFFECT_CELSIUS and n_twins >= config.MIN_TWINS_COUNT:
        return "Medium"
    else:
        return "Low"

def _lookup_test_record(
    call_id: str,
    allowed_registry: Optional[Dict[str, Any]],
) -> Optional[Any]:
    """Retrieve a tool output record strictly from the scoped registry (or global REGISTRY)."""
    if allowed_registry is not None:
        raw = allowed_registry.get(call_id)
    else:
        raw = REGISTRY.get(call_id)
    if isinstance(raw, dict) and {"call_id", "target_cell_id", "feature", "status"}.issubset(raw.keys()):
        return TestHypothesisOutput.model_validate(raw)
    return raw


def _validate_claim_citations(
    claim_feature: str,
    cited_call_ids: List[str],
    expected_status: str,
    card_cell_id: int,
    allowed_registry: Optional[Dict[str, Any]],
    errors: List[str],
) -> Optional[TestHypothesisOutput]:
    """
    Validate all cited_call_ids on a single claim against verified TestHypothesisOutput records.
    Rejects empty citations, nonexistent call_ids, non-test tools, wrong cell_id, mismatched feature,
    and mismatched status ('supported', 'rejected', 'not_testable').
    """
    if not cited_call_ids:
        errors.append(
            f"{expected_status} hypothesis '{claim_feature}' omitted required cited_call_ids."
        )
        return None

    matched: Optional[TestHypothesisOutput] = None
    claim_invalid = False
    for cid in cited_call_ids:
        rec = _lookup_test_record(cid, allowed_registry)
        if rec is None:
            errors.append(
                f"{expected_status} hypothesis '{claim_feature}' cites nonexistent or out-of-scope call_id '{cid}'."
            )
            claim_invalid = True
            continue
        if not isinstance(rec, TestHypothesisOutput):
            errors.append(
                f"{expected_status} hypothesis '{claim_feature}' cites unrelated tool call '{cid}' ({type(rec).__name__})."
            )
            claim_invalid = True
            continue
        if rec.target_cell_id != card_cell_id:
            errors.append(
                f"{expected_status} hypothesis '{claim_feature}' cites call '{cid}' for Cell #{rec.target_cell_id}, expected Cell #{card_cell_id}."
            )
            claim_invalid = True
            continue
        if rec.feature != claim_feature:
            errors.append(
                f"{expected_status} hypothesis '{claim_feature}' cites call '{cid}' tested on mismatched feature '{rec.feature}'."
            )
            claim_invalid = True
            continue
        if rec.status != expected_status:
            errors.append(
                f"Hypothesis '{claim_feature}' claimed status '{expected_status}' but call '{cid}' has verified status '{rec.status}'."
            )
            claim_invalid = True
            continue
        if expected_status == "supported" and (
            not rec.supported
            or not rec.is_measured
            or rec.effect_c is None
            or rec.p_value is None
        ):
            errors.append(
                f"Cause '{claim_feature}' cites call '{cid}' lacking verified measured support."
            )
            claim_invalid = True
            continue
        if matched is None:
            matched = rec

    if claim_invalid or matched is None:
        return None
    return matched


def validate_and_correct_work_card(
    card: WorkCard,
    allowed_registry: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, List[str], WorkCard]:
    """
    Strict evidence validator:
    - Every supported, rejected, and not_testable claim must cite a valid matching test_hypothesis call_id.
    - Verifies cell_id, feature, outcome status, and registry existence.
    - Rejects nonexistent/unrelated call_ids and never silently keeps unsupported claims.
    - Overrides numbers, confidence ratings, and mathematical reasons from deterministic code outputs.
    - Injects code-supplied policy interventions strictly for verified supported causes.
    """
    errors: List[str] = []

    # 1. Validate supported causes
    validated_supported: List[SupportedCause] = []
    seen_supported = set()
    for sc in card.supported_causes:
        matching_output = _validate_claim_citations(
            claim_feature=sc.feature,
            cited_call_ids=sc.cited_call_ids,
            expected_status="supported",
            card_cell_id=card.cell_id,
            allowed_registry=allowed_registry,
            errors=errors,
        )
        if matching_output is None:
            continue
        dedup_key = (sc.feature, matching_output.call_id)
        if dedup_key in seen_supported:
            continue
        seen_supported.add(dedup_key)

        true_effect = matching_output.effect_c
        true_p = matching_output.p_value
        true_twins = matching_output.n_twins
        true_conf = assign_code_confidence(
            true_p,
            true_effect,
            true_twins,
            balance_quality=matching_output.balance_quality,
        )

        validated_supported.append(
            SupportedCause(
                feature=matching_output.feature,
                effect_c=true_effect,
                p_value=true_p,
                n_twins=true_twins,
                cited_call_ids=[matching_output.call_id],
                confidence=true_conf,
            )
        )

    # 2. Validate rejected hypotheses strictly (cannot invent reasons or fake call_ids, cannot include not_testable)
    validated_rejected: List[RejectedHypothesis] = []
    seen_rejected = set()
    for rh in card.rejected_hypotheses:
        matching_output = _validate_claim_citations(
            claim_feature=rh.feature,
            cited_call_ids=rh.cited_call_ids,
            expected_status="rejected",
            card_cell_id=card.cell_id,
            allowed_registry=allowed_registry,
            errors=errors,
        )
        if matching_output is None:
            continue
        dedup_key = (rh.feature, matching_output.call_id)
        if dedup_key in seen_rejected:
            continue
        seen_rejected.add(dedup_key)

        validated_rejected.append(
            RejectedHypothesis(
                feature=matching_output.feature,
                reason=matching_output.reason,
                status="rejected",
                cited_call_ids=[matching_output.call_id],
            )
        )

    # 3. Validate not_testable hypotheses strictly
    validated_not_testable: List[NotTestableHypothesis] = []
    seen_not_testable = set()
    for nt in card.not_testable_hypotheses:
        matching_output = _validate_claim_citations(
            claim_feature=nt.feature,
            cited_call_ids=nt.cited_call_ids,
            expected_status="not_testable",
            card_cell_id=card.cell_id,
            allowed_registry=allowed_registry,
            errors=errors,
        )
        if matching_output is None:
            continue
        dedup_key = (nt.feature, matching_output.call_id)
        if dedup_key in seen_not_testable:
            continue
        seen_not_testable.add(dedup_key)

        validated_not_testable.append(
            NotTestableHypothesis(
                feature=matching_output.feature,
                reason=matching_output.reason,
                status="not_testable",
                cited_call_ids=[matching_output.call_id],
            )
        )

    # 4. Supply code-enforced interventions strictly for verified supported causes
    interventions: List[InterventionOption] = []
    for sc in validated_supported:
        interventions.extend(get_intervention_options(sc.feature))

    card.supported_causes = validated_supported
    card.rejected_hypotheses = validated_rejected
    card.not_testable_hypotheses = validated_not_testable
    card.fix_options = interventions
    card.evidence_validated = len(errors) == 0
    card.validation_errors = list(errors)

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
                "delta": {"type": "number", "description": "Hypothetical increase or change in feature value"}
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

