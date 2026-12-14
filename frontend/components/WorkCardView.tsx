"use client";

import React from "react";
import {
  FEATURE_MAP,
  getOneSentenceVerdict,
} from "../utils/featureLabels";
import {
  isFiniteNumber,
  formatExecutionModeDisplay,
  formatNullableTempDiff,
  formatNullablePValue,
  resolveWorkCardExcess,
  formatWorkCardExcess,
} from "../utils/metrics";

export interface SupportedCause {
  feature: string;
  effect_c: number | null;
  p_value: number | null;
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
  effect_c?: number | null;
  p_value?: number | null;
  n_twins?: number;
  direction?: string;
}

export interface NotTestableHypothesis {
  feature: string;
  reason: string;
  cited_call_ids?: string[];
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
  observed_heat?: number | null;
  excess_lst_c?: number | null;
  excess_over_median_c?: number | null;
  residual_excess_heat?: number | null;
  city_median_excess_heat?: number | null;
  execution_mode?: string;
  evidence_validated?: boolean;
  validation_errors?: string[];
  supported_causes: SupportedCause[];
  rejected_hypotheses: RejectedHypothesis[];
  not_testable_hypotheses?: NotTestableHypothesis[];
  fix_options: FixOption[];
  caveats?: string[];
  critic_result?: {
    evaluations: CriticEvaluation[];
    execution_mode?: string;
    fallback_reason?: string | null;
    meta?: any;
  };
}

interface WorkCardViewProps {
  card: WorkCardData | null;
  neighborhoodName?: string;
  baselineLstC?: number | null;
  studyAreaMedianLstC?: number | null;
}

export const WorkCardView: React.FC<WorkCardViewProps> = ({
  card,
  neighborhoodName,
  baselineLstC = null,
  studyAreaMedianLstC = null,
}) => {
  if (!card) return null;

  const displayName = neighborhoodName || `Cell #${card.cell_id}`;

  const validSupportedCauses = (card.supported_causes || []).filter(
    (c) => c.feature !== "elev_m" && c.feature !== "dist_water_m"
  );
  const validFixOptions = (card.fix_options || []).filter(
    (f) => f.linked_cause !== "elev_m" && f.linked_cause !== "dist_water_m"
  );
  const rejectedList = card.rejected_hypotheses || [];
  const notTestableList = card.not_testable_hypotheses || [];

  // Preserve unavailable median-based excess as null rather than inventing 0.0°C or substituting residual
  const cardExcess = resolveWorkCardExcess(card);
  const excessLabel = formatWorkCardExcess(cardExcess);
  const observedLabel = isFiniteNumber(card.observed_heat)
    ? `${card.observed_heat.toFixed(2)}°C`
    : "Data unavailable";
  const resolvedResidual = isFiniteNumber(card.residual_excess_heat)
    ? card.residual_excess_heat
    : isFiniteNumber(card.observed_heat) && isFiniteNumber(baselineLstC)
    ? card.observed_heat - baselineLstC
    : null;
  const residualLabel = formatWorkCardExcess(resolvedResidual);
  const baselineLabel = isFiniteNumber(baselineLstC)
    ? `${baselineLstC.toFixed(2)}°C`
    : "Unavailable";
  const medianLabel = isFiniteNumber(studyAreaMedianLstC)
    ? `${studyAreaMedianLstC.toFixed(2)}°C`
    : "Unavailable";

  const executiveVerdict = getOneSentenceVerdict(
    card.cell_id,
    cardExcess,
    validSupportedCauses.map((c) => ({ feature: c.feature, effect_c: c.effect_c ?? undefined })),
    displayName
  );

  const criticMode = card.critic_result?.execution_mode || "skipped";
  const criticEvals = card.critic_result?.evaluations || [];

  return (
    <div className="bg-slate-900 border border-slate-800 rounded p-4 space-y-4">
      {/* 1. Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
        <div>
          <h3 className="text-sm font-bold text-slate-100 uppercase tracking-wider">
            Evidence-Checked Work Card
          </h3>
          <p className="text-xs text-slate-400 mt-0.5">
            {displayName} · Grid #{card.cell_id} · Study-area median excess:{" "}
            <span className="text-amber-400 font-mono font-bold">{excessLabel}</span>
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs font-mono text-slate-300 bg-slate-950 px-2 py-0.5 rounded border border-slate-800">
            {formatExecutionModeDisplay(card.execution_mode)}
          </span>
          <span className="text-xs font-mono text-slate-300 bg-slate-950 px-2 py-0.5 rounded border border-slate-800">
            {card.evidence_validated === false
              ? "Validation Failed"
              : "Code-Checked Statistical Receipts"}
          </span>
        </div>
      </div>

      {/* 2. Temperature Definitions & Summary Statement */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-xs">
        <div className="bg-slate-950 border border-slate-800 rounded p-2">
          <div className="text-[11px] text-slate-400">Observed LST</div>
          <div className="font-mono font-semibold text-slate-100 mt-0.5">{observedLabel}</div>
        </div>
        <div className="bg-slate-950 border border-slate-800 rounded p-2">
          <div className="text-[11px] text-slate-400">Ridge Prediction</div>
          <div className="font-mono font-semibold text-slate-200 mt-0.5">{baselineLabel}</div>
        </div>
        <div className="bg-slate-950 border border-slate-800 rounded p-2">
          <div className="text-[11px] text-slate-400">Ridge Residual</div>
          <div className="font-mono font-semibold text-slate-200 mt-0.5">{residualLabel}</div>
        </div>
        <div className="bg-slate-950 border border-slate-800 rounded p-2">
          <div className="text-[11px] text-slate-400">Study-Area Median</div>
          <div className="font-mono font-semibold text-slate-200 mt-0.5">{medianLabel}</div>
        </div>
        <div className="bg-slate-950 border border-slate-800 rounded p-2">
          <div className="text-[11px] text-slate-400">Excess Over Median</div>
          <div className="font-mono font-semibold text-amber-400 mt-0.5">{excessLabel}</div>
        </div>
      </div>

      <div className="bg-slate-950 border border-slate-800 rounded p-3 space-y-1">
        <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
          Observational Assessment Summary
        </div>
        <p className="text-sm font-medium text-slate-100 leading-relaxed">{executiveVerdict}</p>
      </div>

      {/* 3. Supported Observational Associations */}
      <div className="space-y-2">
        <div className="text-xs font-bold text-slate-400 uppercase tracking-wider flex items-center justify-between">
          <span>Supported Observational Associations ({validSupportedCauses.length})</span>
          <span className="text-xs font-mono text-slate-500">
            p &lt; 0.05 (cell &amp; 1 km cluster) · Contrast &gt;= 1.0°C · N &gt;= 8
          </span>
        </div>

        {validSupportedCauses.length === 0 ? (
          <div className="p-3 bg-slate-950 border border-slate-800 rounded text-xs text-slate-400">
            No single surface factor met all statistical support and covariate-balance thresholds. Further validation required.
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {validSupportedCauses.map((sc, idx) => {
              const fi = FEATURE_MAP[sc.feature];
              const label = fi?.label || sc.feature;

              return (
                <div key={idx} className="bg-slate-950 border border-slate-800 rounded p-3 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 font-bold text-slate-100 text-xs">
                      <span className="text-sm leading-none">●</span>
                      <span>Supported Observational Association</span>
                    </div>
                    <span className="text-xs font-mono text-amber-400 font-bold">
                      {isFiniteNumber(sc.effect_c)
                        ? `${sc.effect_c >= 0 ? "+" : ""}${sc.effect_c.toFixed(2)}°C observed contrast`
                        : "Contrast unavailable"}
                    </span>
                  </div>

                  <div className="text-sm font-semibold text-slate-200">{label}</div>

                  <div className="flex items-center justify-between text-xs font-mono text-slate-400 pt-1 border-t border-slate-800/80">
                    <span>{sc.n_twins} matched twins</span>
                    <span>{formatNullablePValue(sc.p_value)}</span>
                    <span>Code confidence: {sc.confidence}</span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* 4. Rejected & Not-Testable Hypotheses */}
      {(rejectedList.length > 0 || notTestableList.length > 0) && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
          <div className="bg-slate-950 border border-slate-800 rounded p-3 space-y-1.5">
            <div className="font-bold text-slate-400 uppercase tracking-wider">
              Rejected Hypotheses ({rejectedList.length})
            </div>
            {rejectedList.length === 0 ? (
              <div className="text-slate-500">None</div>
            ) : (
              rejectedList.map((rh, i) => (
                <div key={i} className="text-slate-300 border-t border-slate-800/70 pt-1">
                  <span className="font-semibold">○ {FEATURE_MAP[rh.feature]?.label || rh.feature}:</span>{" "}
                  <span className="text-slate-400">{rh.reason}</span>
                </div>
              ))
            )}
          </div>

          <div className="bg-slate-950 border border-slate-800 rounded p-3 space-y-1.5">
            <div className="font-bold text-slate-400 uppercase tracking-wider">
              Not Testable ({notTestableList.length})
            </div>
            {notTestableList.length === 0 ? (
              <div className="text-slate-500">None</div>
            ) : (
              notTestableList.map((nt, i) => (
                <div key={i} className="text-slate-300 border-t border-slate-800/70 pt-1">
                  <span className="font-semibold">◌ {FEATURE_MAP[nt.feature]?.label || nt.feature}:</span>{" "}
                  <span className="text-slate-400">{nt.reason}</span>
                  <span className="ml-1 font-mono text-slate-500">({formatNullableTempDiff(null)}, {formatNullablePValue(null)})</span>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* 5. Candidate Interventions */}
      <div className="space-y-2">
        <div className="text-xs font-bold text-slate-400 uppercase tracking-wider flex items-center justify-between">
          <span>Candidate Interventions — Further Validation Required ({validFixOptions.length})</span>
          <span className="text-xs font-mono text-slate-500">Not experimentally validated</span>
        </div>

        {validFixOptions.length === 0 ? (
          <div className="p-3 bg-slate-950 border border-slate-800 rounded text-xs text-slate-400">
            No candidate interventions linked; further validation required.
          </div>
        ) : (
          <div className="space-y-2">
            {validFixOptions.map((opt, idx) => {
              const fi = FEATURE_MAP[opt.linked_cause];
              const linkedLabel = fi?.label || opt.linked_cause;

              return (
                <div key={idx} className="bg-slate-950 border border-slate-800 rounded p-3 space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-100">
                      Candidate Intervention #{idx + 1}: {linkedLabel}
                    </span>
                    <span className="text-xs font-mono text-slate-400">Further Validation Required</span>
                  </div>
                  <div className="text-sm font-semibold text-slate-200">{opt.intervention}</div>
                  <div className="text-xs text-slate-400 pt-0.5">{opt.associated_effect}</div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* 6. Critic Check */}
      {card.critic_result && (
        <div className="bg-slate-950 border border-slate-800 rounded p-3 space-y-1 text-xs">
          <div className="font-bold uppercase tracking-wider text-slate-400 flex items-center justify-between">
            <span>Muse Wonder Second-Opinion Check</span>
            <span className="font-mono text-slate-300">
              {criticMode === "live_api"
                ? "Live Model Check (Not External Validation)"
                : criticMode === "skipped"
                ? "Skipped (Not Run)"
                : `Emulator-Generated (${formatExecutionModeDisplay(criticMode)})`}
            </span>
          </div>
          {criticMode === "skipped" ? (
            <div className="text-slate-400">Critic skipped: no supported associations required evaluation.</div>
          ) : (
            criticEvals.map((ev, idx) => (
              <div key={idx} className="text-slate-300">
                <strong className="font-mono">[{ev.verdict}]</strong> {ev.feature}: {ev.rationale}
              </div>
            ))
          )}
        </div>
      )}

      {/* 7. Scientific Caveats */}
      <div className="bg-slate-950 border border-slate-800 rounded p-3 space-y-1">
        <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
          Observational Scope &amp; Caveats
        </div>
        <ul className="list-disc list-inside space-y-0.5 text-xs text-slate-400">
          <li>Daytime Land Surface Temperature (Landsat 8/9 C2 L2, ~10:30 AM solar time), not 2 m ambient air temperature.</li>
          <li>Exploratory multiple hypothesis tests evaluate matched observational contrasts and do not prove causal intervention effects.</li>
          <li>WorldCover (2021), WorldPop (2020), and Copernicus DEM are historical supporting layers.</li>
        </ul>
      </div>
    </div>
  );
};
