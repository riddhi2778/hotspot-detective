"""
Unified LLM Client for Hotspot Detective
Interacts with the Meta Model API (OpenAI-compatible) and logs every single model call
atomically to logs/calls.jsonl with timestamp, latency, tokens, and tool names.
"""

import os
import re
import time
import json
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from openai import OpenAI

import config

_KEY_REDACT_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}\b"),
    re.compile(r"((?:api[_-]?key|token|authorization)\s*[:=]\s*['\"]?)[A-Za-z0-9._\-]{6,}", re.IGNORECASE),
]


def sanitize_error_message(message: str) -> str:
    """Strip any accidental API keys or bearer tokens before logging or storing fallback reasons."""
    if not message:
        return ""
    cleaned = str(message)
    env_key = os.environ.get(config.MODEL_ENV_KEY_NAME)
    if env_key and env_key != "your_meta_api_key_here" and len(env_key) >= 4:
        cleaned = cleaned.replace(env_key, "[REDACTED_API_KEY]")
    for pat in _KEY_REDACT_PATTERNS:
        cleaned = pat.sub(r"\1[REDACTED]" if pat.groups else "[REDACTED]", cleaned)
    return cleaned

class ModelNotAllowedError(ValueError):
    """Raised when an unapproved model name is requested."""
    pass

class MissingApiKeyError(RuntimeError):
    """Raised when MODEL_API_KEY is not configured in the environment."""
    pass

def has_live_api_key() -> bool:
    """Return True if a non-placeholder MODEL_API_KEY is configured in the environment."""
    api_key = os.environ.get(config.MODEL_ENV_KEY_NAME)
    return bool(api_key and api_key != "your_meta_api_key_here")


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
    execution_mode: str = "live_api",
    fallback_reason: Optional[str] = None,
    dataset_version: Optional[str] = None,
    token_source: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Appends a structured call record atomically to logs/calls.jsonl.
    Explicitly tracks execution_mode ('live_api', 'offline_emulator', 'simulated_fallback', 'saved_replay'),
    dataset_version, and distinguishes actual API token usage from offline/estimated counts.
    Never logs or leaks the API key.
    """
    is_live = execution_mode == "live_api"
    resolved_token_source = (
        token_source
        if token_source is not None
        else ("api_usage" if is_live else "estimated_offline")
    )
    safe_in = max(0, int(input_tokens or 0))
    safe_out = max(0, int(output_tokens or 0))
    total_tok = safe_in + safe_out
    is_actual_api_usage = is_live and (resolved_token_source == "api_usage")
    safe_fallback = sanitize_error_message(fallback_reason) if fallback_reason else None

    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "role": role,
        "execution_mode": execution_mode,
        "is_live_api": is_live,
        "fallback_reason": safe_fallback,
        "dataset_version": dataset_version,
        "token_source": resolved_token_source,
        "input_tokens": safe_in,
        "output_tokens": safe_out,
        "total_tokens": total_tok,
        "actual_api_input_tokens": safe_in if is_actual_api_usage else 0,
        "actual_api_output_tokens": safe_out if is_actual_api_usage else 0,
        "actual_api_total_tokens": total_tok if is_actual_api_usage else 0,
        "estimated_tokens": 0 if is_actual_api_usage else total_tok,
        "latency_ms": round(latency_ms, 2),
        "tool_names": tool_names,
        "cost_usd": round(cost_usd, 6) if is_live else 0.0,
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
    dataset_version: Optional[str] = None,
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
    raw_in = getattr(usage, "prompt_tokens", None) if usage is not None else None
    raw_out = getattr(usage, "completion_tokens", None) if usage is not None else None
    if raw_in is not None or raw_out is not None:
        input_tokens = int(raw_in or 0)
        output_tokens = int(raw_out or 0)
        token_source = "api_usage"
    else:
        input_tokens = 0
        output_tokens = 0
        token_source = "api_usage_unavailable"

    # Cost estimate ($0.50/M input, $1.50/M output for Spark; $2.50/M input, $10.00/M output for Wonder)
    rate_in = 0.50 if model == config.MODEL_SPARK else 2.50
    rate_out = 1.50 if model == config.MODEL_SPARK else 10.00
    cost_usd = (input_tokens * rate_in + output_tokens * rate_out) / 1_000_000.0

    # Record which tools were actually invoked by the model in the response
    chosen_tools = []
    choice = response.choices[0]
    if getattr(choice.message, "tool_calls", None):
        chosen_tools = [
            tc.function.name
            for tc in choice.message.tool_calls
            if getattr(tc, "function", None) and getattr(tc.function, "name", None)
        ]

    log_call_telemetry(
        model=model,
        role=role,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=latency_ms,
        tool_names=chosen_tools if chosen_tools else tool_names,
        cost_usd=cost_usd,
        cell_id=cell_id,
        execution_mode="live_api",
        dataset_version=dataset_version,
        token_source=token_source,
    )

    return response

