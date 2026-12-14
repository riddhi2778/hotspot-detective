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

    # 4. Check supported causes, rejected hypotheses, and not_testable outcomes are separated
    total_hypotheses_tested = (
        len(validated_card.supported_causes)
        + len(validated_card.rejected_hypotheses)
        + len(validated_card.not_testable_hypotheses)
    )
    assert total_hypotheses_tested > 0, "No hypotheses were tested!"
    for rh in validated_card.rejected_hypotheses:
        assert rh.status == "rejected"
        assert "not testable" not in rh.reason.lower()
        assert "exogenous control" not in rh.reason.lower()
    for nt in validated_card.not_testable_hypotheses:
        assert nt.status == "not_testable"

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
        assert result["execution_mode"] in ["live_api", "offline_emulator", "simulated_fallback"]
        assert card.dataset_version is not None
        assert card.dataset_version.startswith("observed-")


def test_mocked_multiturn_openai_tool_calling_and_separation(tmp_path, monkeypatch):
    """
    Verify live multi-step OpenAI tool-calling format in messages, separate internal execution records,
    multiple tool results in a single turn matched by tool_call_id, and 3-way outcome routing.
    """
    import json
    from types import SimpleNamespace
    import llm

    monkeypatch.setattr(config, "CALLS_LOG_PATH", tmp_path / "calls.jsonl")
    monkeypatch.setattr(config, "LOGS_DIR", tmp_path)
    monkeypatch.setattr(llm, "has_live_api_key", lambda: True)

    tools.MODEL_MANAGER.df = None
    tools.fit_model()
    target_cell_id = 120

    captured_turns = []

    def _mock_call_meta_model(messages, **kwargs):
        # Snapshot exact messages passed to API on each turn
        captured_turns.append([dict(m) for m in messages])
        turn_idx = len(captured_turns)

        if turn_idx == 1:
            # Turn 1: model emits TWO parallel tool calls (one testable feature, one exogenous control)
            tc1 = SimpleNamespace(
                id="call_api_tree",
                type="function",
                function=SimpleNamespace(
                    name="test_hypothesis",
                    arguments=json.dumps({"cell_id": target_cell_id, "feature": "tree_frac", "direction": "lower"}),
                ),
            )
            tc2 = SimpleNamespace(
                id="call_api_ctrl",
                type="function",
                function=SimpleNamespace(
                    name="test_hypothesis",
                    arguments=json.dumps({"cell_id": target_cell_id, "feature": "dist_water_m", "direction": "higher"}),
                ),
            )
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=[tc1, tc2]))])

        # Turn 2: model sees BOTH tool responses in OpenAI format and submits final work card
        assistant_msg = messages[-3]
        assert assistant_msg["role"] == "assistant"
        assert len(assistant_msg["tool_calls"]) == 2
        for tc_sent in assistant_msg["tool_calls"]:
            assert tc_sent["type"] == "function"
            assert "function" in tc_sent and isinstance(tc_sent["function"]["arguments"], str)
            assert "args" not in tc_sent  # Internal tool execution dicts must NOT pollute API messages

        tool_msg_1 = messages[-2]
        tool_msg_2 = messages[-1]
        assert tool_msg_1["role"] == "tool" and tool_msg_1["tool_call_id"] == "call_api_tree"
        assert tool_msg_2["role"] == "tool" and tool_msg_2["tool_call_id"] == "call_api_ctrl"

        res_tree = json.loads(tool_msg_1["content"])
        res_ctrl = json.loads(tool_msg_2["content"])

        submit_args = {
            "cell_id": target_cell_id,
            "supported_causes": [
                {
                    "feature": "tree_frac",
                    "cited_call_ids": [res_tree["call_id"]],
                    "reasoning": "Low trees associated with hotter LST",
                }
            ] if res_tree["status"] == "supported" else [],
            "rejected_hypotheses": [],
            "not_testable_hypotheses": [
                {
                    "feature": "dist_water_m",
                    "cited_call_ids": [res_ctrl["call_id"]],
                    "reason": res_ctrl["reason"],
                }
            ],
        }
        tc_submit = SimpleNamespace(
            id="call_api_submit",
            type="function",
            function=SimpleNamespace(
                name="submit_work_card",
                arguments=json.dumps(submit_args),
            ),
        )
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Submitting.", tool_calls=[tc_submit]))])

    monkeypatch.setattr(llm, "call_meta_model", _mock_call_meta_model)

    final_state = agent.investigate_cell(target_cell_id)
    assert len(captured_turns) == 2
    assert final_state["execution_mode"] == "live_api"
    assert final_state["pending_tool_calls"] == []
    # Internal execution records stay separate from OpenAI conversation messages
    exec_names = [r["tool_name"] for r in final_state["tool_execution_records"]]
    assert exec_names == ["get_cell_evidence", "test_hypothesis", "test_hypothesis", "submit_work_card"]

    card = WorkCard.model_validate(final_state["work_card"])
    assert card.evidence_validated is True
    assert len(card.supported_causes) == 1
    assert card.supported_causes[0].feature == "tree_frac"
    assert len(card.not_testable_hypotheses) == 1
    assert card.not_testable_hypotheses[0].feature == "dist_water_m"
    assert card.rejected_hypotheses == []


def test_failed_work_card_validation_consistency(tmp_path, monkeypatch):
    """Failed evidence validation must NOT set is_finished=True or report submitted_and_validated."""
    import json
    from types import SimpleNamespace
    import llm

    tools.MODEL_MANAGER.df = None
    tools.fit_model()
    ev = tools.get_cell_evidence(120)

    # 1. Direct tool_execution_node check with fabricated call_id
    bad_submit_state = {
        "cell_id": 120,
        "step_count": 2,
        "messages": [],
        "pending_tool_calls": [{
            "id": "tc_bad_1",
            "name": "submit_work_card",
            "args": {
                "cell_id": 120,
                "supported_causes": [{
                    "feature": "tree_frac",
                    "cited_call_ids": ["call_fabricated_does_not_exist"],
                }],
                "rejected_hypotheses": [],
            },
        }],
        "tool_execution_records": [],
        "evidence": ev.model_dump(),
        "tool_results": {ev.call_id: ev.model_dump()},
        "work_card": None,
        "is_finished": False,
        "summary": "",
        "execution_mode": "offline_emulator",
        "fallback_reason": None,
        "dataset_version": "observed-fbb88d2a93b3",
    }
    exec_out = agent.tool_execution_node(bad_submit_state)
    assert exec_out["is_finished"] is False
    assert exec_out["work_card"]["evidence_validated"] is False
    assert len(exec_out["work_card"]["validation_errors"]) >= 1
    assert "validation failed" in exec_out["summary"].lower()
    tool_resp = json.loads(exec_out["messages"][0]["content"])
    assert tool_resp["status"] == "validation_failed"
    assert tool_resp["is_valid"] is False

    # 2. End-to-end mocked live loop that always submits invalid citations stops at step cap with is_finished=False
    monkeypatch.setattr(config, "CALLS_LOG_PATH", tmp_path / "calls.jsonl")
    monkeypatch.setattr(config, "LOGS_DIR", tmp_path)
    monkeypatch.setattr(llm, "has_live_api_key", lambda: True)

    def _always_bad_submit(messages, **kwargs):
        tc = SimpleNamespace(
            id="tc_bad_loop",
            type="function",
            function=SimpleNamespace(
                name="submit_work_card",
                arguments=json.dumps({
                    "cell_id": 120,
                    "supported_causes": [{"feature": "tree_frac", "cited_call_ids": ["fake_call"]}],
                    "rejected_hypotheses": [],
                }),
            ),
        )
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Submit.", tool_calls=[tc]))])

    monkeypatch.setattr(llm, "call_meta_model", _always_bad_submit)
    final_bad = agent.investigate_cell(120)
    assert final_bad["is_finished"] is False
    assert final_bad["work_card"]["evidence_validated"] is False
    assert final_bad["step_count"] >= config.MAX_STEPS_PER_CELL

