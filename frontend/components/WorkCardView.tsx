"use client";

import React from "react";
import {
  FEATURE_MAP,
  getOneSentenceVerdict,
} from "../utils/featureLabels";

export interface SupportedCause {
  feature: string;
  effect_c: number;
  p_value: number;
  n_twins: number;
  confidence: "High" | "Medium" | string;
  call_id?: string;
  cited_call_ids?: string[];
  direction?: string;
}

export interface RejectedHypothesis {
  feature: string;
  reason: string;
  call_id?: string;
  cited_call_ids?: string[];
  effect_c?: number;
  p_value?: number;
  n_twins?: number;
  direction?: string;
}

export interface FixOption {
  linked_cause: string;
  intervention: string;
  associated_effect: string;
}

export interface CriticEvaluation {
  feature: string;
  verdict: "Agrees" | "Challenges" | string;
  rationale: string;
}

export interface WorkCardData {
  cell_id: number;
  excess_lst_c: number;
  supported_causes: SupportedCause[];
  rejected_hypotheses: RejectedHypothesis[];
  fix_options: FixOption[];
  caveats?: string[];
  critic_result?: {
    evaluations: CriticEvaluation[];
    meta?: any;
  };
}

interface WorkCardViewProps {
  card: WorkCardData | null;
  neighborhoodName?: string;
}

export const WorkCardView: React.FC<WorkCardViewProps> = ({
  card,
  neighborhoodName,
}) => {
  if (!card) return null;

  const displayName = neighborhoodName || `Area #${card.cell_id}`;

  // Requirement 4: Exclude elevation and distance to water from causes and interventions
  const validSupportedCauses = (card.supported_causes || []).filter(
    (c) => c.feature !== "elev_m" && c.feature !== "dist_water_m"
  );

  const validFixOptions = (card.fix_options || []).filter(
    (f) => f.linked_cause !== "elev_m" && f.linked_cause !== "dist_water_m"
  );

  // Requirement 3: One-sentence verdict first
  const executiveVerdict = getOneSentenceVerdict(
    card.cell_id,
    card.excess_lst_c,
    validSupportedCauses,
    displayName
  );

  return (
    <div className="bg-slate-900 border border-slate-800 rounded p-4 space-y-4">
      {/* ───────────────────────────────────────────────────────────── */}
      {/* 1. Header */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="flex items-center justify-between border-b border-slate-800 pb-2">
        <div>
          <h3 className="text-sm font-bold text-slate-100 uppercase tracking-wider">
            Verified Urban Heat Work Card
          </h3>
          <p className="text-xs text-slate-400 mt-0.5">
            {displayName} · Grid #{card.cell_id} · Excess Heat:{" "}
            <span className="text-amber-400 font-mono font-bold">
              +{card.excess_lst_c.toFixed(2)}°C
            </span>
          </p>
        </div>
        <span className="text-xs font-mono text-slate-300 bg-slate-950 px-2 py-0.5 rounded border border-slate-800">
          Code-Verified Receipts
        </span>
      </div>

      {/* ───────────────────────────────────────────────────────────── */}
      {/* 2. Requirement 3: Put a One-Sentence Verdict FIRST */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="bg-slate-950 border border-slate-800 rounded p-3 space-y-1">
        <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
          Executive Diagnostic Verdict
        </div>
        <p className="text-sm font-medium text-slate-100 leading-relaxed">
          {executiveVerdict}
        </p>
      </div>

      {/* ───────────────────────────────────────────────────────────── */}
      {/* 3. Confirmed Supported Causes (Requirement 4: No elevation/water) */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="space-y-2">
        <div className="text-xs font-bold text-slate-400 uppercase tracking-wider flex items-center justify-between">
          <span>Confirmed Causal Factors ({validSupportedCauses.length})</span>
          <span className="text-xs font-mono text-slate-500">
            p &lt; 0.05 · Effect &gt;= 1.0°C · N &gt;= 8
          </span>
        </div>

        {validSupportedCauses.length === 0 ? (
          <div className="p-3 bg-slate-950 border border-slate-800 rounded text-xs text-slate-400">
            No single surface factor reached the 1.0°C policy threshold and statistical significance criteria.
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {validSupportedCauses.map((sc, idx) => {
              const fi = FEATURE_MAP[sc.feature];
              const label = fi?.label || sc.feature;

              return (
                <div
                  key={idx}
                  className="bg-slate-950 border border-slate-800 rounded p-3 space-y-1.5"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-1.5 font-bold text-slate-100 text-xs">
                      {/* Status by shape and text, not colour */}
                      <span className="text-sm leading-none">●</span>
                      <span>Supported Cause</span>
                    </div>
                    <span className="text-xs font-mono text-amber-400 font-bold">
                      +{sc.effect_c.toFixed(2)}°C cooling
                    </span>
                  </div>

                  <div className="text-sm font-semibold text-slate-200">
                    {label}
                  </div>

                  <div className="flex items-center justify-between text-xs font-mono text-slate-400 pt-1 border-t border-slate-800/80">
                    <span>{sc.n_twins} matched twins</span>
                    <span>
                      {sc.p_value < 0.001 ? "p < 0.001" : `p = ${sc.p_value.toFixed(4)}`}
                    </span>
                    <span>Confidence: {sc.confidence}</span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* ───────────────────────────────────────────────────────────── */}
      {/* 4. Actionable Municipal Policy Interventions */}
      {/* (Requirement 4: Exclude elevation and distance to water) */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="space-y-2">
        <div className="text-xs font-bold text-slate-400 uppercase tracking-wider flex items-center justify-between">
          <span>Recommended Municipal Policy Interventions ({validFixOptions.length})</span>
          <span className="text-xs font-mono text-slate-500">
            Targeted Daytime Solar/Thermal Mitigation
          </span>
        </div>

        {validFixOptions.length === 0 ? (
          <div className="p-3 bg-slate-950 border border-slate-800 rounded text-xs text-slate-400">
            No actionable municipal interventions generated for this area.
          </div>
        ) : (
          <div className="space-y-2">
            {validFixOptions.map((opt, idx) => {
              const fi = FEATURE_MAP[opt.linked_cause];
              const linkedLabel = fi?.label || opt.linked_cause;

              return (
                <div
                  key={idx}
                  className="bg-slate-950 border border-slate-800 rounded p-3 space-y-1"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-100">
                      Action #{idx + 1}: {linkedLabel}
                    </span>
                    <span className="text-xs font-mono text-slate-400">
                      Lever #{idx + 1}
                    </span>
                  </div>
                  <div className="text-sm font-semibold text-slate-200">
                    {opt.intervention}
                  </div>
                  <div className="text-xs text-slate-400 pt-0.5">
                    {opt.associated_effect}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* ───────────────────────────────────────────────────────────── */}
      {/* 5. Civic & Physical Caveats */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="bg-slate-950 border border-slate-800 rounded p-3 space-y-1">
        <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
          Methodological & Civic Caveats
        </div>
        <ul className="list-disc list-inside space-y-0.5 text-xs text-slate-400">
          <li>
            Observations reflect daytime Land Surface Temperature (LST) from Landsat 8/9 thermal infrared sensors (~10:30 AM local solar time).
          </li>
          <li>
            Associations are empirically matched counterfactuals on 11,312 Jaipur cells and do not constitute laboratory-controlled causality.
          </li>
          <li>
            Terrain elevation and distance to water are fixed topographical baseline controls and are never proposed as actionable municipal interventions.
          </li>
        </ul>
      </div>
    </div>
  );
};
