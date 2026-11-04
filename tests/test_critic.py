"""
Unit tests and acceptance tests for the Wonder Critic (critic.py)
Validates second-opinion evaluations, Agrees/Challenges verdicts,
persistence of challenged causes on the card, and review of top 10 cells.
"""

import pytest
import config
import critic
import tools
from schemas import (
    WorkCard,
    SupportedCause,
    RejectedHypothesis,
    CriticResult,
)

def test_critic_review_schema_and_verdicts():
    """Verify that Wonder critic outputs Agrees or Challenges with rationale and never deletes causes."""
    # Ensure baseline model is ready
    tools.fit_model()
    
    # Run test_hypothesis on a real cell to populate registry
    test_res_tree = tools.test_hypothesis(17, "tree_frac", "lower")
    test_res_bare = tools.test_hypothesis(17, "bare_frac", "higher")

    test_card = WorkCard(
        cell_id=17,
        centroid=(75.82, 26.92),
        observed_heat=49.5,
        excess_heat=2.3,
        population=18000,
        supported_causes=[
            SupportedCause(
                feature="tree_frac",
                effect_c=test_res_tree.effect_c,
                p_value=test_res_tree.p_value,
                n_twins=test_res_tree.n_twins,
                cited_call_ids=[test_res_tree.call_id],
                confidence="High"
            ),
            SupportedCause(
                feature="bare_frac",
                effect_c=1.2,
                p_value=0.04,
                n_twins=9,
                cited_call_ids=[test_res_bare.call_id],
                confidence="Low"
            )
        ],
        rejected_hypotheses=[],
        fix_options=[]
    )

    initial_cause_count = len(test_card.supported_causes)
    reviewed_card = critic.review_card(test_card)

    # 1. Critic result presence
    assert reviewed_card.critic_result is not None
    assert reviewed_card.critic_result.model == config.MODEL_WONDER
    assert reviewed_card.critic_result.call_id.startswith("call_critic_")

    # 2. Evaluations check
    evals = reviewed_card.critic_result.evaluations
    assert len(evals) == initial_cause_count
    for ev in evals:
        assert ev.verdict in ["Agrees", "Challenges"]
        assert len(ev.rationale) > 10
        assert ev.feature in ["tree_frac", "bare_frac"]

    # 3. Rule: Challenged cause is flagged, NOT silently removed
    assert len(reviewed_card.supported_causes) == initial_cause_count

def test_review_top_cells_acceptance():
    """
    Milestone 4 Acceptance Test:
    Reviews top hotspot cells with Muse Wonder and ensures each card has a valid review.
    """
    reviewed_cards = critic.review_top_cells(top_count=3)
    assert len(reviewed_cards) == 3

    for card in reviewed_cards:
        assert card.critic_result is not None
        assert card.critic_result.model == config.MODEL_WONDER
        assert isinstance(card.critic_result.evaluations, list)
        # Verify card structure remains valid
        assert card.observed_heat > 35.0
        assert len(card.caveats) >= 3

