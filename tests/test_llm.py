"""
Smoke tests for llm.py (Meta Model API client and telemetry logger)
"""

import os
import json
import pytest
from pathlib import Path

import config
import llm

def test_model_allowlist_enforcement():
    """Ensure llm.py rejects any model not in config.ALLOWED_MODELS."""
    with pytest.raises(llm.ModelNotAllowedError):
        llm.call_meta_model(
            messages=[{"role": "user", "content": "ping"}],
            model="unauthorized-model-99",
        )

def test_telemetry_logging(tmp_path, monkeypatch):
    """Verify that every call appends correct schema to calls.jsonl."""
    test_log_file = tmp_path / "calls.jsonl"
    monkeypatch.setattr(config, "CALLS_LOG_PATH", test_log_file)
    monkeypatch.setattr(config, "LOGS_DIR", tmp_path)

    record = llm.log_call_telemetry(
        model=config.MODEL_SPARK,
        role="agent_test",
        input_tokens=120,
        output_tokens=45,
        latency_ms=350.5,
        tool_names=["get_cell_evidence"],
        cost_usd=0.00012,
        cell_id=42,
    )

    assert test_log_file.exists()
    with open(test_log_file, "r", encoding="utf-8") as f:
        lines = f.readlines()
        assert len(lines) == 1
        logged = json.loads(lines[0])
        assert logged["model"] == config.MODEL_SPARK
        assert logged["role"] == "agent_test"
        assert logged["input_tokens"] == 120
        assert logged["output_tokens"] == 45
        assert logged["total_tokens"] == 165
        assert logged["latency_ms"] == 350.5
        assert logged["tool_names"] == ["get_cell_evidence"]
        assert logged["cell_id"] == 42
        assert logged["is_live_api"] is True
        assert logged["token_source"] == "api_usage"
        assert logged["actual_api_total_tokens"] == 165
        assert logged["estimated_tokens"] == 0
        assert "timestamp" in logged


def test_telemetry_distinguishes_offline_estimates_and_redacts_secrets(tmp_path, monkeypatch):
    """Ensure offline/fallback calls log estimated_tokens (not actual API tokens), dataset_version, and redact keys."""
    test_log_file = tmp_path / "calls.jsonl"
    monkeypatch.setattr(config, "CALLS_LOG_PATH", test_log_file)
    monkeypatch.setattr(config, "LOGS_DIR", tmp_path)
    monkeypatch.setenv(config.MODEL_ENV_KEY_NAME, "super_secret_meta_key_abc123")

    rec = llm.log_call_telemetry(
        model=config.MODEL_SPARK,
        role="agent_loop_fallback",
        input_tokens=300,
        output_tokens=90,
        latency_ms=0.0,
        tool_names=["test_hypothesis"],
        cost_usd=0.99,  # Must be forced to 0.0 for non-live calls
        cell_id=4220,
        execution_mode="simulated_fallback",
        fallback_reason="Auth failed using super_secret_meta_key_abc123 and Bearer abcdefg12345",
        dataset_version="observed-fbb88d2a93b3",
    )

    assert rec["is_live_api"] is False
    assert rec["cost_usd"] == 0.0
    assert rec["token_source"] == "estimated_offline"
    assert rec["actual_api_total_tokens"] == 0
    assert rec["estimated_tokens"] == 390
    assert rec["dataset_version"] == "observed-fbb88d2a93b3"
    assert "super_secret_meta_key_abc123" not in rec["fallback_reason"]
    assert "abcdefg12345" not in rec["fallback_reason"]

@pytest.mark.skipif(
    not os.environ.get(config.MODEL_ENV_KEY_NAME)
    or os.environ.get(config.MODEL_ENV_KEY_NAME) == "your_meta_api_key_here",
    reason="MODEL_API_KEY is not set in environment or .env; skipping live API call."
)
def test_live_meta_api_smoke_text_and_tools():
    """
    Live smoke test for Meta Model API:
    1. Text completion with muse-spark-1.3
    2. Tool calling with muse-spark-1.3
    """
    # 1. Text test
    messages = [
        {"role": "system", "content": "You are a concise science assistant."},
        {"role": "user", "content": "Respond with the single word: OK"}
    ]
    resp = llm.call_meta_model(messages=messages, model=config.MODEL_SPARK, role="smoke_test_text")
    assert resp.choices[0].message.content is not None

    # 2. Tool calling test
    tools = [
        {
            "type": "function",
            "function": {
                "name": "get_cell_evidence",
                "description": "Get heat clues and evidence for an urban cell.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "cell_id": {"type": "integer", "description": "The cell identifier"}
                    },
                    "required": ["cell_id"],
                },
            },
        }
    ]
    tool_messages = [
        {"role": "system", "content": "Call get_cell_evidence for cell 17."},
        {"role": "user", "content": "Investigate cell 17 please."}
    ]
    resp_tool = llm.call_meta_model(
        messages=tool_messages,
        model=config.MODEL_SPARK,
        tools=tools,
        tool_choice="auto",
        role="smoke_test_tools"
    )
    choice = resp_tool.choices[0]
    assert choice.message.tool_calls is not None
    assert len(choice.message.tool_calls) > 0
    assert choice.message.tool_calls[0].function.name == "get_cell_evidence"

