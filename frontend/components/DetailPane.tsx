"use client";

import React, { useState } from "react";
import { CellSummary } from "./RankedHotspots";
import {
  isFiniteNumber,
  computeModelResidual,
  computeMedianExcess,
  formatFeatureStat,
  isTraceValidForCell,
  partitionHypotheses,
  formatNullableTempDiff,
  formatNullablePValue,
  formatExecutionModeDisplay,
  formatCellLocalityDisplay,
} from "../utils/metrics";

export interface TraceStatus {
  state: "idle" | "loading" | "ready" | "unavailable" | "version_mismatch" | "error";
  message?: string;
}

interface DetailPaneProps {
  activeCell: CellSummary | null;
  neighborhoodName?: string;
  traceData?: any;
  traceStatus?: TraceStatus;
  isLive?: boolean;
  isReplay?: boolean;
  totalCells?: number;
  datasetVersion?: string;
  studyAreaMedianLstC?: number | null;
}

export const DetailPane: React.FC<DetailPaneProps> = ({
  activeCell,
  neighborhoodName,
  traceData,
  traceStatus = { state: "idle" },
  isLive = false,
  isReplay = true,
  totalCells,
  datasetVersion,
  studyAreaMedianLstC,
}) => {
  const [expandedHypothesis, setExpandedHypothesis] = useState<string | null>(null);
  const [expandedAction, setExpandedAction] = useState<string | null>(null);

  if (!activeCell) return null;

  // Enforce strict cell_id and dataset_version matching; never display another cell's or version's trace
  const cellTrace = isTraceValidForCell(traceData, activeCell.cell_id, datasetVersion)
    ? traceData
    : null;

  const loc = formatCellLocalityDisplay(activeCell);
  const displayName = loc.primaryLabel;

  const obsVal = activeCell.observed_lst_c;
  const baseVal = activeCell.baseline_lst_c;
  const resolvedMedian =
    isFiniteNumber(studyAreaMedianLstC)
      ? studyAreaMedianLstC
      : isFiniteNumber(activeCell.city_median_lst_c)
      ? activeCell.city_median_lst_c
      : isFiniteNumber(cellTrace?.city_median_lst_c)
      ? cellTrace.city_median_lst_c
      : null;

  const residualHeat =
    computeModelResidual(obsVal, baseVal) ??
    (isFiniteNumber(activeCell.residual_excess_lst_c) ? activeCell.residual_excess_lst_c : null);
  const medianExcess =
    computeMedianExcess(obsVal, resolvedMedian) ??
    (isFiniteNumber(activeCell.excess_over_median_c) ? activeCell.excess_over_median_c : null);

  const surfaceTemp = isFiniteNumber(obsVal) ? obsVal.toFixed(1) : "—";
  const baselineTemp = isFiniteNumber(baseVal) ? baseVal.toFixed(2) : "—";
  const cityMedianTemp = resolvedMedian !== null ? resolvedMedian.toFixed(2) : "—";
  const residents = isFiniteNumber(activeCell.population)
    ? Math.round(activeCell.population).toLocaleString()
    : "—";

  const modeDisplayLabel = !cellTrace
    ? isReplay
      ? "Replay unavailable"
      : "No completed run"
    : formatExecutionModeDisplay(
        cellTrace.execution_mode,
        isReplay,
        cellTrace.trace_origin_mode || cellTrace.execution_mode
      );

  const fallbackReason: string | null = cellTrace?.fallback_reason || null;

  const evidenceStep = cellTrace?.timeline?.find((s: any) => s.type === "evidence");
  const rawFeatures = evidenceStep?.details?.features || {};
  const timelineSteps: any[] = cellTrace?.timeline || [];
  const workCard = cellTrace?.work_card || {};
  const fixOptions: any[] = workCard.fix_options || [];

  const bf = formatFeatureStat(rawFeatures["built_frac"], 100, "%", 1);
  const tf = formatFeatureStat(rawFeatures["tree_frac"], 100, "%", 1);
  const barf = formatFeatureStat(rawFeatures["bare_frac"], 100, "%", 1);
  const gf = formatFeatureStat(rawFeatures["grass_frac"], 100, "%", 1);
  const wf = formatFeatureStat(rawFeatures["water_frac"], 100, "%", 1);
  const nd = formatFeatureStat(rawFeatures["ndvi"], 1, "", 2);

  const profileFactors = [
    { name: "Built-up density", value: bf.valStr, pct: bf.pct, pctText: bf.pctText },
    { name: "Tree canopy", value: tf.valStr, pct: tf.pct, pctText: tf.pctText },
    { name: "Bare/paved ground", value: barf.valStr, pct: barf.pct, pctText: barf.pctText },
    { name: "Lawn cover", value: gf.valStr, pct: gf.pct, pctText: gf.pctText },
    { name: "Surface water", value: wf.valStr, pct: wf.pct, pctText: wf.pctText },
    { name: "Vegetation health (NDVI)", value: nd.valStr, pct: nd.pct, pctText: nd.pctText },
  ];

  const elevFeat = rawFeatures["elev_m"];
  const elevStat = formatFeatureStat(elevFeat, 1, " m", 0);
  const waterDistFeat = rawFeatures["dist_water_m"];
  const waterDistRaw = waterDistFeat && isFiniteNumber(waterDistFeat.value) ? waterDistFeat.value : null;
  const waterDistVal =
    waterDistRaw !== null
      ? waterDistRaw >= 1000
        ? `${(waterDistRaw / 1000).toFixed(1)} km`
        : `${Math.round(waterDistRaw)} m`
      : "Data unavailable";
  const waterDistPct = waterDistFeat && isFiniteNumber(waterDistFeat.percentile) ? waterDistFeat.percentile : null;

  const controlsFactors = [
    { name: "Elevation", value: elevStat.valStr, pct: elevStat.pct, pctText: elevStat.pctText },
    {
      name: "Distance to water",
      value: waterDistVal,
      pct: waterDistPct,
      pctText: waterDistPct !== null ? `${waterDistPct.toFixed(1)}th` : "—",
    },
  ];

  const featureMeta: Record<string, { name: string; targetName: string }> = {
    tree_frac: { name: "Low tree canopy", targetName: "Tree canopy" },
    built_frac: { name: "Built-up surface fraction", targetName: "Built-up density" },
    ndvi: { name: "Vegetation index (NDVI)", targetName: "Vegetation health" },
    bare_frac: { name: "Bare and sparse ground", targetName: "Bare/paved ground" },
    grass_frac: { name: "Grassland cover", targetName: "Lawn cover" },
    water_frac: { name: "Surface water", targetName: "Surface water" },
    elev_m: { name: "Terrain elevation", targetName: "Terrain elevation" },
    dist_water_m: { name: "Distance to water", targetName: "Distance to water" },
  };

  const { testable: testableSteps, notTestable: nonTestableSteps } = cellTrace
    ? partitionHypotheses(timelineSteps, workCard)
    : { testable: [], notTestable: [] };

  const hypothesesList = testableSteps.map((st: any, idx: number) => {
    const meta = featureMeta[st.feature] || { name: st.feature, targetName: st.feature };
    const feat = rawFeatures[st.feature];
    const stepPrefix = isFiniteNumber(st.step) ? `Step ${st.step}` : `Test ${idx + 1}`;
    let featureEvidenceNote = `${stepPrefix}: tested matched comparison for ${meta.targetName.toLowerCase()}.`;
    if (feat && isFiniteNumber(feat.value)) {
      const pctTxt = isFiniteNumber(feat.percentile) ? `${feat.percentile.toFixed(1)}th study-area percentile` : "observed value";
      if (st.feature === "tree_frac") {
        featureEvidenceNote = `${stepPrefix}: ${(feat.value * 100).toFixed(1)}% tree canopy (${pctTxt}).`;
      } else if (st.feature === "built_frac") {
        featureEvidenceNote = `${stepPrefix}: ${(feat.value * 100).toFixed(1)}% built-up fraction (${pctTxt}).`;
      } else if (st.feature === "ndvi") {
        featureEvidenceNote = `${stepPrefix}: NDVI ${feat.value.toFixed(2)} (${pctTxt}).`;
      } else if (st.feature === "bare_frac") {
        featureEvidenceNote = `${stepPrefix}: ${(feat.value * 100).toFixed(1)}% bare/sparse ground (${pctTxt}).`;
      } else if (st.feature === "grass_frac") {
        featureEvidenceNote = `${stepPrefix}: ${(feat.value * 100).toFixed(1)}% grassland cover (${pctTxt}).`;
      }
    }

    const maxSmd = isFiniteNumber(st.max_abs_smd) ? st.max_abs_smd : null;
    const isMarginalBalance = st.balance_quality === "marginal" || (maxSmd !== null && maxSmd > 0.5);

    return {
      id: st.feature,
      status: st.status,
      name: meta.name,
      evidenceNote: featureEvidenceNote,
      contrastStr:
        st.is_measured === false
          ? "—"
          : formatNullableTempDiff(st.effect_c).replace(" twin diff", " observed contrast"),
      pVal: st.is_measured === false ? "—" : formatNullablePValue(st.p_value),
      clusterPVal:
        st.is_measured !== false && isFiniteNumber(st.spatial_cluster_p_value)
          ? `1 km cluster sensitivity: ${formatNullablePValue(st.spatial_cluster_p_value)}`
          : null,
      areas: isFiniteNumber(st.n_twins) ? `${st.n_twins} matched areas` : "—",
      maxSmd,
      balanceQuality: st.balance_quality || (isMarginalBalance ? "marginal" : null),
      isMarginalBalance,
      explanation: st.reason || "Evaluated via 1,000-iteration Monte Carlo permutation test.",
    };
  });

  const defaultActionMeta: Record<string, { action: string; target: string; mechanism: string }> = {
    tree_frac: {
      action: "Candidate shade-tree corridors (Neem, Khejri, Amaltas)",
      target: "Tree canopy",
      mechanism: "Candidate street-level shading and transpiration lever; cooling magnitude depends on site geometry, species, and irrigation (not experimentally validated here).",
    },
    built_frac: {
      action: "Candidate cool roofs / high-SRI coatings",
      target: "Built-up density",
      mechanism: "Reflective roof surfaces alter daytime solar absorption; exact building-level savings are not simulated at 300 m grid scale.",
    },
    ndvi: {
      action: "Candidate connected green corridors",
      target: "Vegetation health",
      mechanism: "Interlinking fragmented vegetated patches; local cooling magnitude requires site-level validation.",
    },
    bare_frac: {
      action: "Candidate xeriscape ground cover & dust stabilisation",
      target: "Bare/paved ground",
      mechanism: "Native drought-tolerant ground cover over exposed dry soil; further field validation required.",
    },
    grass_frac: {
      action: "Candidate pocket turf and bioswales",
      target: "Lawn cover",
      mechanism: "Vegetated buffer strips along roadways; further field validation required.",
    },
  };

  const supportedCausesList: any[] = workCard.supported_causes || [];
  const actionsList = fixOptions.map((opt: any, idx: number) => {
    const featKey = opt.linked_cause || opt.feature;
    const meta = defaultActionMeta[featKey] || {
      action: opt.intervention || "Candidate Intervention",
      target: featKey || "Surface",
      mechanism: opt.associated_effect || "Candidate surface lever; further validation required.",
    };
    const matchingHyp = hypothesesList.find((h) => h.id === featKey);
    const matchingSupported = supportedCausesList.find((sc) => sc.feature === featKey);
    const assocStr = matchingHyp ? matchingHyp.contrastStr : "Matched contrast";

    return {
      id: `act-${idx}`,
      action: meta.action,
      target: meta.target,
      effect: assocStr,
      confidence: matchingSupported?.confidence || "Code-assigned",
      mechanism: opt.associated_effect || meta.mechanism,
    };
  });

  const supportedHyps = hypothesesList.filter((h) => h.status === "supported");
  const topDriver = supportedHyps[0];
  const secondDriver = supportedHyps[1];
  const topConf = supportedCausesList[0]?.confidence;

  const criticStep = timelineSteps.find((s: any) => s.type === "critic_review");
  const criticResult = workCard?.critic_result || criticStep || null;
  const criticEvals: any[] = criticResult?.evaluations || [];
  const criticAgrees = criticEvals.filter((e: any) => e.verdict === "Agrees").length;
  const totalFindings = criticEvals.length;
  const flaggedEval = criticEvals.find((e: any) => e.verdict !== "Agrees");
  const criticMode = criticResult?.execution_mode || "not_run";
  const criticFallbackReason: string | null = criticResult?.fallback_reason || null;
  const criticModeLabel =
    criticMode === "live_api"
      ? "Live Meta Wonder model check (not external field validation)"
      : criticMode === "skipped"
      ? "Skipped (not run — no supported drivers)"
      : criticMode === "simulated_fallback"
      ? "Simulated fallback (not independent peer review)"
      : criticMode === "offline_emulator"
      ? "Emulator-generated (Muse Wonder offline emulator — not independent peer review)"
      : "Not recorded";

  return (
    <div className="bg-white border border-[#E4E2DC] rounded-[6px] p-6 space-y-6 text-[#16181D]">
      {/* 1. Header */}
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4 border-b border-[#E4E2DC] pb-4">
        <div>
          <h2 className="text-[28px] font-semibold text-[#16181D] leading-tight">
            {displayName}
          </h2>
          <div className="text-[12px] font-mono text-[#8A8F98] mt-1 flex flex-wrap items-center gap-2">
            <span>Grid #{activeCell.cell_id} · {activeCell.centroid_lat.toFixed(4)}°N, {activeCell.centroid_lon.toFixed(4)}°E</span>
            {loc.hasLocality ? (
              <span
                className="px-1.5 py-0.5 rounded bg-[#F7F6F3] border border-[#E4E2DC] text-[#5B6068] text-[11px]"
                title={loc.sourceMetaLabel || undefined}
              >
                {loc.badgeText}
              </span>
            ) : (
              <span className="px-1.5 py-0.5 rounded bg-[#F7F6F3] border border-[#E4E2DC] text-[#8A8F98] text-[11px]">
                Locality unavailable
              </span>
            )}
            <span className="px-1.5 py-0.5 rounded bg-[#F7F6F3] border border-[#E4E2DC] text-[#5B6068] text-[11px]">
              {modeDisplayLabel}
            </span>
          </div>
          {loc.sourceMetaLabel && (
            <div className="text-[11px] text-[#8A8F98] mt-1">
              Locality source: {loc.sourceMetaLabel}
              {activeCell.locality_match_type ? ` · ${activeCell.locality_match_type}` : ""}
            </div>
          )}
          {fallbackReason && (cellTrace?.execution_mode === "simulated_fallback" || cellTrace?.execution_mode === "offline_emulator") && (
            <div className="text-[11px] font-mono text-[#8A8F98] mt-1">
              Fallback/emulator reason: {fallbackReason}
            </div>
          )}
        </div>

        {/* Metrics cleanly separating Median Excess vs Ridge Model Residual */}
        <div className="flex flex-wrap items-center gap-6 self-start sm:self-auto">
          <div>
            <div className="text-[20px] font-semibold text-[#16181D]">{surfaceTemp} °C</div>
            <div className="text-[12px] text-[#5B6068]">Observed LST</div>
          </div>

          <div>
            <div className="text-[20px] font-semibold text-[#B54708]">
              {medianExcess !== null ? `${medianExcess >= 0 ? "+" : ""}${medianExcess.toFixed(2)} °C` : "—"}
            </div>
            <div className="text-[12px] text-[#5B6068]">
              Study-area median excess (median {cityMedianTemp} °C)
            </div>
          </div>

          <div>
            <div className="text-[20px] font-semibold text-[#16181D]">
              {residualHeat !== null ? `${residualHeat >= 0 ? "+" : ""}${residualHeat.toFixed(2)} °C` : "—"}
            </div>
            <div className="text-[12px] text-[#5B6068]">
              Model residual (Ridge pred. {baselineTemp} °C)
            </div>
          </div>

          <div>
            <div className="text-[20px] font-semibold text-[#16181D]">{residents}</div>
            <div className="text-[12px] text-[#5B6068]">Residents</div>
          </div>
        </div>
      </div>

      {/* Explicit Unavailable / Loading / Version-Mismatch State Banner */}
      {!cellTrace && (
        <div className="bg-[#FAF9F6] border border-[#E4E2DC] rounded-[4px] p-4 space-y-1">
          <div className="text-[13px] font-semibold text-[#16181D]">
            {traceStatus.state === "loading"
              ? `Loading investigation trace for Grid #${activeCell.cell_id}...`
              : traceStatus.state === "version_mismatch"
              ? "Trace rejected due to dataset version mismatch"
              : `No compatible investigation trace loaded for Grid #${activeCell.cell_id}`}
          </div>
          <div className="text-[12px] text-[#5B6068]">
            {traceStatus.message ||
              "Switch to Run Agent above or request a replay trace generated against the active dataset version."}
          </div>
        </div>
      )}

      {/* 2. Verdict (non-causal observational phrasing) */}
      {cellTrace && (
        <div className="space-y-1">
          <p className="text-[20px] font-medium text-[#16181D] leading-snug">
            {topDriver
              ? `Supported observational associations: ${topDriver.name.toLowerCase()}${secondDriver ? ` and ${secondDriver.name.toLowerCase()}` : ""}. Matched areas differed by ${topDriver.contrastStr.replace(" observed contrast", "")}.`
              : "No individual surface factor met statistical support, spatial-cluster sensitivity, and covariate-balance thresholds."}
          </p>
          <div className="text-[12px] text-[#8A8F98]">
            {topConf ? `Code confidence: ${topConf}` : "No supported observational association"} · Evidence-checked statistical receipts; exploratory matched contrasts, further validation required.
          </div>
        </div>
      )}

      {/* 3. Cell profile (missing-safe, preserves true 0.0 values) */}
      <div className="space-y-2">
        <h3 className="text-[14px] font-semibold text-[#16181D]">Cell profile</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-[12px]">
            <thead>
              <tr className="border-b border-[#E4E2DC] text-[#8A8F98] pb-1">
                <th className="py-1.5 font-normal w-[28%]">Factor</th>
                <th className="py-1.5 font-normal w-[16%]">Value</th>
                <th className="py-1.5 font-normal w-[44%]">
                  Position among {(totalCells ?? 0) > 0 ? `${totalCells!.toLocaleString()} study-area cells` : "study-area grid"}
                </th>
                <th className="py-1.5 font-normal w-[12%] text-right">Percentile</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E4E2DC]/40">
              {profileFactors.map((f, i) => (
                <tr key={i} className="hover:bg-[#F1EFEA]/40 transition-colors">
                  <td className="py-2 text-[#16181D] font-medium">{f.name}</td>
                  <td className={`py-2 font-mono ${f.pct === null ? "text-[#8A8F98]" : "text-[#16181D]"}`}>
                    {f.value}
                  </td>
                  <td className="py-2 pr-4">
                    <div className="w-full h-[1px] bg-[#E4E2DC] relative my-2">
                      {f.pct !== null && (
                        <div
                          style={{ left: `${Math.min(100, Math.max(0, f.pct))}%` }}
                          className="absolute -top-[5px] -ml-[1px] w-[2px] h-[11px] bg-[#16181D]"
                        />
                      )}
                    </div>
                  </td>
                  <td className="py-2 text-right font-mono text-[#5B6068]">{f.pctText}</td>
                </tr>
              ))}

              <tr>
                <td colSpan={4} className="pt-3 pb-1 text-[12px] text-[#8A8F98] font-medium">
                  Held constant, not interventions
                </td>
              </tr>

              {controlsFactors.map((f, i) => (
                <tr key={`ctrl-${i}`} className="hover:bg-[#F1EFEA]/40 transition-colors">
                  <td className="py-2 text-[#5B6068]">{f.name}</td>
                  <td className="py-2 text-[#5B6068] font-mono">{f.value}</td>
                  <td className="py-2 pr-4">
                    <div className="w-full h-[1px] bg-[#E4E2DC] relative my-2">
                      {f.pct !== null && (
                        <div
                          style={{ left: `${Math.min(100, Math.max(0, f.pct))}%` }}
                          className="absolute -top-[5px] -ml-[1px] w-[2px] h-[11px] bg-[#8A8F98]"
                        />
                      )}
                    </div>
                  </td>
                  <td className="py-2 text-right font-mono text-[#8A8F98]">{f.pctText}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* 4. Hypothesis outcomes */}
      {cellTrace && (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-[14px] font-semibold text-[#16181D]">
              Exploratory hypothesis test results
            </h3>
            <div className="flex items-center gap-3 text-[12px] text-[#5B6068]">
              <span className="flex items-center gap-1"><span>●</span> Supported</span>
              <span className="flex items-center gap-1"><span>○</span> Rejected</span>
              <span className="flex items-center gap-1 text-[#8A8F98]"><span>◌</span> Not testable</span>
            </div>
          </div>

          {isLive && (
            <div className="text-[12px] font-mono text-[#B54708] bg-[#FDF0C8]/50 border border-[#F8C95C] px-3 py-1.5 rounded-[4px] slide-in-row">
              {modeDisplayLabel}: running matched-cell hypothesis tests...
            </div>
          )}

          <div className="space-y-1 divide-y divide-[#E4E2DC]">
            {hypothesesList.length === 0 && nonTestableSteps.length === 0 && (
              <div className="py-2 text-[12px] text-[#8A8F98]">
                No testable hypotheses recorded for this trace.
              </div>
            )}

            {hypothesesList.map((h) => {
              const isExpanded = expandedHypothesis === h.id;
              return (
                <div
                  key={h.id}
                  onClick={() => setExpandedHypothesis(isExpanded ? null : h.id)}
                  className={`py-2.5 cursor-pointer rounded-[4px] transition-colors ${
                    isExpanded ? "bg-[#F1EFEA]/30 px-2" : "hover:bg-[#F1EFEA]/40 px-2"
                  }`}
                >
                  <div className="flex items-start justify-between gap-4">
                    <div className="flex items-start gap-2 min-w-0">
                      <span className="text-[13px] text-[#16181D] leading-none mt-0.5">
                        {h.status === "supported" ? "●" : "○"}
                      </span>
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[14px] font-medium text-[#16181D]">{h.name}</span>
                          {h.isMarginalBalance && (
                            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#FDF0C8] text-[#B54708] border border-[#F8C95C]">
                              Marginal balance{h.maxSmd !== null ? ` (max |SMD|=${h.maxSmd.toFixed(3)})` : ""}
                            </span>
                          )}
                        </div>
                        <div className="text-[12px] text-[#5B6068] mt-0.5">{h.evidenceNote}</div>
                      </div>
                    </div>

                    <div className="flex items-baseline gap-4 shrink-0 text-right">
                      <span className="text-[14px] font-medium text-[#B54708] font-mono">
                        {h.contrastStr}
                      </span>
                      <span className="text-[12px] font-mono text-[#5B6068]">{h.pVal}</span>
                      <span className="text-[12px] font-mono text-[#5B6068]">{h.areas}</span>
                    </div>
                  </div>

                  {isExpanded && (
                    <div className="mt-2 pl-5 pr-2 pt-1 text-[12px] text-[#5B6068] leading-relaxed border-t border-[#E4E2DC]/60 space-y-1">
                      <div>{h.explanation}</div>
                      {h.clusterPVal && (
                        <div className="font-mono text-[11px] text-[#5B6068]">{h.clusterPVal}</div>
                      )}
                      {h.isMarginalBalance && (
                        <div className="text-[11px] text-[#B54708]">
                          Warning: Marginal covariate balance (0.50 &lt; max |SMD| &lt;= 1.00) leaves potential residual confounding; do not treat this comparison as strictly balanced.
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}

            {nonTestableSteps.map((nt: any, idx: number) => (
              <div key={`nt-${nt.feature}-${idx}`} className="py-2 px-2 text-[12px] text-[#8A8F98] flex items-start justify-between gap-4">
                <div className="flex items-start gap-2">
                  <span>◌</span>
                  <div>
                    <span className="font-medium text-[#5B6068]">
                      Not testable — {featureMeta[nt.feature]?.targetName || nt.feature}:
                    </span>{" "}
                    <span>{nt.reason || "Prerequisites for statistical comparison were not met."}</span>
                  </div>
                </div>
                <div className="flex items-baseline gap-4 shrink-0 font-mono text-[12px]">
                  <span>{formatNullableTempDiff(null)}</span>
                  <span>{formatNullablePValue(null)}</span>
                </div>
              </div>
            ))}
          </div>

          <div className="text-[11px] text-[#8A8F98] bg-[#FAF9F6] border border-[#E4E2DC] rounded-[4px] px-3 py-2">
            Note: Exploratory hypothesis tests across multiple grid cells and features evaluate matched observational temperature contrasts and do not establish causal intervention effects.
          </div>
        </div>
      )}

      {/* 5. Candidate municipal interventions */}
      {cellTrace && (
        <div className="space-y-2">
          <h3 className="text-[14px] font-semibold text-[#16181D]">
            Candidate interventions (further validation required)
          </h3>

          {actionsList.length === 0 ? (
            <div className="text-[12px] text-[#8A8F98]">
              No candidate interventions linked because no tested factor met statistical support criteria. Further validation required.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="border-b border-[#E4E2DC] text-[#8A8F98] pb-1">
                    <th className="py-1.5 font-normal w-[45%]">Candidate intervention</th>
                    <th className="py-1.5 font-normal w-[23%]">Targets</th>
                    <th className="py-1.5 font-normal w-[20%]">Observed contrast</th>
                    <th className="py-1.5 font-normal w-[12%]">Confidence</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E4E2DC]/50">
                  {actionsList.map((act) => {
                    const isExpanded = expandedAction === act.id;
                    return (
                      <React.Fragment key={act.id}>
                        <tr
                          onClick={() => setExpandedAction(isExpanded ? null : act.id)}
                          className="cursor-pointer hover:bg-[#F1EFEA]/40 transition-colors"
                        >
                          <td className="py-2.5 text-[#16181D] font-medium">{act.action}</td>
                          <td className="py-2.5 text-[#5B6068]">{act.target}</td>
                          <td className="py-2.5 font-mono text-[#B54708]">{act.effect}</td>
                          <td className="py-2.5 text-[#16181D]">{act.confidence}</td>
                        </tr>
                        {isExpanded && (
                          <tr className="bg-[#FAF9F6]">
                            <td colSpan={4} className="px-3 py-2 text-[12px] text-[#5B6068] leading-relaxed border-b border-[#E4E2DC]">
                              <strong className="text-[#16181D]">Physical basis &amp; validation status: </strong>
                              {act.mechanism}
                            </td>
                          </tr>
                        )}
                      </React.Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <div className="text-[12px] text-[#8A8F98] pt-1">
            Candidate interventions are not experimentally validated; observed study-area contrasts cannot be summed or treated as guaranteed cooling predictions.
          </div>
        </div>
      )}

      {/* 6. Critic review */}
      {cellTrace && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[14px] font-semibold text-[#16181D]">
              Muse Wonder second-opinion check
            </h3>
            <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-[#F7F6F3] border border-[#E4E2DC] text-[#5B6068]">
              {criticModeLabel}
            </span>
          </div>
          {criticFallbackReason && (
            <div className="text-[11px] font-mono text-[#8A8F98]">
              Critic status note: {criticFallbackReason}
            </div>
          )}
          {criticMode === "skipped" || totalFindings === 0 ? (
            <div className="text-[12px] text-[#8A8F98]">
              Critic review skipped (not executed): no supported associations required evaluation for this cell.
            </div>
          ) : (
            <>
              <div className="text-[12px] text-[#5B6068]">
                {criticMode === "live_api"
                  ? `Model-generated check (Muse Wonder API) agreed with ${criticAgrees} of ${totalFindings} supported associations (automated second opinion, not external scientific validation).`
                  : `Emulator-generated check agreed with ${criticAgrees} of ${totalFindings} supported associations using local covariate-balance heuristics (offline emulator, not independent scientific peer review).`}
              </div>
              <div className="bg-[#F7F6F3] border border-[#E4E2DC] rounded-[4px] p-3 text-[12px] text-[#16181D]">
                {flaggedEval ? (
                  <>
                    <strong className="font-medium">
                      {criticMode === "live_api" ? "Model Challenge" : "Emulator Flag"} ({flaggedEval.feature}):{" "}
                    </strong>
                    {flaggedEval.rationale}
                  </>
                ) : (
                  <span>
                    {criticMode === "live_api"
                      ? `Muse Wonder API raised no Challenges across ${totalFindings} supported associations (further field validation still required).`
                      : `Offline critic heuristics flagged no threshold breaches across ${totalFindings} supported associations (not independent external review).`}
                  </span>
                )}
              </div>
            </>
          )}
        </div>
      )}

      {/* 7. Limits */}
      <div className="text-[12px] text-[#8A8F98] pt-3 border-t border-[#E4E2DC]">
        Daytime land surface temperature (Landsat 8/9 C2 L2, ~10:30 am local) · 300 m Jaipur Bounding-Box Study Area grid · code-checked statistical receipts; matched observational associations, not proven causation.
      </div>
    </div>
  );
};
