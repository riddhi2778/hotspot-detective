"""
Hotspot Detective: Pydantic Schemas (schemas.py)
Data models for tool inputs, tool outputs, citations, and the final validated work card.
"""

from typing import List, Dict, Any, Optional, Tuple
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
    excess_lst_c: float
    city_median_lst_c: float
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
    status: str = "rejected"  # "supported", "rejected", or "not_testable"
    effect_c: float = Field(
        ...,
        description="Temperature reduction in °C observed in counterfactual twins"
    )
    p_value: float
    n_twins: int
    reason: str
    twin_cell_ids: List[int]

class EstimateEffectOutput(BaseModel):
    call_id: str
    feature: str
    delta: float
    association_effect_c: float
    ci_95_low: float
    ci_95_high: float
    label: str = "association"

class FitModelOutput(BaseModel):
    call_id: str
    r2_score: float
    mae_c: float
    n_cells: int
    feature_importances: Dict[str, float]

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
    cited_call_ids: List[str]

class CriticEvaluation(BaseModel):
    feature: str
    verdict: str  # "Agrees" or "Challenges"
    rationale: str

class CriticResult(BaseModel):
    call_id: str
    model: str
    evaluations: List[CriticEvaluation]

class WorkCard(BaseModel):
    cell_id: int
    centroid: Tuple[float, float]
    observed_heat: float
    excess_heat: float
    population: Optional[float] = None
    supported_causes: List[SupportedCause]
    rejected_hypotheses: List[RejectedHypothesis]
    fix_options: List[InterventionOption]
    critic_result: Optional[CriticResult] = None
    caveats: List[str] = Field(
        default_factory=lambda: [
            "Associations are observational and do not constitute absolute causal proof.",
            "Satellite observations reflect daytime land surface temperature (LST), not ambient air temperature.",
            "Thermal data resolution is 300m aggregated from Landsat 8/9 Level-2 thermal infrared sensors."
        ]
    )

