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
    { name: "Built-up cover", value: bf.valStr, pct: bf.pct, pctText: bf.pctText },
    { name: "Tree canopy", value: tf.valStr, pct: tf.pct, pctText: tf.pctText },
    { name: "Bare or sparsely vegetated ground", value: barf.valStr, pct: barf.pct, pctText: barf.pctText },
    { name: "Grassland cover", value: gf.valStr, pct: gf.pct, pctText: gf.pctText },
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
    built_frac: { name: "Built-up surface fraction", targetName: "Built-up cover" },
    ndvi: { name: "Vegetation index (NDVI)", targetName: "Vegetation health" },
    bare_frac: { name: "Bare or sparsely vegetated ground", targetName: "Bare or sparsely vegetated ground" },
    grass_frac: { name: "Grassland cover", targetName: "Grassland cover" },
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
      target: "Built-up cover",
      mechanism: "Reflective roof surfaces alter daytime solar absorption; exact building-level savings are not simulated at 300 m grid scale.",
    },
    ndvi: {
      action: "Candidate connected green corridors",
      target: "Vegetation health",
      mechanism: "Interlinking fragmented vegetated patches; local cooling magnitude requires site-level validation.",
    },
    bare_frac: {
      action: "Candidate xeriscape ground cover & dust stabilisation",
      target: "Bare or sparsely vegetated ground",
      mechanism: "Native drought-tolerant ground cover over exposed dry soil; further field validation required.",
    },
    grass_frac: {
      action: "Candidate vegetated ground-cover corridors and bioswales",
      target: "Grassland cover",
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
    <div className="w-full space-y-4 text-[#16181D]">
      {/* Section 1 — Hotspot Overview */}
      <section className="w-full bg-white border border-[#E4E2DC] rounded-[8px] p-5 sm:p-6 space-y-5">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-[#8A8F98]">
              Hotspot Overview
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {loc.hasLocality ? (
                <span
                  className="px-2 py-0.5 rounded-[4px] bg-[#FAF9F6] border border-[#E4E2DC] text-[#5B6068] text-[11px] font-mono"
                  title={loc.sourceMetaLabel || undefined}
                >
                  {loc.badgeText}
                </span>
              ) : (
                <span className="px-2 py-0.5 rounded-[4px] bg-[#FAF9F6] border border-[#E4E2DC] text-[#8A8F98] text-[11px] font-mono">
                  Locality unavailable
                </span>
              )}
              <span className="px-2 py-0.5 rounded-[4px] bg-[#FAF9F6] border border-[#E4E2DC] text-[#5B6068] text-[11px] font-mono">
                {modeDisplayLabel}
              </span>
            </div>
          </div>

          <h2 className="text-[26px] sm:text-[28px] font-semibold text-[#16181D] leading-tight">
            {displayName}
          </h2>

          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-[#5B6068] font-mono">
            <span>Grid #{activeCell.cell_id} · {activeCell.centroid_lat.toFixed(4)}°N, {activeCell.centroid_lon.toFixed(4)}°E</span>
            {loc.sourceMetaLabel && (
              <>
                <span className="text-[#C7C4BC]">·</span>
                <span className="font-sans text-[#8A8F98] text-[11px]">
                  Locality source: {loc.sourceMetaLabel}
                  {activeCell.locality_match_type ? ` · ${activeCell.locality_match_type}` : ""}
                </span>
              </>
            )}
          </div>

          {fallbackReason && (cellTrace?.execution_mode === "simulated_fallback" || cellTrace?.execution_mode === "offline_emulator") && (
            <div className="text-[11px] font-mono text-[#8A8F98]">
              Fallback/emulator reason: {fallbackReason}
            </div>
          )}
        </div>

        {/* Four Clean Metric Cards (separating Observed LST, Median Excess, Ridge Residual, Est. Population) */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 pt-1">
          <div className="bg-[#FAF9F6] border border-[#E4E2DC] rounded-[6px] p-3.5">
            <div className="text-[12px] text-[#5B6068]">Observed LST</div>
            <div className="text-[22px] font-semibold font-mono tabular-nums text-[#16181D] mt-1">
              {surfaceTemp} °C
            </div>
            <div className="text-[11px] text-[#8A8F98] mt-0.5">Landsat 8/9 daytime skin</div>
          </div>

          <div className="bg-[#FFFBEB] border border-[#F5D08A] rounded-[6px] p-3.5">
            <div className="text-[12px] text-[#5B6068]">Study-area median excess</div>
            <div className="text-[22px] font-semibold font-mono tabular-nums text-[#B54708] mt-1">
              {medianExcess !== null ? `${medianExcess >= 0 ? "+" : ""}${medianExcess.toFixed(2)} °C` : "—"}
            </div>
            <div className="text-[11px] text-[#8A8F98] mt-0.5">
              vs. {cityMedianTemp} °C bounding-box median
            </div>
          </div>

          <div className="bg-[#FAF9F6] border border-[#E4E2DC] rounded-[6px] p-3.5">
            <div className="text-[12px] text-[#5B6068]">Model residual</div>
            <div className="text-[22px] font-semibold font-mono tabular-nums text-[#16181D] mt-1">
              {residualHeat !== null ? `${residualHeat >= 0 ? "+" : ""}${residualHeat.toFixed(2)} °C` : "—"}
            </div>
            <div className="text-[11px] text-[#8A8F98] mt-0.5">
              Ridge predicted: {baselineTemp} °C
            </div>
          </div>

          <div className="bg-[#FAF9F6] border border-[#E4E2DC] rounded-[6px] p-3.5">
            <div className="text-[12px] text-[#5B6068]">Estimated population (WorldPop 2020)</div>
            <div className="text-[22px] font-semibold font-mono tabular-nums text-[#16181D] mt-1">
              {residents}
            </div>
            <div className="text-[11px] text-[#8A8F98] mt-0.5">2020 density × 0.09 km² cell</div>
          </div>
        </div>

        {/* Explicit Unavailable / Loading / Version-Mismatch State Banner */}
        {!cellTrace && (
          <div className="bg-[#FAF9F6] border border-[#E4E2DC] rounded-[6px] p-4 space-y-1">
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
      </section>

      {/* Section 2 — Supported Associations (Subtle Amber Panel) */}
      {cellTrace && (
        <section
          className={`w-full rounded-[8px] p-5 sm:p-6 space-y-2 border ${
            topDriver
              ? "bg-[#FFFBEB] border-[#F5D08A]"
              : "bg-white border-[#E4E2DC]"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span
              className={`text-[11px] font-semibold uppercase tracking-wider ${
                topDriver ? "text-[#B54708]" : "text-[#8A8F98]"
              }`}
            >
              Supported Observational Associations
            </span>
            <span
              className={`text-[11px] font-mono px-2 py-0.5 rounded-[4px] border ${
                topDriver
                  ? "bg-white border-[#F5D08A] text-[#B54708]"
                  : "bg-[#FAF9F6] border-[#E4E2DC] text-[#5B6068]"
              }`}
            >
              {topConf ? `Code confidence: ${topConf}` : "No supported observational association"}
            </span>
          </div>

          <p className="text-[18px] sm:text-[20px] font-medium text-[#16181D] leading-snug">
            {topDriver
              ? `Supported observational associations: ${topDriver.name.toLowerCase()}${secondDriver ? ` and ${secondDriver.name.toLowerCase()}` : ""}. Matched areas differed by ${topDriver.contrastStr.replace(" observed contrast", "")}.`
              : "No individual surface factor met statistical support, spatial-cluster sensitivity, and covariate-balance thresholds."}
          </p>

          <div className="text-[12px] text-[#5B6068]">
            Evidence-checked statistical receipts; exploratory matched contrasts, further validation required.
          </div>
        </section>
      )}

      {/* Section 3 — Cell Profile */}
      <section className="w-full bg-white border border-[#E4E2DC] rounded-[8px] p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[14px] font-semibold text-[#16181D]">Cell profile</h3>
          <span className="text-[12px] text-[#8A8F98]">
            Position among {(totalCells ?? 0) > 0 ? `${totalCells!.toLocaleString()} study-area cells` : "study-area grid"}
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-[12px] min-w-[540px]">
            <thead>
              <tr className="border-b border-[#E4E2DC] text-[#8A8F98]">
                <th className="py-2 font-medium w-[30%]">Factor</th>
                <th className="py-2 font-medium w-[16%]">Value</th>
                <th className="py-2 font-medium w-[42%]">Distribution across study area</th>
                <th className="py-2 font-medium w-[12%] text-right">Percentile</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E4E2DC]/60">
              {profileFactors.map((f, i) => (
                <tr key={i} className="hover:bg-[#FAF9F6] transition-colors">
                  <td className="py-2.5 text-[#16181D] font-medium">{f.name}</td>
                  <td className={`py-2.5 font-mono tabular-nums ${f.pct === null ? "text-[#8A8F98]" : "text-[#16181D]"}`}>
                    {f.value}
                  </td>
                  <td className="py-2.5 pr-4">
                    <div className="w-full h-[2px] bg-[#E4E2DC] relative my-2 rounded-full">
                      {f.pct !== null && (
                        <div
                          style={{ left: `${Math.min(100, Math.max(0, f.pct))}%` }}
                          className="absolute -top-[5px] -ml-[1.5px] w-[3px] h-[12px] rounded-full bg-[#16181D]"
                        />
                      )}
                    </div>
                  </td>
                  <td className="py-2.5 text-right font-mono tabular-nums text-[#5B6068]">{f.pctText}</td>
                </tr>
              ))}

              <tr className="bg-[#FAF9F6]">
                <td colSpan={4} className="py-2 px-1 text-[11px] font-medium uppercase tracking-wider text-[#8A8F98]">
                  Held constant — matching controls, not interventions
                </td>
              </tr>

              {controlsFactors.map((f, i) => (
                <tr key={`ctrl-${i}`} className="hover:bg-[#FAF9F6] transition-colors">
                  <td className="py-2.5 text-[#5B6068]">{f.name}</td>
                  <td className="py-2.5 text-[#5B6068] font-mono tabular-nums">{f.value}</td>
                  <td className="py-2.5 pr-4">
                    <div className="w-full h-[2px] bg-[#E4E2DC] relative my-2 rounded-full">
                      {f.pct !== null && (
                        <div
                          style={{ left: `${Math.min(100, Math.max(0, f.pct))}%` }}
                          className="absolute -top-[5px] -ml-[1.5px] w-[3px] h-[12px] rounded-full bg-[#8A8F98]"
                        />
                      )}
                    </div>
                  </td>
                  <td className="py-2.5 text-right font-mono tabular-nums text-[#8A8F98]">{f.pctText}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Section 4 — Hypothesis Results */}
      {cellTrace && (
        <section className="w-full bg-white border border-[#E4E2DC] rounded-[8px] p-5 sm:p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[14px] font-semibold text-[#16181D]">
              Exploratory hypothesis test results
            </h3>
            <div className="flex flex-wrap items-center gap-4 text-[12px] text-[#5B6068]">
              <span className="flex items-center gap-1.5"><span className="text-[#B54708]">●</span> Supported</span>
              <span className="flex items-center gap-1.5"><span>○</span> Rejected</span>
              <span className="flex items-center gap-1.5 text-[#8A8F98]"><span>◌</span> Not testable</span>
            </div>
          </div>

          {isLive && (
            <div className="text-[12px] font-mono text-[#B54708] bg-[#FFFBEB] border border-[#F5D08A] px-3.5 py-2 rounded-[6px] slide-in-row">
              {modeDisplayLabel}: running matched-cell hypothesis tests...
            </div>
          )}

          <div className="border border-[#E4E2DC] rounded-[6px] divide-y divide-[#E4E2DC]">
            {hypothesesList.length === 0 && nonTestableSteps.length === 0 && (
              <div className="p-4 text-[12px] text-[#8A8F98]">
                No testable hypotheses recorded for this trace.
              </div>
            )}

            {hypothesesList.map((h) => {
              const isExpanded = expandedHypothesis === h.id;
              const isSup = h.status === "supported";
              return (
                <div
                  key={h.id}
                  onClick={() => setExpandedHypothesis(isExpanded ? null : h.id)}
                  className={`p-3.5 sm:px-4 cursor-pointer transition-colors ${
                    isExpanded ? "bg-[#FAF9F6]" : "hover:bg-[#FAF9F6]/70"
                  }`}
                >
                  <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-2">
                    <div className="flex items-start gap-2.5 min-w-0">
                      <span className={`text-[13px] leading-none mt-1 ${isSup ? "text-[#B54708]" : "text-[#5B6068]"}`}>
                        {isSup ? "●" : "○"}
                      </span>
                      <div className="space-y-0.5 min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[14px] font-medium text-[#16181D]">{h.name}</span>
                          <span
                            className={`text-[11px] font-mono px-1.5 py-0.5 rounded-[3px] border ${
                              isSup
                                ? "bg-[#FFFBEB] border-[#F5D08A] text-[#B54708]"
                                : "bg-[#F7F6F3] border-[#E4E2DC] text-[#5B6068]"
                            }`}
                          >
                            {isSup ? "Supported" : "Rejected"}
                          </span>
                          {h.isMarginalBalance && (
                            <span className="text-[11px] font-mono px-1.5 py-0.5 rounded-[3px] bg-[#FDF0C8]/70 text-[#B54708] border border-[#F5D08A]">
                              Marginal balance{h.maxSmd !== null ? ` (max |SMD|=${h.maxSmd.toFixed(3)})` : ""}
                            </span>
                          )}
                        </div>
                        <div className="text-[12px] text-[#5B6068]">{h.evidenceNote}</div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 xl:shrink-0 font-mono tabular-nums text-[12px] xl:text-right pl-6 xl:pl-0">
                      <span className={`text-[13px] font-semibold ${isSup ? "text-[#B54708]" : "text-[#5B6068]"}`}>
                        {h.contrastStr}
                      </span>
                      <span className="text-[#5B6068]">{h.pVal}</span>
                      <span className="text-[#8A8F98]">{h.areas}</span>
                    </div>
                  </div>

                  {isExpanded && (
                    <div className="mt-3 ml-6 pt-2.5 text-[12px] text-[#5B6068] leading-relaxed border-t border-[#E4E2DC] space-y-1">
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
              <div
                key={`nt-${nt.feature}-${idx}`}
                className="p-3.5 sm:px-4 bg-[#FAF9F6]/60 text-[12px] text-[#8A8F98] flex flex-col xl:flex-row xl:items-center justify-between gap-2"
              >
                <div className="flex items-start gap-2.5 min-w-0">
                  <span className="mt-0.5">◌</span>
                  <div className="min-w-0">
                    <span className="inline-block font-mono text-[11px] px-1.5 py-0.5 rounded-[3px] bg-[#F7F6F3] border border-[#E4E2DC] text-[#5B6068] mr-1.5">
                      Not testable
                    </span>
                    <strong className="font-medium text-[#5B6068]">
                      {featureMeta[nt.feature]?.targetName || nt.feature}:
                    </strong>{" "}
                    <span>{nt.reason || "Prerequisites for statistical comparison were not met."}</span>
                  </div>
                </div>
                <div className="flex flex-wrap items-baseline gap-4 xl:shrink-0 font-mono text-[12px] pl-6 xl:pl-0">
                  <span>{formatNullableTempDiff(null)}</span>
                  <span>{formatNullablePValue(null)}</span>
                </div>
              </div>
            ))}
          </div>

          <div className="text-[12px] text-[#5B6068] bg-[#FAF9F6] border border-[#E4E2DC] rounded-[6px] px-3.5 py-2.5">
            Note: Exploratory hypothesis tests across multiple grid cells and features evaluate matched observational temperature contrasts and do not establish causal intervention effects.
          </div>
        </section>
      )}

      {/* Section 5 — Candidate Interventions */}
      {cellTrace && (
        <section className="w-full bg-white border border-[#E4E2DC] rounded-[8px] p-5 sm:p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[14px] font-semibold text-[#16181D]">
              Candidate interventions (further validation required)
            </h3>
            {actionsList.length > 0 && (
              <span className="text-[12px] text-[#8A8F98]">Click a row to inspect physical basis</span>
            )}
          </div>

          {actionsList.length === 0 ? (
            <div className="text-[12px] text-[#8A8F98] py-1">
              No candidate interventions linked because no tested factor met statistical support criteria. Further validation required.
            </div>
          ) : (
            <div className="overflow-x-auto border border-[#E4E2DC] rounded-[6px]">
              <table className="w-full text-left border-collapse text-[12px] min-w-[560px]">
                <thead>
                  <tr className="border-b border-[#E4E2DC] bg-[#FAF9F6] text-[#8A8F98]">
                    <th className="py-2.5 px-3.5 font-medium w-[46%]">Candidate intervention</th>
                    <th className="py-2.5 px-3.5 font-medium w-[22%]">Targets</th>
                    <th className="py-2.5 px-3.5 font-medium w-[20%]">Observed contrast</th>
                    <th className="py-2.5 px-3.5 font-medium w-[12%] text-right">Confidence</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E4E2DC]">
                  {actionsList.map((act) => {
                    const isExpanded = expandedAction === act.id;
                    return (
                      <React.Fragment key={act.id}>
                        <tr
                          onClick={() => setExpandedAction(isExpanded ? null : act.id)}
                          className="cursor-pointer hover:bg-[#FAF9F6] transition-colors"
                        >
                          <td className="py-3 px-3.5 text-[#16181D] font-medium">{act.action}</td>
                          <td className="py-3 px-3.5 text-[#5B6068]">{act.target}</td>
                          <td className="py-3 px-3.5 font-mono tabular-nums font-medium text-[#B54708]">{act.effect}</td>
                          <td className="py-3 px-3.5 text-right text-[#16181D]">{act.confidence}</td>
                        </tr>
                        {isExpanded && (
                          <tr className="bg-[#FAF9F6]">
                            <td colSpan={4} className="px-3.5 py-2.5 text-[12px] text-[#5B6068] leading-relaxed border-t border-[#E4E2DC]">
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

          <div className="text-[12px] text-[#5B6068] bg-[#FAF9F6] border border-[#E4E2DC] rounded-[6px] px-3.5 py-2.5">
            Scientific disclaimer: Candidate interventions are not experimentally validated; observed study-area contrasts cannot be summed or treated as guaranteed cooling predictions.
          </div>
        </section>
      )}

      {/* Section 6 — Muse Wonder Review */}
      {cellTrace && (
        <section className="w-full bg-white border border-[#E4E2DC] rounded-[8px] p-5 sm:p-6 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[14px] font-semibold text-[#16181D]">
              Muse Wonder second-opinion check
            </h3>
            <span className="text-[11px] font-mono px-2.5 py-0.5 rounded-[4px] bg-[#FAF9F6] border border-[#E4E2DC] text-[#5B6068]">
              {criticModeLabel}
            </span>
          </div>

          {criticFallbackReason && (
            <div className="text-[11px] font-mono text-[#8A8F98]">
              Critic status note: {criticFallbackReason}
            </div>
          )}

          {criticMode === "skipped" ? (
            <div className="text-[12px] text-[#8A8F98]">
              Critic review skipped (not executed): no supported associations required evaluation for this cell.
            </div>
          ) : totalFindings === 0 ? (
            <div className="text-[12px] text-[#8A8F98]">
              {criticMode === "not_run"
                ? "Critic review not recorded for this precomputed cell (offline replay runs Muse Wonder on top-10 priority ranks only; switch to Run Agent to run live evaluation)."
                : "No critic evaluations recorded for this cell."}
            </div>
          ) : (
            <>
              <div className="text-[12px] text-[#5B6068]">
                {criticMode === "live_api"
                  ? `Model-generated check (Muse Wonder API) agreed with ${criticAgrees} of ${totalFindings} supported associations (automated second opinion, not external scientific validation).`
                  : `Emulator-generated check agreed with ${criticAgrees} of ${totalFindings} supported associations using local covariate-balance heuristics (offline emulator, not independent scientific peer review).`}
              </div>
              <div className="bg-[#FAF9F6] border border-[#E4E2DC] rounded-[6px] p-3.5 text-[12px] text-[#16181D]">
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

          <div className="text-[12px] text-[#8A8F98] pt-3 border-t border-[#E4E2DC]">
            Daytime land surface temperature (Landsat 8/9 C2 L2, ~10:30 am local) · 300 m Jaipur Bounding-Box Study Area grid · code-checked statistical receipts; matched observational associations, not proven causation.
          </div>
        </section>
      )}
    </div>
  );
};
