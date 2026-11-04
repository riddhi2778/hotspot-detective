"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronRight, Compass } from "lucide-react";
import { CellSummary } from "./RankedHotspots";
import {
  FEATURE_MAP,
  getWhyTestNext,
  humanReadableReason,
} from "../utils/featureLabels";

export interface TimelineStepItem {
  step: number;
  type: string;
  title?: string;
  status?: "supported" | "rejected" | "not_testable" | string;
  feature?: string;
  direction?: string;
  effect_c?: number;
  p_value?: number;
  n_twins?: number;
  reason?: string;
  details?: any;
  evaluations?: any[];
}

interface InvestigationTimelineProps {
  activeCell: CellSummary | null;
  steps: TimelineStepItem[];
  isStreaming: boolean;
  statusMessage: string;
  neighborhoodName?: string;
}

export const InvestigationTimeline: React.FC<InvestigationTimelineProps> = ({
  activeCell,
  steps,
  isStreaming,
  statusMessage,
  neighborhoodName,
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

  const displayName = neighborhoodName || `Area #${activeCell.cell_id}`;

  // Find step 1 (evidence)
  const evidenceStep = steps.find((s) => s.type === "evidence");
  const rawFeatures = evidenceStep?.details?.features || {};

  // Find critic step
  const criticStep = steps.find((s) => s.type === "critic_review" || s.type === "critic");
  const criticEvals: any[] = criticStep?.details?.evaluations || criticStep?.evaluations || [];

  // Filter hypothesis steps:
  // Requirement 4: Exclude elevation and distance to water from causes and interventions
  const hypothesisSteps = steps.filter(
    (s) =>
      (s.type === "hypothesis_test" || s.type === "hypothesis") &&
      s.feature !== "elev_m" &&
      s.feature !== "dist_water_m"
  );

  // Group hypotheses: testable (N >= 8) vs not testable (N < 8 or status == 'not_testable')
  const testableHypotheses = hypothesisSteps.filter(
    (s) => (s.n_twins ?? 0) >= 8 && s.status !== "not_testable"
  );
  const notTestableHypotheses = hypothesisSteps.filter(
    (s) => (s.n_twins ?? 0) < 8 || s.status === "not_testable"
  );

  // Surface and baseline temperatures for contribution bar
  const observedLST = activeCell.observed_lst_c;
  const baselineLST = activeCell.baseline_lst_c;
  const excessHeat = activeCell.excess_lst_c;

  // Percentage split for baseline-to-cell contribution bar (normalized around 40-52°C scale)
  const minScale = 42.0;
  const maxScale = 52.0;
  const baselineWidthPct = Math.max(10, Math.min(85, ((baselineLST - minScale) / (maxScale - minScale)) * 100));
  const excessWidthPct = Math.max(5, Math.min(30, (excessHeat / (maxScale - minScale)) * 100));

  const toggleRow = (id: string) => {
    setExpandedRow((prev) => (prev === id ? null : id));
  };

  return (
    <div className="space-y-4">
      {/* ───────────────────────────────────────────────────────────── */}
      {/* 1. Active Hotspot Summary Banner */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="bg-slate-900 border border-slate-800 rounded p-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-2xl font-bold text-slate-100">
              {displayName}
            </h2>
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
              {activeCell.centroid_lat.toFixed(4)}°N, {activeCell.centroid_lon.toFixed(4)}°E · Jaipur, Rajasthan
            </span>
          </div>
        </div>

        {/* Temperature & Risk Metrics (Amber accent for heat metrics only) */}
        <div className="flex items-center gap-2">
          <div className="bg-slate-950 border border-slate-800 rounded px-3 py-2 text-right">
            <div className="text-xs text-slate-400 font-medium">Surface Temp</div>
            <div className="text-xl font-bold font-mono text-amber-400">
              {observedLST.toFixed(2)}°C
            </div>
          </div>

          <div className="bg-slate-950 border border-slate-800 rounded px-3 py-2 text-right">
            <div className="text-xs text-slate-400 font-medium">City Baseline</div>
            <div className="text-xl font-bold font-mono text-slate-300">
              {baselineLST.toFixed(2)}°C
            </div>
          </div>

          <div className="bg-slate-950 border border-slate-800 rounded px-3 py-2 text-right">
            <div className="text-xs text-slate-400 font-medium">Excess Heat</div>
            <div className="text-xl font-bold font-mono text-amber-400">
              +{excessHeat.toFixed(2)}°C
            </div>
          </div>

          <div className="bg-slate-950 border border-slate-800 rounded px-3 py-2 text-right">
            <div className="text-xs text-slate-400 font-medium">Exposed Population</div>
            <div className="text-xl font-bold font-mono text-slate-100">
              {Math.round(activeCell.population).toLocaleString()}
            </div>
          </div>
        </div>
      </div>

      {/* ───────────────────────────────────────────────────────────── */}
      {/* 2. Step 1: Evidence Table & Baseline-to-Cell Contribution Bar */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="bg-slate-900 border border-slate-800 rounded p-4 space-y-4">
        {/* Step 1 Header & Requirement 5 rationale */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 border-b border-slate-800 pb-2">
          <div>
            <h3 className="text-sm font-bold text-slate-100">
              Step 1: Satellite & Geospatial Evidence Ingested
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Why this step first: Ingest multi-spectral Landsat thermal data and land-use rasters to establish regional baseline deviation.
            </p>
          </div>
          <span className="text-xs font-mono text-slate-400 bg-slate-950 px-2 py-0.5 rounded border border-slate-800 self-start sm:self-auto">
            11,312 Grid Cells
          </span>
        </div>

        {/* Requirement 1: Baseline-to-Cell Contribution Bar */}
        <div className="bg-slate-950 border border-slate-800 rounded p-3 space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-slate-300 uppercase tracking-wider">
              Thermal Accumulation: Baseline to Local Surface Heat
            </span>
            <span className="font-mono text-xs text-slate-400">
              Baseline: <span className="text-slate-200 font-bold">{baselineLST.toFixed(2)}°C</span> + Excess:{" "}
              <span className="text-amber-400 font-bold">+{excessHeat.toFixed(2)}°C</span> = Surface:{" "}
              <span className="text-amber-400 font-bold">{observedLST.toFixed(2)}°C</span>
            </span>
          </div>

          {/* Visual Progressive Bar */}
          <div className="h-6 w-full bg-slate-900 rounded border border-slate-800 flex overflow-hidden">
            <div
              style={{ width: `${baselineWidthPct}%` }}
              className="bg-slate-700 flex items-center justify-center text-xs font-mono text-slate-200 border-r border-slate-800"
              title={`City Regional Baseline: ${baselineLST.toFixed(2)}°C`}
            >
              City Regional Baseline ({baselineLST.toFixed(1)}°C)
            </div>
            <div
              style={{ width: `${excessWidthPct}%` }}
              className="bg-amber-500 flex items-center justify-center text-xs font-mono text-slate-950 font-bold"
              title={`Local Excess Urban Heat: +${excessHeat.toFixed(2)}°C`}
            >
              +{excessHeat.toFixed(2)}°C
            </div>
          </div>
        </div>

        {/* Requirement 1: Unified Factor Table */}
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400 font-semibold bg-slate-950/60">
                <th className="py-2 px-3">Factor / Characteristic</th>
                <th className="py-2 px-3">Observed Value</th>
                <th className="py-2 px-3 w-[220px]">City-Wide Percentile</th>
                <th className="py-2 px-3 text-right">Heat Contribution (°C)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {/* Group 1: Actionable Urban Surface Features */}
              <tr className="bg-slate-950/30">
                <td colSpan={4} className="py-1 px-3 text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  Actionable Urban Surface Factors
                </td>
              </tr>
              {["built_frac", "tree_frac", "ndvi", "bare_frac", "grass_frac", "water_frac"].map((key) => {
                const fi = FEATURE_MAP[key];
                const raw = rawFeatures[key] || {};
                const val = typeof raw.value === "number" ? raw.value : 0;
                const pct = typeof raw.percentile === "number" ? raw.percentile : 50;
                const contrib = typeof raw.contribution_c === "number" ? raw.contribution_c : 0;

                return (
                  <tr key={key} className="hover:bg-slate-800/40 transition-colors">
                    <td className="py-2 px-3 font-medium text-slate-200">
                      {fi?.label || key}
                    </td>
                    <td className="py-2 px-3 font-mono text-slate-300">
                      {fi ? fi.formatValue(val) : val.toFixed(3)}
                    </td>
                    <td className="py-2 px-3">
                      <div className="flex items-center gap-2">
                        <div className="h-2 flex-1 bg-slate-800 rounded overflow-hidden">
                          <div
                            style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
                            className="h-full bg-slate-400"
                          />
                        </div>
                        <span className="font-mono text-slate-400 w-12 text-right">
                          {pct.toFixed(1)}%ile
                        </span>
                      </div>
                    </td>
                    <td className="py-2 px-3 text-right font-mono">
                      {contrib > 0 ? (
                        <span className="text-amber-400 font-bold">+{contrib.toFixed(2)}°C</span>
                      ) : (
                        <span className="text-slate-400">{contrib.toFixed(2)}°C</span>
                      )}
                    </td>
                  </tr>
                );
              })}

              {/* Group 2: Requirement 4 - Exogenous Geographic Controls */}
              <tr className="bg-slate-950/30">
                <td colSpan={4} className="py-1 px-3 text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  Geographic Baseline Controls (Immutable Topography)
                </td>
              </tr>
              {["elev_m", "dist_water_m"].map((key) => {
                const fi = FEATURE_MAP[key];
                const raw = rawFeatures[key] || {};
                const val = typeof raw.value === "number" ? raw.value : 0;
                const pct = typeof raw.percentile === "number" ? raw.percentile : 50;

                return (
                  <tr key={key} className="hover:bg-slate-800/40 transition-colors">
                    <td className="py-2 px-3 font-medium text-slate-400">
                      {fi?.label || key}
                    </td>
                    <td className="py-2 px-3 font-mono text-slate-400">
                      {fi ? fi.formatValue(val) : val.toFixed(1)}
                    </td>
                    <td className="py-2 px-3">
                      <div className="flex items-center gap-2">
                        <div className="h-2 flex-1 bg-slate-800 rounded overflow-hidden">
                          <div
                            style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
                            className="h-full bg-slate-500"
                          />
                        </div>
                        <span className="font-mono text-slate-500 w-12 text-right">
                          {pct.toFixed(1)}%ile
                        </span>
                      </div>
                    </td>
                    <td className="py-2 px-3 text-right font-mono text-slate-400">
                      Geographic Control (Fixed)
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* ───────────────────────────────────────────────────────────── */}
      {/* 3. Requirement 2: Hypotheses Compact Ledger */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="bg-slate-900 border border-slate-800 rounded p-4 space-y-3">
        <div className="flex items-center justify-between border-b border-slate-800 pb-2">
          <div>
            <h3 className="text-sm font-bold text-slate-100">
              Autonomous Causal Investigation Ledger
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Empirical counterfactual twin matching on 11,312 Jaipur cells · Caliper matching with covariate distance &lt; 3.5 std dev
            </p>
          </div>
          <span className="text-xs font-mono text-slate-400 bg-slate-950 px-2 py-0.5 rounded border border-slate-800">
            {statusMessage || (isStreaming ? "Testing..." : "Idle")}
          </span>
        </div>

        {/* Ledger Table */}
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400 font-semibold bg-slate-950/60">
                <th className="py-2 px-3 w-[130px]">Result</th>
                <th className="py-2 px-3">Hypothesis Tested</th>
                <th className="py-2 px-3">Why Tested Next</th>
                <th className="py-2 px-3 text-right">Est. Cooling</th>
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
                const effect = st.effect_c ?? 0;
                const pVal = st.p_value ?? 1.0;
                const nTwins = st.n_twins ?? 0;
                const whyNext = st.feature ? getWhyTestNext(st.feature, st.direction) : "Investigating covariate.";

                const matchingCritic = criticEvals.find((ev: any) => ev.feature === st.feature);

                return (
                  <React.Fragment key={rowId}>
                    <tr
                      onClick={() => toggleRow(rowId)}
                      className={`cursor-pointer transition-colors ${
                        isExpanded ? "bg-slate-800/80" : "hover:bg-slate-800/40"
                      }`}
                    >
                      {/* Status by Shape and Text, NOT color */}
                      <td className="py-2.5 px-3 whitespace-nowrap">
                        {isSup ? (
                          <div className="flex items-center gap-1.5 font-bold text-slate-100">
                            <span className="text-sm leading-none">●</span>
                            <span>Supported</span>
                          </div>
                        ) : (
                          <div className="flex items-center gap-1.5 text-slate-400 font-medium">
                            <span className="text-sm leading-none">○</span>
                            <span>Not supported</span>
                          </div>
                        )}
                      </td>

                      <td className="py-2.5 px-3 font-semibold text-slate-200">
                        {label} {st.direction ? `(${st.direction})` : ""}
                      </td>

                      <td className="py-2.5 px-3 text-slate-400 max-w-[280px]">
                        {whyNext}
                      </td>

                      <td className="py-2.5 px-3 text-right font-mono text-amber-400 font-bold">
                        +{effect.toFixed(2)}°C
                      </td>

                      <td className="py-2.5 px-3 text-right font-mono text-slate-300">
                        {pVal < 0.001 ? "p < 0.001" : `p = ${pVal.toFixed(4)}`}
                      </td>

                      <td className="py-2.5 px-3 text-right font-mono text-slate-300">
                        {nTwins} twins
                      </td>

                      <td className="py-2.5 px-3 text-center text-slate-400">
                        {isExpanded ? (
                          <ChevronDown className="w-4 h-4 mx-auto" />
                        ) : (
                          <ChevronRight className="w-4 h-4 mx-auto" />
                        )}
                      </td>
                    </tr>

                    {/* Inline Expanded Details */}
                    {isExpanded && (
                      <tr className="bg-slate-950/80 border-b border-slate-800">
                        <td colSpan={7} className="p-4 space-y-3">
                          <div className="bg-slate-900 border border-slate-800 rounded p-3 space-y-2">
                            <div className="text-xs font-bold text-slate-200 uppercase tracking-wider">
                              Counterfactual Receipt & Twin Evidence
                            </div>
                            <p className="text-xs text-slate-300 leading-relaxed">
                              {humanReadableReason(
                                st.feature || "",
                                st.direction || "",
                                st.status || "rejected",
                                effect,
                                pVal,
                                nTwins
                              )}
                            </p>
                            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1 font-mono text-xs">
                              <div className="bg-slate-950 p-2 rounded border border-slate-800">
                                <span className="text-slate-500 block">Observed Cooling</span>
                                <span className="text-amber-400 font-bold">+{effect.toFixed(2)}°C</span>
                              </div>
                              <div className="bg-slate-950 p-2 rounded border border-slate-800">
                                <span className="text-slate-500 block">Statistical Significance</span>
                                <span className="text-slate-200 font-bold">
                                  {pVal < 0.001 ? "p < 0.001 (Valid)" : `p = ${pVal.toFixed(4)}`}
                                </span>
                              </div>
                              <div className="bg-slate-950 p-2 rounded border border-slate-800">
                                <span className="text-slate-500 block">Twin Cohort Size</span>
                                <span className="text-slate-200 font-bold">{nTwins} comparable areas</span>
                              </div>
                            </div>

                            {/* Meta Muse Wonder Scientific Review consensus */}
                            {matchingCritic && (
                              <div className="mt-2 pt-2 border-t border-slate-800 text-xs">
                                <div className="text-slate-400 font-semibold flex items-center gap-1.5">
                                  <span>Meta Muse Wonder Review:</span>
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

              {/* Requirement 2: Group "Not testable" (<8 twins) into ONE collapsed grey row */}
              {notTestableHypotheses.length > 0 && (
                <>
                  <tr
                    onClick={() => setShowNotTestable(!showNotTestable)}
                    className="bg-slate-950/40 hover:bg-slate-800/40 cursor-pointer border-t border-slate-800"
                  >
                    <td className="py-2.5 px-3">
                      <div className="flex items-center gap-1.5 font-medium text-slate-400">
                        <span className="text-sm leading-none">◌</span>
                        <span>Not testable</span>
                      </div>
                    </td>
                    <td colSpan={2} className="py-2.5 px-3 text-slate-400">
                      {notTestableHypotheses.length} factor{notTestableHypotheses.length > 1 ? "s" : ""} with insufficient counterfactual twins (&lt; 8 twins in city)
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono text-slate-500">—</td>
                    <td className="py-2.5 px-3 text-right font-mono text-slate-500">—</td>
                    <td className="py-2.5 px-3 text-right font-mono text-slate-400">
                      &lt;8 twins
                    </td>
                    <td className="py-2.5 px-3 text-center text-slate-500">
                      {showNotTestable ? (
                        <ChevronDown className="w-4 h-4 mx-auto" />
                      ) : (
                        <ChevronRight className="w-4 h-4 mx-auto" />
                      )}
                    </td>
                  </tr>

                  {/* Expanded Not Testable Factors */}
                  {showNotTestable &&
                    notTestableHypotheses.map((nth, nidx) => {
                      const fi = nth.feature ? FEATURE_MAP[nth.feature] : null;
                      const label = fi?.label || nth.feature || "Factor";

                      return (
                        <tr key={`nt_${nidx}`} className="bg-slate-950/70 border-b border-slate-800/80">
                          <td className="py-2 px-3 pl-6 text-slate-500 font-mono">
                            ◌ &lt;8 twins
                          </td>
                          <td className="py-2 px-3 text-slate-400 font-medium">
                            {label} ({nth.direction || "tested"})
                          </td>
                          <td colSpan={5} className="py-2 px-3 text-slate-500 text-xs">
                            Not testable: Only {nth.n_twins ?? 0} comparable areas in Jaipur share matching baseline topography and development density. A statistically valid counterfactual test requires at least 8 twin areas before public funds can be evaluated.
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
