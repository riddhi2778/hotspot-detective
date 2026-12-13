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


def test_critic_execution_modes_skipped_offline_and_fallback(tmp_path, monkeypatch):
    """Verify critic reports 'skipped' when no causes exist, and distinguishes offline_emulator vs simulated_fallback vs live_api."""
    import json
    from types import SimpleNamespace
    import llm

    monkeypatch.setattr(config, "CALLS_LOG_PATH", tmp_path / "calls.jsonl")
    monkeypatch.setattr(config, "LOGS_DIR", tmp_path)
    tools.MODEL_MANAGER.df = None
    tools.fit_model()

    # 1. No supported causes -> MUST report 'skipped' even if MODEL_API_KEY is present, and never call Meta API
    monkeypatch.setattr(llm, "has_live_api_key", lambda: True)
    def _fail_if_called(**kwargs):
        raise AssertionError("Critic should not call Meta API when supported_causes is empty!")
    monkeypatch.setattr(llm, "call_meta_model", _fail_if_called)

    empty_card = WorkCard(
        cell_id=120,
        centroid=(75.8, 26.9),
        observed_heat=48.0,
        excess_heat=2.0,
        dataset_version="observed-test",
        supported_causes=[],
        rejected_hypotheses=[],
        fix_options=[],
    )
    res_empty = critic.review_card(empty_card)
    assert res_empty.critic_result is not None
    assert res_empty.critic_result.execution_mode == "skipped"
    assert res_empty.critic_result.evaluations == []

    # Prepare a card with 1 valid supported cause
    sup_res = tools.test_hypothesis(120, "tree_frac", "lower")
    card_with_cause = WorkCard(
        cell_id=120,
        centroid=(75.8, 26.9),
        observed_heat=48.0,
        excess_heat=2.0,
        dataset_version="observed-test",
        supported_causes=[
            SupportedCause(
                feature="tree_frac",
                effect_c=sup_res.effect_c,
                p_value=sup_res.p_value,
                n_twins=sup_res.n_twins,
                cited_call_ids=[sup_res.call_id],
                confidence="High",
            )
        ],
        rejected_hypotheses=[],
        fix_options=[],
    )

    # 2. Missing credentials -> offline_emulator
    monkeypatch.setattr(llm, "has_live_api_key", lambda: False)
    res_offline = critic.review_card(card_with_cause.model_copy(deep=True))
    assert res_offline.critic_result.execution_mode == "offline_emulator"
    assert res_offline.critic_result.fallback_reason == "MODEL_API_KEY not configured"
    assert len(res_offline.critic_result.evaluations) == 1

    # 3. API failure with secret in exception -> simulated_fallback with sanitized reason
    monkeypatch.setattr(llm, "has_live_api_key", lambda: True)
    def _raise_api_err(**kwargs):
        raise RuntimeError("401 Unauthorized Bearer secret_token_99999")
    monkeypatch.setattr(llm, "call_meta_model", _raise_api_err)
    res_fallback = critic.review_card(card_with_cause.model_copy(deep=True))
    assert res_fallback.critic_result.execution_mode == "simulated_fallback"
    assert "secret_token_99999" not in (res_fallback.critic_result.fallback_reason or "")
    assert "[REDACTED]" in (res_fallback.critic_result.fallback_reason or "")

    # 4. Complete valid live API response -> live_api
    def _fake_live_critic(**kwargs):
        payload = json.dumps({
            "evaluations": [{
                "feature": "tree_frac",
                "verdict": "Agrees",
                "rationale": "Strong matched contrast across balanced covariates.",
            }]
        })
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=payload))])
    monkeypatch.setattr(llm, "call_meta_model", _fake_live_critic)
    res_live = critic.review_card(card_with_cause.model_copy(deep=True))
    assert res_live.critic_result.execution_mode == "live_api"
    assert res_live.critic_result.fallback_reason is None
    assert res_live.critic_result.evaluations[0].verdict == "Agrees"

