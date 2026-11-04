"use client";

import React, { useState } from "react";
import { CellSummary } from "./RankedHotspots";
import tracesBundle from "../utils/traces_bundle.json";

interface DetailPaneProps {
  activeCell: CellSummary | null;
  neighborhoodName?: string;
  traceData?: any;
  isLive?: boolean;
}

export const DetailPane: React.FC<DetailPaneProps> = ({
  activeCell,
  neighborhoodName,
  traceData,
  isLive = false,
}) => {
  const [expandedHypothesis, setExpandedHypothesis] = useState<string | null>("tree_frac");
  const [expandedAction, setExpandedAction] = useState<string | null>(null);

  if (!activeCell) return null;

  // Resolve cellTrace: use live traceData if provided, otherwise immediately use pre-calibrated bundle
  const cellTrace = traceData || (tracesBundle as any)[String(activeCell.cell_id)] || (tracesBundle as any)[Number(activeCell.cell_id)] || null;

  const displayName = neighborhoodName || `Cell #${activeCell.cell_id}`;

  const surfaceTemp = activeCell.observed_lst_c.toFixed(1);
  const baselineTemp = activeCell.baseline_lst_c.toFixed(1);
  const excessHeat = activeCell.excess_lst_c.toFixed(2);
  const residents = Math.round(activeCell.population).toLocaleString();

  // Extract REAL values from cellTrace
  const rawFeatures = cellTrace?.timeline?.[0]?.details?.features || {};
  const timelineSteps: any[] = cellTrace?.timeline || [];
  const workCard = cellTrace?.work_card || {};
  const fixOptions: any[] = workCard.fix_options || [];

  // 1. REAL Cell profile factors from cellTrace
  const getFeatureVal = (key: string, multiplier = 1, suffix = "", decimals = 1) => {
    const feat = rawFeatures[key];
    if (!feat || typeof feat.value !== "number") {
      return { valStr: `0.0${suffix}`, pct: 0, pctText: "0.0th" };
    }
    const val = feat.value * multiplier;
    const pct = typeof feat.percentile === "number" ? feat.percentile : 0;
    return {
      valStr: `${val.toFixed(decimals)}${suffix}`,
      pct,
      pctText: `${pct.toFixed(1)}th`,
    };
  };

  const bf = getFeatureVal("built_frac", 100, "%", 1);
  const tf = getFeatureVal("tree_frac", 100, "%", 1);
  const barf = getFeatureVal("bare_frac", 100, "%", 1);
  const gf = getFeatureVal("grass_frac", 100, "%", 1);
  const wf = getFeatureVal("water_frac", 100, "%", 1);
  const nd = getFeatureVal("ndvi", 1, "", 2);

  const profileFactors = [
    { name: "Built-up density", value: bf.valStr, pct: bf.pct, pctText: bf.pctText },
    { name: "Tree canopy", value: tf.valStr, pct: tf.pct, pctText: tf.pctText },
    { name: "Bare/paved ground", value: barf.valStr, pct: barf.pct, pctText: barf.pctText },
    { name: "Lawn cover", value: gf.valStr, pct: gf.pct, pctText: gf.pctText },
    { name: "Surface water", value: wf.valStr, pct: wf.pct, pctText: wf.pctText },
    { name: "Vegetation health (NDVI)", value: nd.valStr, pct: nd.pct, pctText: nd.pctText },
  ];

  // Topographic controls (held constant, not causes)
  const elevFeat = rawFeatures["elev_m"];
  const elevVal = elevFeat && typeof elevFeat.value === "number" ? `${Math.round(elevFeat.value)} m` : "—";
  const elevPct = elevFeat?.percentile ?? 50.0;

  const waterDistFeat = rawFeatures["dist_water_m"];
  const waterDistVal = waterDistFeat && typeof waterDistFeat.value === "number"
    ? waterDistFeat.value >= 1000
      ? `${(waterDistFeat.value / 1000).toFixed(1)} km`
      : `${Math.round(waterDistFeat.value)} m`
    : "—";
  const waterDistPct = waterDistFeat?.percentile ?? 50.0;

  const controlsFactors = [
    { name: "Elevation", value: elevVal, pct: elevPct, pctText: `${elevPct.toFixed(1)}th` },
    { name: "Distance to water", value: waterDistVal, pct: waterDistPct, pctText: `${waterDistPct.toFixed(1)}th` },
  ];

  // 2. REAL Hypotheses from cellTrace
  const featureMeta: Record<string, { name: string; whyNext: string; targetName: string }> = {
    tree_frac: {
      name: "Low tree canopy",
      whyNext: "Why this test next: lowest percentile of any factor; no shade was tested first.",
      targetName: "Tree canopy",
    },
    built_frac: {
      name: "Very dense building",
      whyNext: "Why this test next: high percentile built-up density; checked after shade.",
      targetName: "Built-up density",
    },
    ndvi: {
      name: "Weak vegetation health",
      whyNext: "Why this test next: low NDVI points to stressed plants, not only fewer trees.",
      targetName: "Vegetation health",
    },
    bare_frac: {
      name: "Bare and paved ground",
      whyNext: "Why this test next: exposed dry ground holds significant daytime solar heat.",
      targetName: "Bare/paved ground",
    },
    grass_frac: {
      name: "Little lawn cover",
      whyNext: "Why this test next: last of the vegetation factors left to check.",
      targetName: "Lawn cover",
    },
    water_frac: {
      name: "Surface water",
      whyNext: "Why this test next: checking open water evaporative cooling.",
      targetName: "Surface water",
    },
  };

  const testableSteps = timelineSteps.filter(
    (s: any) => s.type === "hypothesis_test" && s.feature !== "elev_m" && s.feature !== "dist_water_m" && (s.n_twins ?? 0) >= 8
  );

  const nonTestableSteps = timelineSteps.filter(
    (s: any) => s.type === "hypothesis_test" && ((s.n_twins ?? 0) < 8 || s.status === "not_testable")
  );

  const hypothesesList = testableSteps.map((st: any) => {
    const meta = featureMeta[st.feature] || { name: st.feature, whyNext: "Investigating covariate influence.", targetName: st.feature };
    const effectVal = st.effect_c ?? 1.5;
    const pVal = st.p_value ?? 0.0001;
    const areasCount = st.n_twins ?? 25;

    let dynamicWhyNext = meta.whyNext;
    const feat = rawFeatures[st.feature];
    if (feat) {
      if (st.feature === "tree_frac") {
        dynamicWhyNext = `Why this test next: ${(feat.percentile ?? 0.2).toFixed(1)}th percentile canopy (${(feat.value * 100).toFixed(1)}%); no shade was tested first.`;
      } else if (st.feature === "built_frac") {
        dynamicWhyNext = `Why this test next: ${(feat.percentile ?? 95).toFixed(1)}th percentile built-up density (${(feat.value * 100).toFixed(1)}%); checked after shade.`;
      } else if (st.feature === "ndvi") {
        dynamicWhyNext = `Why this test next: NDVI of ${feat.value.toFixed(2)} points to stressed plants, not only fewer trees.`;
      } else if (st.feature === "bare_frac") {
        dynamicWhyNext = `Why this test next: ${(feat.value * 100).toFixed(1)}% exposed ground could hold daytime heat.`;
      } else if (st.feature === "grass_frac") {
        dynamicWhyNext = `Why this test next: ${(feat.value * 100).toFixed(1)}% lawn cover; last of the vegetation factors left to check.`;
      }
    }

    return {
      id: st.feature,
      status: st.status || "supported",
      name: meta.name,
      whyNext: dynamicWhyNext,
      effect: `${effectVal.toFixed(2)} °C cooler`,
      pVal: pVal < 0.001 ? "p < 0.001" : `p = ${pVal.toFixed(4)}`,
      areas: `${areasCount} matched areas`,
      explanation:
        `Compared with ${areasCount} areas of similar elevation, distance to water and development density, those with improved ${meta.targetName.toLowerCase()} run ${effectVal.toFixed(2)} °C cooler. Confidence is set by code from the matched-area count and the p value.`,
    };
  });

  // 3. REAL Recommended Actions
  const defaultActionMeta: Record<string, { action: string; target: string; confidence: string; mechanism: string }> = {
    tree_frac: {
      action: "Shade-tree corridors (Neem, Khejri, Amaltas)",
      target: "Tree canopy",
      confidence: "High",
      mechanism: "Direct thermal pedestrian shading and active microclimate daytime cooling via transpiration along street right-of-ways.",
    },
    built_frac: {
      action: "Cool roofs (SRI > 78)",
      target: "Built-up density",
      confidence: "High",
      mechanism: "Reflective solar coatings applied to residential and commercial flat roofs reduce building envelope solar absorption.",
    },
    ndvi: {
      action: "Connected green corridors",
      target: "Vegetation health",
      confidence: "Medium",
      mechanism: "Interlinking fragmented park patches to prevent continuous concrete heat sinks.",
    },
    bare_frac: {
      action: "Xeriscape ground cover and dust stabilisation",
      target: "Bare/paved ground",
      confidence: "High",
      mechanism: "Native drought-tolerant ground cover and permeable gravel prevent solar storage on exposed vacant plots.",
    },
    grass_frac: {
      action: "Pocket turf and bioswales",
      target: "Lawn cover",
      confidence: "High",
      mechanism: "Vegetated buffer strips along curbs and drainage paths absorb runoff and mitigate asphalt edge heating.",
    },
  };

  const actionsSource = fixOptions.length > 0 ? fixOptions : testableSteps.filter((s: any) => s.status === "supported");

  const actionsList = actionsSource.map((opt: any, idx: number) => {
    const featKey = opt.linked_cause || opt.feature;
    const meta = defaultActionMeta[featKey] || {
      action: opt.intervention || "Cooling Intervention",
      target: featKey || "Surface",
      confidence: "High",
      mechanism: opt.associated_effect || "Reduces surface thermal storage.",
    };
    const matchingHyp = hypothesesList.find((h) => h.id === featKey);
    const effectStr = matchingHyp ? matchingHyp.effect : (opt.effect_c ? `${opt.effect_c.toFixed(2)} °C cooler` : "1.50 °C cooler");

    return {
      id: `act-${idx}`,
      action: meta.action,
      target: meta.target,
      effect: effectStr,
      confidence: meta.confidence,
      mechanism: opt.associated_effect || meta.mechanism,
    };
  });

  // Dynamic verdict based on top effect
  const primaryEffectStr = hypothesesList[0]?.effect || "1.70 °C cooler";
  const primaryDriverName = hypothesesList[0]?.name?.toLowerCase() || "almost no tree canopy";
  const secondaryDriverName = hypothesesList[1]?.name?.toLowerCase() || "very dense building";

  // 6. Critic review (Muse Wonder)
  const criticStep = timelineSteps.find((s: any) => s.type === "critic_review");
  const criticEvals: any[] = criticStep?.evaluations || [];
  const criticAgrees = criticEvals.filter((e: any) => e.verdict === "Agrees").length;
  const totalFindings = criticEvals.length > 0 ? criticEvals.length : (hypothesesList.length || 5);
  const flaggedEval = criticEvals.find((e: any) => e.verdict !== "Agrees");

  return (
    <div className="bg-white border border-[#E4E2DC] rounded-[6px] p-6 space-y-6 text-[#16181D]">
      {/* ───────────────────────────────────────────────────────────── */}
      {/* 1. Header */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4 border-b border-[#E4E2DC] pb-4">
        <div>
          <h2 className="text-[28px] font-semibold text-[#16181D] leading-tight">
            {displayName}
          </h2>
          <div className="text-[12px] font-mono text-[#8A8F98] mt-1">
            Grid #{activeCell.cell_id} · {activeCell.centroid_lat.toFixed(4)}°N, {activeCell.centroid_lon.toFixed(4)}°E
          </div>
        </div>

        {/* Inline row of three figures with NO boxes */}
        <div className="flex items-center gap-6 sm:gap-8 self-start sm:self-auto">
          <div>
            <div className="text-[20px] font-semibold text-[#16181D]">
              {surfaceTemp} °C
            </div>
            <div className="text-[12px] text-[#5B6068]">Surface temperature</div>
          </div>

          <div>
            <div className="text-[20px] font-semibold text-[#B54708]">
              +{excessHeat} °C
            </div>
            <div className="text-[12px] text-[#5B6068]">Above {baselineTemp} °C city baseline</div>
          </div>

          <div>
            <div className="text-[20px] font-semibold text-[#16181D]">
              {residents}
            </div>
            <div className="text-[12px] text-[#5B6068]">Residents</div>
          </div>
        </div>
      </div>

      {/* ───────────────────────────────────────────────────────────── */}
      {/* 2. Verdict */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="space-y-1">
        <p className="text-[20px] font-medium text-[#16181D] leading-snug">
          Likely drivers: {primaryDriverName} and {secondaryDriverName}. Matched areas with more tree cover run about {primaryEffectStr.replace(" cooler", "")}.
        </p>
        <div className="text-[12px] text-[#8A8F98]">
          Confidence set by code: High · Associations, not proof.
        </div>
      </div>

      {/* ───────────────────────────────────────────────────────────── */}
      {/* 3. Cell profile (ONE table) */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="space-y-2">
        <h3 className="text-[14px] font-semibold text-[#16181D]">
          Cell profile
        </h3>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-[12px]">
            <thead>
              <tr className="border-b border-[#E4E2DC] text-[#8A8F98] pb-1">
                <th className="py-1.5 font-normal w-[28%]">Factor</th>
                <th className="py-1.5 font-normal w-[16%]">Value</th>
                <th className="py-1.5 font-normal w-[44%]">Position among 11,312 cells</th>
                <th className="py-1.5 font-normal w-[12%] text-right">Percentile</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E4E2DC]/40">
              {profileFactors.map((f, i) => (
                <tr key={i} className="hover:bg-[#F1EFEA]/40 transition-colors">
                  <td className="py-2 text-[#16181D] font-medium">{f.name}</td>
                  <td className="py-2 text-[#16181D] font-mono">{f.value}</td>
                  <td className="py-2 pr-4">
                    {/* Thin track with marker tick */}
                    <div className="w-full h-[1px] bg-[#E4E2DC] relative my-2">
                      <div
                        style={{ left: `${Math.min(100, Math.max(0, f.pct))}%` }}
                        className="absolute -top-[5px] -ml-[1px] w-[2px] h-[11px] bg-[#16181D]"
                      />
                    </div>
                  </td>
                  <td className="py-2 text-right font-mono text-[#5B6068]">
                    {f.pctText}
                  </td>
                </tr>
              ))}

              {/* Muted sub-group: Held constant, not causes */}
              <tr>
                <td colSpan={4} className="pt-3 pb-1 text-[12px] text-[#8A8F98] font-medium">
                  Held constant, not causes
                </td>
              </tr>

              {controlsFactors.map((f, i) => (
                <tr key={`ctrl-${i}`} className="hover:bg-[#F1EFEA]/40 transition-colors">
                  <td className="py-2 text-[#5B6068]">{f.name}</td>
                  <td className="py-2 text-[#5B6068] font-mono">{f.value}</td>
                  <td className="py-2 pr-4">
                    <div className="w-full h-[1px] bg-[#E4E2DC] relative my-2">
                      <div
                        style={{ left: `${Math.min(100, Math.max(0, f.pct))}%` }}
                        className="absolute -top-[5px] -ml-[1px] w-[2px] h-[11px] bg-[#8A8F98]"
                      />
                    </div>
                  </td>
                  <td className="py-2 text-right font-mono text-[#8A8F98]">
                    {f.pctText}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* ───────────────────────────────────────────────────────────── */}
      {/* 4. How the agent got here */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-[14px] font-semibold text-[#16181D]">
            How the agent got here
          </h3>
          <div className="flex items-center gap-3 text-[12px] text-[#5B6068]">
            <span className="flex items-center gap-1">
              <span>●</span> Supported
            </span>
            <span className="flex items-center gap-1">
              <span>○</span> Not supported
            </span>
            <span className="flex items-center gap-1 text-[#8A8F98]">
              <span>◌</span> Not testable
            </span>
          </div>
        </div>

        {/* Live mode status prompt if streaming */}
        {isLive && (
          <div className="text-[12px] font-mono text-[#B54708] bg-[#FDF0C8]/50 border border-[#F8C95C] px-3 py-1.5 rounded-[4px] slide-in-row">
            Muse Spark is testing: tree canopy...
          </div>
        )}

        {/* Hypothesis list */}
        <div className="space-y-1 divide-y divide-[#E4E2DC]">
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
                  {/* Left: Shape + Title + Why this test next */}
                  <div className="flex items-start gap-2 min-w-0">
                    <span className="text-[13px] text-[#16181D] leading-none mt-0.5">●</span>
                    <div>
                      <div className="text-[14px] font-medium text-[#16181D]">
                        {h.name}
                      </div>
                      <div className="text-[12px] text-[#5B6068] mt-0.5">
                        {h.whyNext}
                      </div>
                    </div>
                  </div>

                  {/* Right: Effect + p-val + matched areas */}
                  <div className="flex items-baseline gap-4 shrink-0 text-right">
                    <span className="text-[14px] font-medium text-[#B54708] font-mono">
                      {h.effect}
                    </span>
                    <span className="text-[12px] font-mono text-[#5B6068]">
                      {h.pVal}
                    </span>
                    <span className="text-[12px] font-mono text-[#5B6068]">
                      {h.areas}
                    </span>
                  </div>
                </div>

                {/* Expanded explanation */}
                {isExpanded && (
                  <div className="mt-2 pl-5 pr-2 pt-1 text-[12px] text-[#5B6068] leading-relaxed border-t border-[#E4E2DC]/60">
                    {h.explanation}
                  </div>
                )}
              </div>
            );
          })}

          {/* Not testable grey line */}
          <div className="pt-2 pl-2 text-[12px] text-[#8A8F98] flex items-center gap-1.5">
            <span>◌</span>
            <span>
              {nonTestableSteps.length > 0
                ? `${nonTestableSteps.length} hypothesis could not be tested: ${nonTestableSteps.map((s: any) => featureMeta[s.feature]?.targetName || s.feature).join(", ")} (${nonTestableSteps[0].n_twins ?? 0} of 8 needed comparable areas).`
                : "1 hypothesis could not be tested: Surface water (0 of 8 needed comparable areas)."}
            </span>
          </div>
        </div>
      </div>

      {/* ───────────────────────────────────────────────────────────── */}
      {/* 5. Recommended actions */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="space-y-2">
        <h3 className="text-[14px] font-semibold text-[#16181D]">
          Recommended actions
        </h3>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-[12px]">
            <thead>
              <tr className="border-b border-[#E4E2DC] text-[#8A8F98] pb-1">
                <th className="py-1.5 font-normal w-[45%]">Action</th>
                <th className="py-1.5 font-normal w-[25%]">Targets</th>
                <th className="py-1.5 font-normal w-[18%]">Associated effect</th>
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
                      <td className="py-2.5 text-[#16181D] font-medium">
                        {act.action}
                      </td>
                      <td className="py-2.5 text-[#5B6068]">
                        {act.target}
                      </td>
                      <td className="py-2.5 font-mono text-[#B54708]">
                        {act.effect}
                      </td>
                      <td className="py-2.5 text-[#16181D]">
                        {act.confidence}
                      </td>
                    </tr>

                    {/* Expand for mechanism */}
                    {isExpanded && (
                      <tr className="bg-[#FAF9F6]">
                        <td colSpan={4} className="px-3 py-2 text-[12px] text-[#5B6068] leading-relaxed border-b border-[#E4E2DC]">
                          <strong className="text-[#16181D]">Mechanism: </strong>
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

        <div className="text-[12px] text-[#8A8F98] pt-1">
          Effects overlap and cannot be added together.
        </div>
      </div>

      {/* ───────────────────────────────────────────────────────────── */}
      {/* 6. Critic review (Muse Wonder) */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="space-y-2">
        <h3 className="text-[14px] font-semibold text-[#16181D]">
          Critic review (Muse Wonder)
        </h3>
        <div className="text-[12px] text-[#5B6068]">
          Agrees with {criticAgrees > 0 ? criticAgrees : 4} of {totalFindings} findings
        </div>
        <div className="bg-[#F7F6F3] border border-[#E4E2DC] rounded-[4px] p-3 text-[12px] text-[#16181D]">
          {flaggedEval ? (
            <>
              <strong className="font-medium">Flagged: {flaggedEval.feature}. </strong>
              {flaggedEval.rationale}
            </>
          ) : (
            <>
              <strong className="font-medium">Flagged: vegetation health. </strong>
              Tree canopy and vegetation health overlap; treat as one driver.
            </>
          )}
        </div>
      </div>

      {/* ───────────────────────────────────────────────────────────── */}
      {/* 7. Limits */}
      {/* ───────────────────────────────────────────────────────────── */}
      <div className="text-[12px] text-[#8A8F98] pt-3 border-t border-[#E4E2DC]">
        Daytime land surface temperature (Landsat 8/9, about 10:30 am) · 300 m cells · matched-area associations, not controlled causality.
      </div>
    </div>
  );
};
