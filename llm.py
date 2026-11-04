"""
Unified LLM Client for Hotspot Detective
Interacts with the Meta Model API (OpenAI-compatible) and logs every single model call
atomically to logs/calls.jsonl with timestamp, latency, tokens, and tool names.
"""

import os
import time
import json
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from openai import OpenAI

import config

class ModelNotAllowedError(ValueError):
    """Raised when an unapproved model name is requested."""
    pass

class MissingApiKeyError(RuntimeError):
    """Raised when MODEL_API_KEY is not configured in the environment."""
    pass

def get_meta_client() -> OpenAI:
    """
    Returns an OpenAI-compatible client pointed at Meta's Model API.
    Reads the key from the MODEL_API_KEY environment variable.
    """
    api_key = os.environ.get(config.MODEL_ENV_KEY_NAME)
    if not api_key or api_key == "your_meta_api_key_here":
        raise MissingApiKeyError(
            f"Environment variable '{config.MODEL_ENV_KEY_NAME}' is not set. "
            f"Please set your Meta Model API key in .env or the environment."
        )
    return OpenAI(
        base_url=config.META_API_BASE_URL,
        api_key=api_key,
        timeout=config.REQUEST_TIMEOUT_SECONDS,
    )

def log_call_telemetry(
    model: str,
    role: str,
    input_tokens: int,
    output_tokens: int,
    latency_ms: float,
    tool_names: List[str],
    cost_usd: float = 0.0,
    cell_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Appends a structured call record atomically to logs/calls.jsonl.
    Never logs or leaks the API key.
    """
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "role": role,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "latency_ms": round(latency_ms, 2),
        "tool_names": tool_names,
        "cost_usd": round(cost_usd, 6),
        "cell_id": cell_id,
    }

    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    with open(config.CALLS_LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")

    return record

def call_meta_model(
    messages: List[Dict[str, Any]],
    model: str = config.MODEL_SPARK,
    tools: Optional[List[Dict[str, Any]]] = None,
    tool_choice: Optional[Any] = None,
    temperature: float = 0.2,
    role: str = "agent_loop",
    cell_id: Optional[int] = None,
) -> Any:
    """
    Single gateway for calling Meta models with strict model allow-list enforcement
    and comprehensive telemetry logging.
    """
    if model not in config.ALLOWED_MODELS:
        raise ModelNotAllowedError(
            f"Model '{model}' is not in the allowed list: {config.ALLOWED_MODELS}"
        )

    client = get_meta_client()
    
    start_time = time.perf_counter()
    tool_names = [t["function"]["name"] for t in tools] if tools else []

    kwargs: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    if tools:
        kwargs["tools"] = tools
    if tool_choice:
        kwargs["tool_choice"] = tool_choice

    response = client.chat.completions.create(**kwargs)
    latency_ms = (time.perf_counter() - start_time) * 1000.0

    usage = getattr(response, "usage", None)
    input_tokens = getattr(usage, "prompt_tokens", 0) if usage else 0
    output_tokens = getattr(usage, "completion_tokens", 0) if usage else 0

    # Rough cost estimate ($0.50/M input, $1.50/M output for Spark; higher for Wonder)
    rate_in = 0.50 if model == config.MODEL_SPARK else 2.50
    rate_out = 1.50 if model == config.MODEL_SPARK else 10.00
    cost_usd = (input_tokens * rate_in + output_tokens * rate_out) / 1_000_000.0

    # Record which tools were actually invoked by the model in the response
    chosen_tools = []
    choice = response.choices[0]
    if choice.message.tool_calls:
        chosen_tools = [tc.function.name for tc in choice.message.tool_calls]

    log_call_telemetry(
        model=model,
        role=role,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=latency_ms,
        tool_names=chosen_tools if chosen_tools else tool_names,
        cost_usd=cost_usd,
        cell_id=cell_id,
    )

    return response

