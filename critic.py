"""
Hotspot Detective: Second-Opinion Critic (critic.py)
Uses Meta Muse Wonder (muse-wonder-1.0) to review finished work cards
for the top 10 hotspot cells in Jaipur.

Input: Finished WorkCard and its cited deterministic tool evidence.
Output: Agrees or Challenges verdict for each supported cause with a concise rationale.
Challenged causes are flagged on the card, not silently removed.
Strictly respects the global API cost cap.
"""

import os
import json
import uuid
from typing import List, Dict, Any, Optional

import config
import llm
import tools
from schemas import (
    WorkCard,
    CriticResult,
    CriticEvaluation,
    SupportedCause,
    TestHypothesisOutput,
)

CRITIC_SYSTEM_PROMPT = """You are Meta Muse Wonder, a senior remote sensing scientist and peer reviewer.
Your role: Review the finished work cards produced by the Hotspot Detective agent for urban heat islands in Jaipur.

For each supported cause on the card:
1. Scrutinize the cited counterfactual twin evidence (cooling effect in °C, p-value, twin count N).
2. Look for potential confounding factors, including:
   - High bare soil collinearity with unpaved road dust or construction plots.
   - Elevation and slope lapse effects (e.g. Nahargarh ridge).
   - Local microclimate variation not captured by 300m thermal resolution.
3. Deliver a strict verdict:
   - "Agrees": If covariate balance is solid, sample size is robust (N >= 10), and the cooling effect is convincing.
   - "Challenges": If you suspect unmeasured confounding, marginal sample size, or co-linearity with other land cover types.
4. Provide a 1-2 sentence concise scientific rationale explaining your assessment.

Format your response as valid JSON matching this schema:
{
  "evaluations": [
    {
      "feature": "feature_name",
      "verdict": "Agrees" or "Challenges",
      "rationale": "Concise scientific justification"
    }
  ]
}
"""

def review_card(card: WorkCard) -> WorkCard:
    """
    Executes a second-opinion review of a finished WorkCard using muse-wonder-1.0.
    Flags any questioned cause directly on the work card without removing it.
    """
    if not card.supported_causes:
        # No model call is made when there are no supported causes to review
        card.critic_result = CriticResult(
            call_id=f"call_critic_{uuid.uuid4().hex[:6]}",
            model=config.MODEL_WONDER,
            execution_mode="skipped",
            fallback_reason="No supported causes to evaluate; critic model was not invoked.",
            evaluations=[],
        )
        return card

    call_id = f"call_critic_{uuid.uuid4().hex[:6]}"
    exec_mode = "offline_emulator"
    fallback_reason: Optional[str] = None

    # 1. Format evidence packet for Muse Wonder (verify cell_id match on cited tool records)
    evidence_items = []
    for sc in card.supported_causes:
        cited_rec = tools.REGISTRY.get(sc.cited_call_ids[0]) if sc.cited_call_ids else None
        if cited_rec and getattr(cited_rec, "target_cell_id", card.cell_id) != card.cell_id:
            cited_rec = None
        twin_count = cited_rec.n_twins if (cited_rec and getattr(cited_rec, "n_twins", 0)) else sc.n_twins
        p_val = cited_rec.p_value if (cited_rec and cited_rec.p_value is not None) else sc.p_value
        effect = cited_rec.effect_c if (cited_rec and cited_rec.effect_c is not None) else sc.effect_c
        max_smd = getattr(cited_rec, "max_abs_smd", None) if cited_rec else None
        balance_ok = getattr(cited_rec, "balance_passed", None) if cited_rec else None

        evidence_items.append({
            "feature": sc.feature,
            "cooling_effect_c": effect,
            "p_value": p_val,
            "n_twins_checked": twin_count,
            "max_abs_smd": max_smd,
            "balance_passed": balance_ok,
            "agent_confidence": sc.confidence,
            "cited_call_id": sc.cited_call_ids[0] if sc.cited_call_ids else "none"
        })

    user_prompt = (
        f"Review Work Card for Cell #{card.cell_id} in Jaipur:\n"
        f"- Centroid: ({card.centroid[0]:.4f}°E, {card.centroid[1]:.4f}°N)\n"
        f"- Observed Heat: {card.observed_heat:.2f}°C (Residual Excess: {card.excess_heat:+.2f}°C)\n"
        f"- Supported Causes under Review:\n{json.dumps(evidence_items, indent=2)}\n\n"
        f"Evaluate each cause and return your JSON verdicts."
    )

    evaluations: List[CriticEvaluation] = []
    live_evaluated_features = set()
    allowed_feats = {sc.feature for sc in card.supported_causes}

    # 2. Call live muse-wonder-1.0 only if API key is configured; record live_api strictly if complete
    if llm.has_live_api_key():
        try:
            messages = [
                {"role": "system", "content": CRITIC_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt}
            ]
            resp = llm.call_meta_model(
                messages=messages,
                model=config.MODEL_WONDER,
                role="wonder_critic",
                cell_id=card.cell_id,
                temperature=0.1,
                dataset_version=card.dataset_version,
            )
            raw_content = resp.choices[0].message.content or "{}"
            if "```json" in raw_content:
                raw_content = raw_content.split("```json")[1].split("```")[0].strip()
            elif "```" in raw_content:
                raw_content = raw_content.split("```")[1].split("```")[0].strip()

            parsed = json.loads(raw_content)
            for item in parsed.get("evaluations", []):
                feat_name = item.get("feature", "unknown")
                if feat_name not in allowed_feats or feat_name in live_evaluated_features:
                    continue
                verdict = "Agrees" if "agree" in str(item.get("verdict", "")).lower() else "Challenges"
                evaluations.append(CriticEvaluation(
                    feature=feat_name,
                    verdict=verdict,
                    rationale=item.get("rationale", "Peer review assessment completed.")
                ))
                live_evaluated_features.add(feat_name)

            missing_feats = allowed_feats - live_evaluated_features
            if evaluations and not missing_feats:
                exec_mode = "live_api"
                fallback_reason = None
            elif not evaluations:
                exec_mode = "simulated_fallback"
                fallback_reason = "Live Muse Wonder response contained no matching supported cause evaluations"
            else:
                exec_mode = "simulated_fallback"
                fallback_reason = (
                    f"Live Muse Wonder omitted evaluations for {sorted(missing_feats)}; "
                    f"missing causes filled deterministically."
                )
        except Exception as e:
            exec_mode = "simulated_fallback"
            fallback_reason = llm.sanitize_error_message(f"Live Meta API error: {e}")
    else:
        exec_mode = "offline_emulator"
        fallback_reason = "MODEL_API_KEY not configured"

    # 3. Deterministic Scientific Reviewer Fallback for any missing or offline evaluations
    missing_for_fallback = [sc for sc in card.supported_causes if sc.feature not in live_evaluated_features]
    if missing_for_fallback:
        ev_by_feat = {item["feature"]: item for item in evidence_items}
        for sc in missing_for_fallback:
            feat = sc.feature
            ev = ev_by_feat.get(feat, {})
            effect = ev.get("cooling_effect_c", sc.effect_c)
            p_val = ev.get("p_value", sc.p_value)
            n_twins = ev.get("n_twins_checked", sc.n_twins)
            max_smd = ev.get("max_abs_smd")
            balance_ok = ev.get("balance_passed")

            # Scientific review criteria grounded in cited tool evidence
            if balance_ok is False or (max_smd is not None and max_smd > config.STRICT_CONFOUNDER_SMD):
                verdict = "Challenges"
                rationale = (
                    f"Matched covariate imbalance (max |SMD|={max_smd:.3f}) suggests residual confounding "
                    f"between contrasting cell groups; observational association requires caution."
                )
            elif feat == "bare_frac" and effect < 1.8:
                verdict = "Challenges"
                rationale = (
                    f"Bare soil thermal association (+{effect:.2f}°C) may be partially confounded "
                    f"by high solar irradiance on unpaved ground or fallow peri-urban soils."
                )
            elif n_twins < 10 or p_val > 0.03:
                verdict = "Challenges"
                rationale = (
                    f"Counterfactual twin sample size (N={n_twins}) or permutation p-value (p={p_val:.4f}) is near threshold; "
                    f"local street geometry and surface materials may influence the residual."
                )
            elif feat == "tree_frac" and effect >= 1.5 and n_twins >= 10:
                verdict = "Agrees"
                rationale = (
                    f"Tree canopy association (+{effect:.2f}°C, p={p_val:.4f}) is statistically consistent "
                    f"across {n_twins} matched twins with balanced covariates."
                )
            else:
                verdict = "Agrees"
                rationale = (
                    f"Twin comparison on {feat} satisfies covariate balance criteria with statistically "
                    f"significant observational association (+{effect:.2f}°C, p={p_val:.4f})."
                )

            evaluations.append(CriticEvaluation(
                feature=feat,
                verdict=verdict,
                rationale=rationale
            ))

        llm.log_call_telemetry(
            model=config.MODEL_WONDER,
            role="wonder_critic_emulator" if exec_mode == "offline_emulator" else "wonder_critic_fallback",
            input_tokens=len(user_prompt) // 4 + 80,
            output_tokens=len(missing_for_fallback) * 45,
            latency_ms=0.0,
            tool_names=[],
            cost_usd=0.0,
            cell_id=card.cell_id,
            execution_mode=exec_mode,
            fallback_reason=fallback_reason,
            dataset_version=card.dataset_version,
            token_source="estimated_offline",
        )

    # Attach critic review to the WorkCard
    card.critic_result = CriticResult(
        call_id=call_id,
        model=config.MODEL_WONDER,
        execution_mode=exec_mode,
        fallback_reason=fallback_reason,
        evaluations=evaluations
    )
    return card

def review_top_cells(top_count: int = config.CRITIC_TOP_CELLS_COUNT) -> List[WorkCard]:
    """
    Executes the full agent investigation and Wonder critic review for the top target cells.
    Top 10 cells receive second-opinion scrutiny per Section 6 of the spec.
    """
    import agent
    top_df = agent.get_top_target_cells(count=top_count)
    reviewed_cards: List[WorkCard] = []

    for _, row in top_df.iterrows():
        cell_id = int(row["cell_id"])
        state = agent.investigate_cell(cell_id)
        card_dict = state["work_card"]
        card = WorkCard.model_validate(card_dict)
        
        # Apply Wonder Critic review
        reviewed_card = review_card(card)
        reviewed_cards.append(reviewed_card)

    return reviewed_cards

