"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronRight, Compass } from "lucide-react";
import { CellSummary } from "./RankedHotspots";
import {
  FEATURE_MAP,
  getWhyTestNext,
  humanReadableReason,
} from "../utils/featureLabels";
import {
  isFiniteNumber,
  computeModelResidual,
  computeMedianExcess,
  formatFeatureStat,
  partitionHypotheses,
  formatNullableTempDiff,
  formatNullablePValue,
} from "../utils/metrics";

export interface TimelineStepItem {
  step: number;
  type: string;
  title?: string;
  status?: "supported" | "rejected" | "not_testable" | string;
  feature?: string;
  direction?: string;
  effect_c?: number | null;
  p_value?: number | null;
  n_twins?: number | null;
  reason?: string;
  details?: any;
  card?: any;
  evaluations?: any[];
  execution_mode?: string;
  fallback_reason?: string | null;
}

interface InvestigationTimelineProps {
  activeCell: CellSummary | null;
  steps: TimelineStepItem[];
  isStreaming: boolean;
  statusMessage: string;
  neighborhoodName?: string;
  studyAreaMedianLstC?: number | null;
}

export const InvestigationTimeline: React.FC<InvestigationTimelineProps> = ({
  activeCell,
  steps,
  isStreaming,
  statusMessage,
  neighborhoodName,
  studyAreaMedianLstC,
}) => {
  const [expandedRow, setExpandedRow] = useState<string | null>(null);
  const [showNotTestable, setShowNotTestable] = useState<boolean>(false);

  if (!activeCell) {
    return (
      <div className="p-6 text-center text-xs text-slate-500">
        Select a hotspot area to inspect its investigation timeline.
      </div>
    );
  }

  const displayName = neighborhoodName || `Cell #${activeCell.cell_id}`;
  const evidenceStep = steps.find((s) => s.type === "evidence");
  const rawFeatures = evidenceStep?.details?.features || {};
  const workCardStep = steps.find((s) => s.type === "work_card");
  const criticStep = steps.find((s) => s.type === "critic_review" || s.type === "critic");
  const criticEvals: any[] = criticStep?.details?.evaluations || criticStep?.evaluations || [];

  const { testable: testableHypotheses, notTestable: notTestableHypotheses } =
    partitionHypotheses(steps, workCardStep?.card);

  const observedLST = activeCell.observed_lst_c;
  const baselineLST = activeCell.baseline_lst_c;
  const resolvedMedian =
    isFiniteNumber(studyAreaMedianLstC)
      ? studyAreaMedianLstC
      : isFiniteNumber(activeCell.city_median_lst_c)
      ? activeCell.city_median_lst_c
      : null;

  const residualExcess =
    computeModelResidual(observedLST, baselineLST) ?? activeCell.residual_excess_lst_c ?? null;
  const medianExcess =
    computeMedianExcess(observedLST, resolvedMedian) ?? activeCell.excess_over_median_c ?? null;

  const minScale = 40.0;
  const maxScale = 52.0;
  const baselineWidthPct = isFiniteNumber(baselineLST)
    ? Math.max(10, Math.min(85, ((baselineLST - minScale) / (maxScale - minScale)) * 100))
    : 50;
  const residualWidthPct = isFiniteNumber(residualExcess)
    ? Math.max(4, Math.min(30, (Math.max(0, residualExcess) / (maxScale - minScale)) * 100))
    : 0;

  const toggleRow = (id: string) => {
    setExpandedRow((prev) => (prev === id ? null : id));
  };

  return (
    <div className="space-y-4">
      {/* 1. Active Hotspot Summary Banner */}
      <div className="bg-slate-900 border border-slate-800 rounded p-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-2xl font-bold text-slate-100">{displayName}</h2>
            <span className="text-xs font-mono font-bold px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
              Priority #{activeCell.priority_rank}
            </span>
            <span className="text-xs font-mono text-slate-500 bg-slate-950 px-2 py-0.5 rounded border border-slate-800">
              Grid #{activeCell.cell_id}
            </span>
          </div>
          <div className="text-xs font-mono text-slate-400 mt-1 flex items-center gap-1.5">
            <Compass className="w-3.5 h-3.5 text-slate-500" />
            <span>
              {activeCell.centroid_lat.toFixed(4)}°N, {activeCell.centroid_lon.toFixed(4)}°E · Jaipur Bounding-Box Study Area
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="bg-slate-950 border border-slate-800 rounded px-3 py-2 text-right">
            <div className="text-xs text-slate-400 font-medium">Observed LST</div>
            <div className="text-xl font-bold font-mono text-amber-400">
              {isFiniteNumber(observedLST) ? `${observedLST.toFixed(2)}°C` : "—"}
            </div>
          </div>

          <div className="bg-slate-950 border border-slate-800 rounded px-3 py-2 text-right">
            <div className="text-xs text-slate-400 font-medium">Ridge Model Baseline</div>
            <div className="text-xl font-bold font-mono text-slate-300">
              {isFiniteNumber(baselineLST) ? `${baselineLST.toFixed(2)}°C` : "—"}
            </div>
          </div>

          <div className="bg-slate-950 border border-slate-800 rounded px-3 py-2 text-right">
            <div className="text-xs text-slate-400 font-medium">Model Residual</div>
            <div className="text-xl font-bold font-mono text-amber-400">
              {residualExcess !== null ? `${residualExcess >= 0 ? "+" : ""}${residualExcess.toFixed(2)}°C` : "—"}
            </div>
          </div>

          <div className="bg-slate-950 border border-slate-800 rounded px-3 py-2 text-right">
            <div className="text-xs text-slate-400 font-medium">Study-Area Median Excess</div>
            <div className="text-xl font-bold font-mono text-amber-300">
              {medianExcess !== null ? `${medianExcess >= 0 ? "+" : ""}${medianExcess.toFixed(2)}°C` : "—"}
            </div>
          </div>

          <div className="bg-slate-950 border border-slate-800 rounded px-3 py-2 text-right">
            <div className="text-xs text-slate-400 font-medium">Estimated population (WorldPop 2020)</div>
            <div className="text-xl font-bold font-mono text-slate-100">
              {isFiniteNumber(activeCell.population) ? Math.round(activeCell.population).toLocaleString() : "—"}
            </div>
          </div>
        </div>
      </div>

      {/* 2. Step 1: Evidence & Separated Baseline Formula */}
      <div className="bg-slate-900 border border-slate-800 rounded p-4 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 border-b border-slate-800 pb-2">
          <div>
            <h3 className="text-sm font-bold text-slate-100">
              Step 1: Satellite &amp; Geospatial Evidence Ingested
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Compares observed Landsat LST separately against the Ridge expected baseline and the study-area median.
            </p>
          </div>
          <span className="text-xs font-mono text-slate-400 bg-slate-950 px-2 py-0.5 rounded border border-slate-800">
            300 m Grid
          </span>
        </div>

        {/* Strict Model Residual Equation (never adds median excess to Ridge baseline) */}
        <div className="bg-slate-950 border border-slate-800 rounded p-3 space-y-2">
          <div className="flex flex-wrap items-center justify-between text-xs gap-2">
            <span className="font-semibold text-slate-300 uppercase tracking-wider">
              Ridge Model Residual Decomposition
            </span>
            <span className="font-mono text-xs text-slate-400">
              Ridge Baseline:{" "}
              <span className="text-slate-200 font-bold">
                {isFiniteNumber(baselineLST) ? `${baselineLST.toFixed(2)}°C` : "—"}
              </span>{" "}
              + Residual:{" "}
              <span className="text-amber-400 font-bold">
                {residualExcess !== null ? `${residualExcess >= 0 ? "+" : ""}${residualExcess.toFixed(2)}°C` : "—"}
              </span>{" "}
              = Observed:{" "}
              <span className="text-amber-400 font-bold">
                {isFiniteNumber(observedLST) ? `${observedLST.toFixed(2)}°C` : "—"}
              </span>
            </span>
          </div>

          <div className="h-6 w-full bg-slate-900 rounded border border-slate-800 flex overflow-hidden">
            <div
              style={{ width: `${baselineWidthPct}%` }}
              className="bg-slate-700 flex items-center justify-center text-xs font-mono text-slate-200 border-r border-slate-800"
            >
              Ridge Baseline ({isFiniteNumber(baselineLST) ? baselineLST.toFixed(1) : "—"}°C)
            </div>
            {residualWidthPct > 0 && (
              <div
                style={{ width: `${residualWidthPct}%` }}
                className="bg-amber-500 flex items-center justify-center text-xs font-mono text-slate-950 font-bold"
              >
                {residualExcess !== null ? `${residualExcess >= 0 ? "+" : ""}${residualExcess.toFixed(2)}°C` : "—"}
              </div>
            )}
          </div>
          <div className="text-[11px] font-mono text-slate-400">
            Separate study-area median comparison: Observed ({isFiniteNumber(observedLST) ? observedLST.toFixed(2) : "—"}°C) − Study-Area Median ({isFiniteNumber(resolvedMedian) ? resolvedMedian.toFixed(2) : "—"}°C) = {medianExcess !== null ? `${medianExcess >= 0 ? "+" : ""}${medianExcess.toFixed(2)}°C` : "—"}
          </div>
        </div>

        {/* Missing-Safe Unified Factor Table */}
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400 font-semibold bg-slate-950/60">
                <th className="py-2 px-3">Factor / Characteristic</th>
                <th className="py-2 px-3">Observed Value</th>
                <th className="py-2 px-3 w-[220px]">Study-Area Percentile</th>
                <th className="py-2 px-3 text-right">Linear Contrib (°C)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {["built_frac", "tree_frac", "ndvi", "bare_frac", "grass_frac", "water_frac"].map((key) => {
                const fi = FEATURE_MAP[key];
                const raw = rawFeatures[key];
                const stat = formatFeatureStat(raw, 1, "", 3);
                const valFormatted = stat.hasData && fi ? fi.formatValue(raw.value) : stat.valStr;
                const contrib = raw && isFiniteNumber(raw.contribution_c) ? raw.contribution_c : null;

                return (
                  <tr key={key} className="hover:bg-slate-800/40 transition-colors">
                    <td className="py-2 px-3 font-medium text-slate-200">{fi?.label || key}</td>
                    <td className="py-2 px-3 font-mono text-slate-300">{valFormatted}</td>
                    <td className="py-2 px-3">
                      <div className="flex items-center gap-2">
                        <div className="h-2 flex-1 bg-slate-800 rounded overflow-hidden">
                          {stat.pct !== null && (
                            <div
                              style={{ width: `${Math.min(100, Math.max(0, stat.pct))}%` }}
                              className="h-full bg-slate-400"
                            />
                          )}
                        </div>
                        <span className="font-mono text-slate-400 w-12 text-right">
                          {stat.pct !== null ? `${stat.pct.toFixed(1)}%` : "—"}
                        </span>
                      </div>
                    </td>
                    <td className="py-2 px-3 text-right font-mono">
                      {contrib === null ? (
                        <span className="text-slate-500">—</span>
                      ) : contrib > 0 ? (
                        <span className="text-amber-400 font-bold">+{contrib.toFixed(2)}°C</span>
                      ) : (
                        <span className="text-slate-400">{contrib.toFixed(2)}°C</span>
                      )}
                    </td>
                  </tr>
                );
              })}

              {["elev_m", "dist_water_m"].map((key) => {
                const fi = FEATURE_MAP[key];
                const raw = rawFeatures[key];
                const stat = formatFeatureStat(raw, 1, "", 1);
                const valFormatted = stat.hasData && fi ? fi.formatValue(raw.value) : stat.valStr;

                return (
                  <tr key={key} className="hover:bg-slate-800/40 transition-colors">
                    <td className="py-2 px-3 font-medium text-slate-400">{fi?.label || key}</td>
                    <td className="py-2 px-3 font-mono text-slate-400">{valFormatted}</td>
                    <td className="py-2 px-3">
                      <div className="flex items-center gap-2">
                        <div className="h-2 flex-1 bg-slate-800 rounded overflow-hidden">
                          {stat.pct !== null && (
                            <div
                              style={{ width: `${Math.min(100, Math.max(0, stat.pct))}%` }}
                              className="h-full bg-slate-500"
                            />
                          )}
                        </div>
                        <span className="font-mono text-slate-500 w-12 text-right">
                          {stat.pct !== null ? `${stat.pct.toFixed(1)}%` : "—"}
                        </span>
                      </div>
                    </td>
                    <td className="py-2 px-3 text-right font-mono text-slate-400">
                      Geographic Control
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* 3. Hypotheses Ledger */}
      <div className="bg-slate-900 border border-slate-800 rounded p-4 space-y-3">
        <div className="flex items-center justify-between border-b border-slate-800 pb-2">
          <div>
            <h3 className="text-sm font-bold text-slate-100">Matched-Area Hypothesis Testing Ledger</h3>
            <p className="text-xs text-slate-400 mt-0.5">
              1,000-iteration Monte Carlo permutation tests + spatial-cluster &amp; SMD balance diagnostics
            </p>
          </div>
          <span className="text-xs font-mono text-slate-400 bg-slate-950 px-2 py-0.5 rounded border border-slate-800">
            {statusMessage || (isStreaming ? "Testing..." : "Idle")}
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400 font-semibold bg-slate-950/60">
                <th className="py-2 px-3 w-[130px]">Result</th>
                <th className="py-2 px-3">Hypothesis Tested</th>
                <th className="py-2 px-3">Tested Feature Evidence</th>
                <th className="py-2 px-3 text-right">Observed Contrast</th>
                <th className="py-2 px-3 text-right">p-value</th>
                <th className="py-2 px-3 text-right">Twins</th>
                <th className="py-2 px-3 text-center w-10">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {testableHypotheses.map((st, idx) => {
                const isSup = st.status === "supported";
                const rowId = `hyp_${st.feature}_${idx}`;
                const isExpanded = expandedRow === rowId;
                const fi = st.feature ? FEATURE_MAP[st.feature] : null;
                const label = fi?.label || st.feature || "Unknown";
                const stepNum = isFiniteNumber(st.step) ? st.step : undefined;
                const whyNext = st.feature ? getWhyTestNext(st.feature, st.direction, stepNum) : "Evaluated covariate association.";
                const matchingCritic = criticEvals.find((ev: any) => ev.feature === st.feature);
                const criticExecMode = criticStep?.execution_mode || "offline_emulator";

                return (
                  <React.Fragment key={rowId}>
                    <tr
                      onClick={() => toggleRow(rowId)}
                      className={`cursor-pointer transition-colors ${
                        isExpanded ? "bg-slate-800/80" : "hover:bg-slate-800/40"
                      }`}
                    >
                      <td className="py-2.5 px-3 whitespace-nowrap">
                        {isSup ? (
                          <div className="flex items-center gap-1.5 font-bold text-slate-100">
                            <span>●</span><span>Supported</span>
                          </div>
                        ) : (
                          <div className="flex items-center gap-1.5 text-slate-400 font-medium">
                            <span>○</span><span>Rejected</span>
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 px-3 font-semibold text-slate-200">
                        {label} {st.direction ? `(${st.direction})` : ""}
                      </td>
                      <td className="py-2.5 px-3 text-slate-400 max-w-[280px]">{whyNext}</td>
                      <td className="py-2.5 px-3 text-right font-mono text-amber-400 font-bold">
                        {formatNullableTempDiff(st.effect_c)}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono text-slate-300">
                        {formatNullablePValue(st.p_value)}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono text-slate-300">
                        {isFiniteNumber(st.n_twins) ? `${st.n_twins} twins` : "—"}
                      </td>
                      <td className="py-2.5 px-3 text-center text-slate-400">
                        {isExpanded ? <ChevronDown className="w-4 h-4 mx-auto" /> : <ChevronRight className="w-4 h-4 mx-auto" />}
                      </td>
                    </tr>

                    {isExpanded && (
                      <tr className="bg-slate-950/80 border-b border-slate-800">
                        <td colSpan={7} className="p-4 space-y-3">
                          <div className="bg-slate-900 border border-slate-800 rounded p-3 space-y-2">
                            <p className="text-xs text-slate-300 leading-relaxed">
                              {humanReadableReason(
                                st.feature || "",
                                st.direction || "",
                                st.status || "rejected",
                                st.effect_c,
                                st.p_value,
                                st.n_twins,
                                st.reason
                              )}
                            </p>
                            {matchingCritic && (
                              <div className="mt-2 pt-2 border-t border-slate-800 text-xs">
                                <div className="text-slate-400 font-semibold">
                                  Muse Wonder (
                                  {criticExecMode === "live_api"
                                    ? "Live Model"
                                    : criticExecMode === "skipped"
                                    ? "Skipped"
                                    : criticExecMode === "simulated_fallback"
                                    ? "Simulated Fallback"
                                    : "Emulator-Generated"}
                                  ):{" "}
                                  <span className="font-bold text-slate-200">{matchingCritic.verdict}</span>
                                </div>
                                <p className="text-slate-400 mt-0.5">{matchingCritic.rationale}</p>
                              </div>
                            )}
                          </div>
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}

              {notTestableHypotheses.length > 0 && (
                <>
                  <tr
                    onClick={() => setShowNotTestable(!showNotTestable)}
                    className="bg-slate-950/40 hover:bg-slate-800/40 cursor-pointer border-t border-slate-800"
                  >
                    <td className="py-2.5 px-3">
                      <div className="flex items-center gap-1.5 font-medium text-slate-400">
                        <span>◌</span><span>Not testable</span>
                      </div>
                    </td>
                    <td colSpan={2} className="py-2.5 px-3 text-slate-400">
                      {notTestableHypotheses.length} hypothesis {notTestableHypotheses.length > 1 ? "checks" : "check"} did not meet inference prerequisites
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono text-slate-500">—</td>
                    <td className="py-2.5 px-3 text-right font-mono text-slate-500">—</td>
                    <td className="py-2.5 px-3 text-right font-mono text-slate-400">—</td>
                    <td className="py-2.5 px-3 text-center text-slate-500">
                      {showNotTestable ? <ChevronDown className="w-4 h-4 mx-auto" /> : <ChevronRight className="w-4 h-4 mx-auto" />}
                    </td>
                  </tr>

                  {showNotTestable &&
                    notTestableHypotheses.map((nth, nidx) => {
                      const fi = nth.feature ? FEATURE_MAP[nth.feature] : null;
                      const label = fi?.label || nth.feature || "Factor";
                      return (
                        <tr key={`nt_${nidx}`} className="bg-slate-950/70 border-b border-slate-800/80">
                          <td className="py-2 px-3 pl-6 text-slate-500 font-mono">◌ Not testable</td>
                          <td className="py-2 px-3 text-slate-400 font-medium">
                            {label} ({nth.direction || "tested"})
                          </td>
                          <td colSpan={5} className="py-2 px-3 text-slate-500 text-xs">
                            {nth.reason || "Prerequisites for balanced statistical testing were not met."}
                          </td>
                        </tr>
                      );
                    })}
                </>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
