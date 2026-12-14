"""
Hotspot Detective: LangGraph Autonomous Agent Loop (agent.py)
Investigates target hot cells in Jaipur using Meta Muse Spark 1.3.

Flow:
1. Gather: Retrieves clues and city-wide baseline via get_cell_evidence.
2. Hypothesize: Proposes ranked plausible causes with testable predictions.
3. Test: Dynamically chooses deterministic code tools (test_hypothesis, find_twins, estimate_effect).
4. Revise: Drops hypotheses that fail statistical tests; re-ranks surviving causes.
5. Finish: Calls submit_work_card. Strict evidence validator overrides any hallucinated numbers.

Guardrails enforced: Max 8 steps, token tracking, code-set confidence, and zero hallucination.
"""

import os
import json
import operator
from typing import TypedDict, Annotated, List, Dict, Any, Optional, Tuple

import pandas as pd
import numpy as np
from langgraph.graph import StateGraph, END

import config
import llm
import tools
import build_table
from schemas import (
    WorkCard,
    SupportedCause,
    RejectedHypothesis,
    NotTestableHypothesis,
    InterventionOption,
    TestHypothesisOutput,
    CellEvidenceOutput,
)

# -----------------------------------------------------------------------------
# 1. Target Cell Ranking (Top 25 by Excess Heat * Population)
# -----------------------------------------------------------------------------
def get_top_target_cells(count: int = config.TOP_HOTSPOTS_COUNT) -> pd.DataFrame:
    """
    Ranks city squares by excess heat above city median times population:
    Priority = max(0, Observed LST - City Median LST) * Population
    Also attaches Ridge model baseline_lst_c and residual_excess_lst_c so both
    excess definitions remain distinct and consistent.
    Population is strictly used for ranking, never as a heat predictor.
    """
    if not config.CELLS_PARQUET_PATH.exists():
        raise FileNotFoundError(f"cells.parquet not found at {config.CELLS_PARQUET_PATH}.")

    if tools.MODEL_MANAGER.model is None or tools.MODEL_MANAGER.df is None:
        tools.MODEL_MANAGER.fit_model()

    df = tools.MODEL_MANAGER.df.copy()
    city_median_lst = tools.MODEL_MANAGER.city_median_lst

    df["city_median_lst_c"] = round(city_median_lst, 2)
    df["excess_over_median_c"] = (df["lst_c"] - city_median_lst).round(2)
    df["excess_heat_c"] = df["excess_over_median_c"]
    # Priority uses heat above the citywide median times exposed population
    df["priority_score"] = np.maximum(0.0, df["excess_over_median_c"]) * df["pop"]

    top_cells = df.sort_values(by=["priority_score", "cell_id"], ascending=[False, True]).head(count).copy()
    top_cells["rank"] = range(1, len(top_cells) + 1)
    return top_cells.reset_index(drop=True)

# -----------------------------------------------------------------------------
# 2. Agent State Definition
# -----------------------------------------------------------------------------
class AgentState(TypedDict):
    cell_id: int
    step_count: int
    messages: Annotated[List[Dict[str, Any]], operator.add]
    pending_tool_calls: List[Dict[str, Any]]
    tool_execution_records: Annotated[List[Dict[str, Any]], operator.add]
    evidence: Optional[Dict[str, Any]]
    tool_results: Dict[str, Any]
    work_card: Optional[Dict[str, Any]]
    is_finished: bool
    summary: str
    execution_mode: str
    fallback_reason: Optional[str]
    dataset_version: Optional[str]

# -----------------------------------------------------------------------------
# 3. Tool Definitions for Native Calling
# -----------------------------------------------------------------------------
SUBMIT_WORK_CARD_SCHEMA = {
    "type": "function",
    "function": {
        "name": "submit_work_card",
        "description": "Submit final work card for the investigated cell. Every supported, rejected, and not_testable hypothesis MUST cite the exact call_id from tool results.",
        "parameters": {
            "type": "object",
            "properties": {
                "cell_id": {"type": "integer", "description": "The cell ID investigated"},
                "supported_causes": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "feature": {"type": "string", "description": "Feature name (e.g. 'tree_frac', 'built_frac')"},
                            "cited_call_ids": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "call_id of the test_hypothesis result proving this cause"
                            },
                            "reasoning": {"type": "string", "description": "Short explanation of the evidence"}
                        },
                        "required": ["feature", "cited_call_ids"]
                    },
                    "description": "List of causes with status='supported' from statistical twin tests"
                },
                "rejected_hypotheses": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "feature": {"type": "string", "description": "Feature name that was tested and returned status='rejected'"},
                            "cited_call_ids": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "call_id of the test_hypothesis result that returned status='rejected'"
                            },
                            "reason": {"type": "string", "description": "Why it failed (e.g. effect too small, not significant)"}
                        },
                        "required": ["feature", "cited_call_ids", "reason"]
                    },
                    "description": "List of hypotheses with status='rejected' from an adequately performed test"
                },
                "not_testable_hypotheses": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "feature": {"type": "string", "description": "Feature name that returned status='not_testable'"},
                            "cited_call_ids": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "call_id of the test_hypothesis result that returned status='not_testable'"
                            },
                            "reason": {"type": "string", "description": "Why the hypothesis could not be evaluated"}
                        },
                        "required": ["feature", "cited_call_ids", "reason"]
                    },
                    "description": "List of hypotheses with status='not_testable' (exogenous control, insufficient twins, or failed balance prerequisites)"
                }
            },
            "required": ["cell_id", "supported_causes", "rejected_hypotheses"]
        }
    }
}

ALL_AGENT_TOOLS = tools.ANALYSIS_TOOL_DEFINITIONS + [SUBMIT_WORK_CARD_SCHEMA]

SYSTEM_PROMPT = """You are Hotspot Detective, an autonomous diagnostic agent for urban heat in Jaipur.
Your objective: Find out WHY a hot square is hotter than expected, test your guesses using code tools, classify outcomes faithfully, and submit a validated work card.

CORE RULES:
1. GATHER FIRST: You will receive the cell's clues (built-up area, bare soil, tree canopy, elevation, distance to water, and heat excess).
2. HYPOTHESIZE: Formulate 2-3 ranked plausible causes. For example:
   - Too few trees: test_hypothesis(feature="tree_frac", direction="lower")
   - Too much bare soil: test_hypothesis(feature="bare_frac", direction="higher")
   - High built surface: test_hypothesis(feature="built_frac", direction="higher")
3. TEST RIGOROUSLY: Call test_hypothesis, find_twins, or estimate_effect to test your guesses.
4. CLASSIFY FAITHFULLY:
   - If status == "supported": include in supported_causes.
   - If status == "rejected": include in rejected_hypotheses.
   - If status == "not_testable": include in not_testable_hypotheses (never count not_testable as rejected).
5. FINISH: Call submit_work_card citing exact call_ids for every item.
6. NO HALLUCINATION: All statistics and numbers are determined strictly by code. Never invent p-values, twin counts, or temperatures.
7. MAX 8 STEPS: Complete your investigation efficiently within 8 steps.
"""

# -----------------------------------------------------------------------------
# 4. Agent Nodes & Tool Executor
# -----------------------------------------------------------------------------
def execute_tool_call(name: str, args: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    """Executes deterministic code tools and records output in registry."""
    if name == "get_cell_evidence":
        res = tools.get_cell_evidence(args["cell_id"])
        return res.model_dump(), res.call_id
    elif name == "find_twins":
        res = tools.find_twins(
            cell_id=args["cell_id"],
            match_on=args["match_on"],
            k=args.get("k", 15)
        )
        return res.model_dump(), res.call_id
    elif name == "test_hypothesis":
        res = tools.test_hypothesis(
            cell_id=args["cell_id"],
            feature=args["feature"],
            direction=args["direction"]
        )
        return res.model_dump(), res.call_id
    elif name == "estimate_effect":
        res = tools.estimate_effect(
            feature=args["feature"],
            delta=float(args["delta"])
        )
        return res.model_dump(), res.call_id
    elif name == "submit_work_card":
        return args, "submit"
    else:
        raise ValueError(f"Unknown tool name: {name}")

def gather_node(state: AgentState) -> Dict[str, Any]:
    """Node 1: Gathers initial satellite evidence for the target cell."""
    cell_id = state["cell_id"]
    evidence = tools.get_cell_evidence(cell_id)
    
    clues_summary = []
    for feat, ev in evidence.features.items():
        clues_summary.append(
            f"- {feat}: {ev.value} (city percentile: {ev.percentile}%, linear heat contrib: {ev.contribution_c:+.2f}°C)"
        )
    clues_text = "\n".join(clues_summary)

    initial_prompt = (
        f"Investigate Target Cell #{cell_id} in Jaipur.\n"
        f"Location: ({evidence.centroid_lon:.4f}°E, {evidence.centroid_lat:.4f}°N)\n"
        f"Observed Surface Heat: {evidence.observed_lst_c:.2f}°C\n"
        f"Predicted City Heat: {evidence.predicted_lst_c:.2f}°C\n"
        f"Excess Heat: {evidence.excess_lst_c:+.2f}°C\n"
        f"Population: {int(evidence.population):,} residents\n\n"
        f"Clues & City Percentiles:\n{clues_text}\n\n"
        f"Tool call evidence id: {evidence.call_id}\n\n"
        f"Propose your ranked hypotheses and select tools to test why this cell is excessively hot."
    )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": initial_prompt}
    ]

    return {
        "step_count": state["step_count"] + 1,
        "messages": messages,
        "pending_tool_calls": [],
        "tool_execution_records": [
            {
                "tool_call_id": evidence.call_id,
                "tool_name": "get_cell_evidence",
                "args": {"cell_id": cell_id},
                "registry_call_id": evidence.call_id,
                "status": "ok",
            }
        ],
        "evidence": evidence.model_dump(),
        "tool_results": {evidence.call_id: evidence.model_dump()},
    }

def agent_reasoning_node(state: AgentState) -> Dict[str, Any]:
    """
    Node 2: Invokes Meta Muse Spark 1.3 to reason and select tool calls.
    Keeps OpenAI-compatible API messages strictly separate from internal Python tool execution records.
    """
    cell_id = state["cell_id"]
    step_count = state["step_count"]
    exec_mode = "offline_emulator"
    fallback_reason: Optional[str] = None

    # 1. If MODEL_API_KEY is available, call live Meta Muse Spark 1.3
    if llm.has_live_api_key():
        try:
            resp = llm.call_meta_model(
                messages=state["messages"],
                model=config.MODEL_SPARK,
                tools=ALL_AGENT_TOOLS,
                tool_choice="auto",
                role="agent_loop",
                cell_id=cell_id,
                temperature=0.2,
                dataset_version=state.get("dataset_version"),
            )
            choice = resp.choices[0]
            msg = choice.message

            api_tool_calls: List[Dict[str, Any]] = []
            internal_tool_calls: List[Dict[str, Any]] = []
            if getattr(msg, "tool_calls", None):
                for idx, tc in enumerate(msg.tool_calls):
                    tc_id = getattr(tc, "id", None) or f"call_live_{step_count}_{idx}"
                    fn_obj = getattr(tc, "function", None)
                    fn_name = getattr(fn_obj, "name", "")
                    raw_args = getattr(fn_obj, "arguments", "{}")
                    if isinstance(raw_args, dict):
                        args_str = json.dumps(raw_args)
                        parsed_args = raw_args
                    else:
                        args_str = str(raw_args if raw_args is not None else "{}")
                        try:
                            parsed_args = json.loads(args_str) if args_str.strip() else {}
                        except Exception as parse_err:
                            parsed_args = {"_parse_error": str(parse_err), "_raw": args_str}

                    api_tool_calls.append({
                        "id": tc_id,
                        "type": "function",
                        "function": {
                            "name": fn_name,
                            "arguments": args_str,
                        },
                    })
                    internal_tool_calls.append({
                        "id": tc_id,
                        "name": fn_name,
                        "args": parsed_args,
                    })

            new_msg: Dict[str, Any] = {
                "role": "assistant",
                "content": msg.content if msg.content is not None else (None if api_tool_calls else ""),
            }
            if api_tool_calls:
                new_msg["tool_calls"] = api_tool_calls

            return {
                "step_count": step_count + 1,
                "messages": [new_msg],
                "pending_tool_calls": internal_tool_calls,
                "execution_mode": "live_api",
                "fallback_reason": None,
            }
        except Exception as e:
            exec_mode = "simulated_fallback"
            fallback_reason = llm.sanitize_error_message(f"Live Meta API error: {e}")
    else:
        exec_mode = "offline_emulator"
        fallback_reason = "MODEL_API_KEY not configured"

    # 2. Deterministic Agent Emulator (Explicitly labeled as offline_emulator / simulated_fallback)
    evidence_data = state["evidence"]
    tool_results = state["tool_results"]

    # Check which hypotheses have been tested
    tested_features = set()
    for res in tool_results.values():
        if "feature" in res:
            tested_features.add(res["feature"])

    # Priority features to test based on percentiles in evidence
    feat_order = []
    if "tree_frac" in evidence_data["features"] and evidence_data["features"]["tree_frac"]["percentile"] < 35:
        feat_order.append(("tree_frac", "lower"))
    if "ndvi" in evidence_data["features"] and evidence_data["features"]["ndvi"]["percentile"] < 35:
        feat_order.append(("ndvi", "lower"))
    if "bare_frac" in evidence_data["features"] and evidence_data["features"]["bare_frac"]["percentile"] > 65:
        feat_order.append(("bare_frac", "higher"))
    if "built_frac" in evidence_data["features"] and evidence_data["features"]["built_frac"]["percentile"] > 65:
        feat_order.append(("built_frac", "higher"))
    # Include exogenous control test to verify non-actionable controls are handled as not_testable
    feat_order.append(("dist_water_m", "higher"))

    # Pick next untested hypothesis to test
    next_to_test = None
    for feat, direction in feat_order:
        if feat not in tested_features:
            next_to_test = (feat, direction)
            break

    # If we have tested at least 2 hypotheses or reached step 4+, submit the work card
    if next_to_test is None or step_count >= 4 or len(tested_features) >= 2:
        supported = []
        rejected = []
        not_testable = []
        for cid, res in tool_results.items():
            if "supported" not in res:
                continue
            status_val = res.get("status") or ("supported" if res["supported"] else "rejected")
            if status_val == "supported":
                supported.append({
                    "feature": res["feature"],
                    "cited_call_ids": [cid],
                    "reasoning": f"Matched counterfactual twins with contrasting {res['feature']} differed by {res['effect_c']}°C (p={res['p_value']}, observational association)."
                })
            elif status_val == "not_testable":
                not_testable.append({
                    "feature": res["feature"],
                    "cited_call_ids": [cid],
                    "reason": res["reason"],
                })
            else:
                rejected.append({
                    "feature": res["feature"],
                    "cited_call_ids": [cid],
                    "reason": res["reason"],
                })

        card_args = {
            "cell_id": cell_id,
            "supported_causes": supported,
            "rejected_hypotheses": rejected,
            "not_testable_hypotheses": not_testable,
        }

        internal_tool_call = {
            "id": f"tc_{step_count}",
            "name": "submit_work_card",
            "args": card_args,
        }
        thought = (
            f"[{exec_mode}] Tested candidate hypotheses. "
            f"Supported associations: {[s['feature'] for s in supported]}. "
            f"Rejected hypotheses: {[r['feature'] for r in rejected]}. "
            f"Not testable: {[n['feature'] for n in not_testable]}. "
            f"Submitting final work card with citations."
        )
    else:
        feat, direction = next_to_test
        internal_tool_call = {
            "id": f"tc_{step_count}",
            "name": "test_hypothesis",
            "args": {
                "cell_id": cell_id,
                "feature": feat,
                "direction": direction,
            },
        }
        thought = f"[{exec_mode}] Testing whether '{direction}' {feat} is associated with excess heat."

    api_tool_call = {
        "id": internal_tool_call["id"],
        "type": "function",
        "function": {
            "name": internal_tool_call["name"],
            "arguments": json.dumps(internal_tool_call["args"]),
        },
    }

    llm.log_call_telemetry(
        model=config.MODEL_SPARK,
        role="agent_loop_emulator" if exec_mode == "offline_emulator" else "agent_loop_fallback",
        input_tokens=len(thought) * 3 + 120,
        output_tokens=len(thought) + 40,
        latency_ms=0.0,
        tool_names=[internal_tool_call["name"]],
        cost_usd=0.0,
        cell_id=cell_id,
        execution_mode=exec_mode,
        fallback_reason=fallback_reason,
        dataset_version=state.get("dataset_version"),
        token_source="estimated_offline",
    )

    return {
        "step_count": step_count + 1,
        "messages": [{
            "role": "assistant",
            "content": thought,
            "tool_calls": [api_tool_call],
        }],
        "pending_tool_calls": [internal_tool_call],
        "execution_mode": exec_mode,
        "fallback_reason": fallback_reason,
    }

def tool_execution_node(state: AgentState) -> Dict[str, Any]:
    """Node 3: Executes internal pending_tool_calls and appends matching OpenAI tool responses."""
    tool_calls = list(state.get("pending_tool_calls", []))

    if not tool_calls:
        return {
            "messages": [{
                "role": "user",
                "content": "Please invoke a statistical analysis tool (e.g., test_hypothesis) or submit_work_card to complete the investigation.",
            }],
            "pending_tool_calls": [],
        }

    # Execute analysis tools before submit_work_card if both appear in the same turn, while preserving tool_call_id links
    ordered_calls = sorted(tool_calls, key=lambda tc: 1 if tc.get("name") == "submit_work_card" else 0)
    responses_by_id: Dict[str, Dict[str, Any]] = {}
    exec_records: List[Dict[str, Any]] = []
    updated_tool_results = dict(state.get("tool_results", {}))
    is_finished = False
    summary = state.get("summary", "")
    final_card = state.get("work_card")

    for tc in ordered_calls:
        name = tc.get("name", "")
        args = tc.get("args", {})
        tool_call_id = tc.get("id", f"call_{state['step_count']}")

        if isinstance(args, dict) and "_parse_error" in args:
            err_payload = {"error": f"Invalid JSON arguments for tool '{name}': {args['_parse_error']}"}
            responses_by_id[tool_call_id] = {
                "role": "tool",
                "tool_call_id": tool_call_id,
                "content": json.dumps(err_payload),
            }
            exec_records.append({
                "tool_call_id": tool_call_id,
                "tool_name": name,
                "args": args,
                "status": "parse_error",
                "error": err_payload["error"],
            })
            continue

        if name == "submit_work_card":
            cell_id = state["cell_id"]
            ev_data = state["evidence"]

            raw_card = WorkCard(
                cell_id=cell_id,
                centroid=(ev_data["centroid_lon"], ev_data["centroid_lat"]),
                observed_heat=ev_data["observed_lst_c"],
                excess_heat=ev_data["excess_lst_c"],
                residual_excess_heat=ev_data["excess_lst_c"],
                city_median_excess_heat=ev_data.get("excess_over_median_c"),
                population=ev_data["population"],
                dataset_version=state.get("dataset_version"),
                execution_mode=state.get("execution_mode", "offline_emulator"),
                supported_causes=[
                    SupportedCause(
                        feature=sc["feature"],
                        effect_c=0.0,
                        p_value=1.0,
                        n_twins=0,
                        cited_call_ids=sc.get("cited_call_ids", []),
                        confidence="Draft"
                    ) for sc in args.get("supported_causes", [])
                ],
                rejected_hypotheses=[
                    RejectedHypothesis(
                        feature=rh["feature"],
                        reason=rh.get("reason", "Rejected by data"),
                        cited_call_ids=rh.get("cited_call_ids", [])
                    ) for rh in args.get("rejected_hypotheses", [])
                ],
                not_testable_hypotheses=[
                    NotTestableHypothesis(
                        feature=nt["feature"],
                        reason=nt.get("reason", "Not testable"),
                        cited_call_ids=nt.get("cited_call_ids", [])
                    ) for nt in args.get("not_testable_hypotheses", [])
                ],
                fix_options=[]
            )

            # Strict validator enforces call_id receipts scoped to this investigation run
            is_valid, errors, validated_card = tools.validate_and_correct_work_card(
                raw_card,
                allowed_registry=updated_tool_results,
            )
            final_card = validated_card.model_dump()
            # Only treat the investigation as finished when evidence validation succeeds
            is_finished = bool(is_valid)
            summary = (
                "Work card validated successfully."
                if is_valid
                else f"Evidence validation failed: {'; '.join(errors)}"
            )

            payload = {
                "status": "submitted_and_validated" if is_valid else "validation_failed",
                "is_valid": is_valid,
                "errors": errors,
            }
            responses_by_id[tool_call_id] = {
                "role": "tool",
                "tool_call_id": tool_call_id,
                "content": json.dumps(payload),
            }
            exec_records.append({
                "tool_call_id": tool_call_id,
                "tool_name": name,
                "args": args,
                "status": "validated" if is_valid else "validation_errors",
                "errors": errors,
            })
        else:
            try:
                output_dict, call_id = execute_tool_call(name, args)
                updated_tool_results[call_id] = output_dict
                responses_by_id[tool_call_id] = {
                    "role": "tool",
                    "tool_call_id": tool_call_id,
                    "content": json.dumps(output_dict),
                }
                exec_records.append({
                    "tool_call_id": tool_call_id,
                    "tool_name": name,
                    "args": args,
                    "registry_call_id": call_id,
                    "status": "ok",
                })
            except Exception as exec_err:
                err_payload = {"error": f"Tool '{name}' execution error: {exec_err}"}
                responses_by_id[tool_call_id] = {
                    "role": "tool",
                    "tool_call_id": tool_call_id,
                    "content": json.dumps(err_payload),
                }
                exec_records.append({
                    "tool_call_id": tool_call_id,
                    "tool_name": name,
                    "args": args,
                    "status": "error",
                    "error": err_payload["error"],
                })

    # Emit tool messages in the exact order requested by the assistant message
    results_to_append = [responses_by_id[tc.get("id", f"call_{state['step_count']}")] for tc in tool_calls]

    return {
        "messages": results_to_append,
        "pending_tool_calls": [],
        "tool_execution_records": exec_records,
        "tool_results": updated_tool_results,
        "is_finished": is_finished,
        "summary": summary,
        "work_card": final_card,
    }

# -----------------------------------------------------------------------------
# 5. Routing Logic (Guardrails & Step Cap)
# -----------------------------------------------------------------------------
def route_after_tools(state: AgentState) -> str:
    """Decides whether to finish, continue testing, or enforce max steps cap."""
    if state.get("is_finished", False):
        return "end"
    if state["step_count"] >= config.MAX_STEPS_PER_CELL:
        return "end"
    return "agent_reasoning"

# -----------------------------------------------------------------------------
# 6. Graph Construction
# -----------------------------------------------------------------------------
def build_agent_graph() -> StateGraph:
    """Constructs the LangGraph state graph for Hotspot Detective."""
    builder = StateGraph(AgentState)

    builder.add_node("gather", gather_node)
    builder.add_node("agent_reasoning", agent_reasoning_node)
    builder.add_node("execute_tools", tool_execution_node)

    builder.set_entry_point("gather")
    builder.add_edge("gather", "agent_reasoning")
    builder.add_edge("agent_reasoning", "execute_tools")
    builder.add_conditional_edges(
        "execute_tools",
        route_after_tools,
        {
            "agent_reasoning": "agent_reasoning",
            "end": END
        }
    )

    return builder.compile()

# Global compiled agent workflow
AGENT_WORKFLOW = build_agent_graph()

def investigate_cell(cell_id: int) -> Dict[str, Any]:
    """
    Runs the complete autonomous investigation loop for a hot cell.
    Returns the investigation trace, executed tool outputs, and the validated Work Card.
    """
    dataset_version = build_table.read_dataset_version(config.CELLS_PARQUET_PATH)
    if not dataset_version:
        raise RuntimeError(
            f"Active dataset at '{config.CELLS_PARQUET_PATH}' is missing a valid dataset_version."
        )
    initial_state: AgentState = {
        "cell_id": cell_id,
        "step_count": 0,
        "messages": [],
        "pending_tool_calls": [],
        "tool_execution_records": [],
        "evidence": None,
        "tool_results": {},
        "work_card": None,
        "is_finished": False,
        "summary": "",
        "execution_mode": "live_api" if llm.has_live_api_key() else "offline_emulator",
        "fallback_reason": None,
        "dataset_version": dataset_version,
    }

    final_state = AGENT_WORKFLOW.invoke(initial_state)

    # Ensure work card exists even if steps capped
    if final_state.get("work_card") is None and final_state.get("evidence"):
        # Auto-synthesize validated card from tool_results preserving supported / rejected / not_testable
        ev_data = final_state["evidence"]
        tool_results = final_state.get("tool_results", {})
        supported = []
        rejected = []
        not_testable = []
        for cid, res in tool_results.items():
            if "supported" not in res:
                continue
            status_val = res.get("status") or ("supported" if res["supported"] else "rejected")
            if status_val == "supported":
                supported.append(SupportedCause(
                    feature=res["feature"],
                    effect_c=res["effect_c"],
                    p_value=res["p_value"],
                    n_twins=res["n_twins"],
                    cited_call_ids=[cid],
                    confidence=tools.assign_code_confidence(
                        res["p_value"],
                        res["effect_c"],
                        res["n_twins"],
                        balance_quality=res.get("balance_quality"),
                    )
                ))
            elif status_val == "not_testable":
                not_testable.append(NotTestableHypothesis(
                    feature=res["feature"],
                    reason=res["reason"],
                    status="not_testable",
                    cited_call_ids=[cid]
                ))
            else:
                rejected.append(RejectedHypothesis(
                    feature=res["feature"],
                    reason=res["reason"],
                    status="rejected",
                    cited_call_ids=[cid]
                ))

        interventions = []
        for sc in supported:
            interventions.extend(tools.get_intervention_options(sc.feature))

        card = WorkCard(
            cell_id=cell_id,
            centroid=(ev_data["centroid_lon"], ev_data["centroid_lat"]),
            observed_heat=ev_data["observed_lst_c"],
            excess_heat=ev_data["excess_lst_c"],
            residual_excess_heat=ev_data["excess_lst_c"],
            city_median_excess_heat=ev_data.get("excess_over_median_c"),
            population=ev_data["population"],
            dataset_version=dataset_version,
            execution_mode=final_state.get("execution_mode", "offline_emulator"),
            supported_causes=supported,
            rejected_hypotheses=rejected,
            not_testable_hypotheses=not_testable,
            fix_options=interventions,
        )
        final_state["work_card"] = card.model_dump()

    return final_state

