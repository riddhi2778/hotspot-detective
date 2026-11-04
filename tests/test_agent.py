"""
Unit tests and acceptance tests for LangGraph agent loop (agent.py)
Validates top target ranking, multi-step investigation, hypothesis testing,
rejection and support, and work card validation across hot cells.
"""

import pytest
import pandas as pd
import numpy as np

import config
import agent
import tools
from schemas import WorkCard

def test_top_target_cells_ranking():
    """Verify top 25 target hotspots are ranked by Excess Heat * Population."""
    top_df = agent.get_top_target_cells(count=25)
    assert len(top_df) == 25
    assert "priority_score" in top_df.columns
    assert "excess_heat_c" in top_df.columns
    assert "pop" in top_df.columns
    
    # Must be monotonically non-increasing (sorted descending)
    scores = top_df["priority_score"].values
    assert (np.diff(scores) <= 0).all(), "Priority scores are not sorted descending!"
    
    # Population must be positive for top priority hotspots
    assert (top_df["pop"] > 0).all()

def test_agent_investigation_acceptance():
    """
    CRITICAL ACCEPTANCE TEST FOR MILESTONE 3:
    Investigates a hot cell and verifies:
    1. Loop completes within guardrail step cap (<= 8 steps).
    2. Gathers evidence and records call receipts.
    3. Traces show both testing and reasoning.
    4. Work card validates cleanly.
    5. At least one hypothesis supported or rejected with mathematical reasoning.
    6. Code sets confidence score and supplies policy fixes.
    """
    top_df = agent.get_top_target_cells(count=5)
    target_cell_id = int(top_df.iloc[0]["cell_id"])

    state = agent.investigate_cell(target_cell_id)

    # 1. Step cap guardrail
    assert state["step_count"] <= config.MAX_STEPS_PER_CELL, f"Exceeded max 8 steps: {state['step_count']}"

    # 2. Evidence presence
    assert state["evidence"] is not None
    assert state["evidence"]["cell_id"] == target_cell_id

    # 3. Work card validation
    card_dict = state["work_card"]
    assert card_dict is not None, "Work card was not produced!"
    
    # Must validate cleanly against Pydantic model
    validated_card = WorkCard.model_validate(card_dict)
    assert validated_card.cell_id == target_cell_id
    assert validated_card.observed_heat > 35.0

    # 4. Check supported causes and rejected hypotheses
    total_hypotheses_tested = len(validated_card.supported_causes) + len(validated_card.rejected_hypotheses)
    assert total_hypotheses_tested > 0, "No hypotheses were tested!"

    # 5. Check that confidence is code-assigned
    for sc in validated_card.supported_causes:
        assert sc.confidence in ["High", "Medium", "Low"]
        assert sc.effect_c >= config.MIN_EFFECT_CELSIUS
        assert sc.p_value < config.MAX_P_VALUE
        assert sc.n_twins >= config.MIN_TWINS_COUNT

    # 6. Check that code-supplied interventions are attached
    if len(validated_card.supported_causes) > 0:
        assert len(validated_card.fix_options) > 0
        assert validated_card.fix_options[0].linked_cause in [sc.feature for sc in validated_card.supported_causes]

def test_batch_investigate_5_cells_acceptance():
    """
    Milestone 3 requirement: agent loop works for 5 cells with validated cards.
    """
    top_df = agent.get_top_target_cells(count=5)
    
    for idx, row in top_df.iterrows():
        cell_id = int(row["cell_id"])
        result = agent.investigate_cell(cell_id)
        assert result["work_card"] is not None
        card = WorkCard.model_validate(result["work_card"])
        assert card.cell_id == cell_id
        assert card.observed_heat > 35.0
        assert len(card.caveats) >= 3

