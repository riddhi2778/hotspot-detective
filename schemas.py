"""
Hotspot Detective: Pydantic Schemas (schemas.py)
Data models for tool inputs, tool outputs, citations, and the final validated work card.
"""

from typing import List, Dict, Any, Optional, Tuple, Literal
from pydantic import BaseModel, Field

# -----------------------------------------------------------------------------
# 1. Tool Outputs
# -----------------------------------------------------------------------------
class FeatureEvidence(BaseModel):
    feature: str
    value: float
    city_mean: float
    city_median: float
    percentile: float
    contribution_c: float = Field(
        ...,
        description="Linear/additive contribution in °C relative to the city mean"
    )

class CellEvidenceOutput(BaseModel):
    call_id: str
    cell_id: int
    centroid_lon: float
    centroid_lat: float
    observed_lst_c: float
    predicted_lst_c: float
    excess_lst_c: float = Field(
        ...,
        description="Model residual heat (observed_lst_c - Ridge predicted_lst_c)"
    )
    city_median_lst_c: float
    excess_over_median_c: float = Field(
        default=0.0,
        description="Observed heat minus citywide median LST (observed_lst_c - city_median_lst_c)"
    )
    population: float
    features: Dict[str, FeatureEvidence]

class FindTwinsOutput(BaseModel):
    call_id: str
    target_cell_id: int
    match_on: List[str]
    k: int
    twin_cell_ids: List[int]
    target_lst_c: float
    twins_mean_lst_c: float
    twins_std_lst_c: float
    twins_min_lst_c: float
    twins_max_lst_c: float
    temp_diff_c: float

class TestHypothesisOutput(BaseModel):
    call_id: str
    target_cell_id: int
    feature: str
    direction: str  # "lower" or "higher"
    supported: bool
    status: Literal["supported", "rejected", "not_testable"] = "rejected"
    is_measured: bool = True
    effect_c: Optional[float] = Field(
        default=None,
        description="Observed temperature difference (°C) between matched groups; None when not_testable"
    )
    p_value: Optional[float] = Field(
        default=None,
        description="Cell-level Monte Carlo permutation p-value; None when not_testable"
    )
    spatial_cluster_p_value: Optional[float] = Field(
        default=None,
        description="1 km spatial-cluster declustered permutation sensitivity p-value"
    )
    cluster_effect_c: Optional[float] = None
    n_twins: int
    n_same_regime: int = 1
    n_spatial_clusters_same: Optional[int] = None
    n_spatial_clusters_twins: Optional[int] = None
    min_twin_separation_m: Optional[float] = None
    median_twin_separation_km: Optional[float] = None
    candidate_pool_size: int = 0
    caliper_pool_size: int = 0
    caliper_tier: Optional[str] = None
    overlap_ratio: Optional[float] = None
    test_method: str = "monte_carlo_permutation"
    pre_match_balance_smd: Optional[Dict[str, float]] = None
    pre_match_max_abs_smd: Optional[float] = None
    pre_match_mean_abs_smd: Optional[float] = None
    confounder_balance_smd: Optional[Dict[str, float]] = None
    max_abs_smd: Optional[float] = None
    mean_abs_smd: Optional[float] = None
    balance_passed: Optional[bool] = None
    balance_quality: Optional[str] = None  # "good", "acceptable", "marginal", "poor_incomparable"
    balance_sensitivity: Optional[Dict[str, bool]] = None
    multiplicity_note: Optional[str] = None
    unmeasured_confounders_note: Optional[str] = None
    reason: str
    twin_cell_ids: List[int]

class EstimateEffectOutput(BaseModel):
    call_id: str
    feature: str
    delta: float
    association_effect_c: float
    ci_95_low: float
    ci_95_high: float
    label: str = "observational_association"
    estimator_method: str = "StandardScaler + Ridge (consistent alpha)"
    uncertainty_method: str = "spatial_block_bootstrap"
    n_spatial_blocks: int = 0
    interpretation_note: str = (
        "Observational partial association in a compositional land-cover design; not a validated causal intervention forecast."
    )

class FitModelOutput(BaseModel):
    call_id: str
    r2_score: float
    mae_c: float
    n_cells: int
    feature_importances: Dict[str, float]
    study_area_label: str = "Jaipur Bounding-Box Study Area (BBOX_WGS84, not official municipal boundary)"
    random_cv_r2_folds: List[float] = Field(default_factory=list)
    random_cv_mae_folds: List[float] = Field(default_factory=list)
    spatial_cv_r2: Optional[float] = None
    spatial_cv_mae_c: Optional[float] = None
    spatial_cv_r2_folds: List[float] = Field(default_factory=list)
    spatial_cv_mae_folds: List[float] = Field(default_factory=list)
    spatial_checkerboard_cv_r2: Optional[float] = None
    spatial_checkerboard_cv_mae_c: Optional[float] = None
    spatial_checkerboard_cv_r2_folds: List[float] = Field(default_factory=list)
    spatial_checkerboard_cv_mae_folds: List[float] = Field(default_factory=list)
    spatial_cv_method: Optional[str] = None
    residual_morans_i: Optional[float] = None
    geographic_generalization_gap_r2: Optional[float] = None
    collinearity_and_spec_diagnostics: Dict[str, Any] = Field(default_factory=dict)
    study_area_baseline_stats: Dict[str, Any] = Field(default_factory=dict)

# -----------------------------------------------------------------------------
# 2. Work Card Schemas
# -----------------------------------------------------------------------------
class InterventionOption(BaseModel):
    intervention: str
    linked_cause: str
    associated_effect: str

class SupportedCause(BaseModel):
    feature: str
    effect_c: float
    p_value: float
    n_twins: int
    cited_call_ids: List[str]
    confidence: str = Field(
        ...,
        description="Assigned strictly by deterministic code (High, Medium, Low)"
    )

class RejectedHypothesis(BaseModel):
    feature: str
    reason: str
    status: Literal["rejected"] = "rejected"
    cited_call_ids: List[str]

class NotTestableHypothesis(BaseModel):
    feature: str
    reason: str
    status: Literal["not_testable"] = "not_testable"
    cited_call_ids: List[str]

class CriticEvaluation(BaseModel):
    feature: str
    verdict: str  # "Agrees" or "Challenges"
    rationale: str

class CriticResult(BaseModel):
    call_id: str
    model: str
    execution_mode: Literal["live_api", "offline_emulator", "simulated_fallback", "skipped"] = "offline_emulator"
    fallback_reason: Optional[str] = None
    evaluations: List[CriticEvaluation]

class WorkCard(BaseModel):
    cell_id: int
    centroid: Tuple[float, float]
    observed_heat: float
    excess_heat: float
    residual_excess_heat: Optional[float] = None
    city_median_excess_heat: Optional[float] = None
    population: Optional[float] = None
    dataset_version: Optional[str] = None
    execution_mode: str = "offline_emulator"
    supported_causes: List[SupportedCause]
    rejected_hypotheses: List[RejectedHypothesis]
    not_testable_hypotheses: List[NotTestableHypothesis] = Field(default_factory=list)
    fix_options: List[InterventionOption]
    critic_result: Optional[CriticResult] = None
    evidence_validated: bool = True
    validation_errors: List[str] = Field(default_factory=list)
    caveats: List[str] = Field(
        default_factory=lambda: [
            "Matched twin differences and Ridge slopes are observational associations, not proven causal effects.",
            "Satellite observations reflect Apr-Jun 2026 daytime land surface temperature (LST), not ambient air temperature.",
            "WorldCover (2021), WorldPop (2020), and Copernicus DEM are historical supporting datasets, not 2026 acquisitions.",
            "Thermal data resolution is 300m zonally aggregated from 30m Landsat 8/9 Level-2 thermal infrared bands."
        ]
    )

