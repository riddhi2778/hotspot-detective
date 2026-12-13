/**
 * featureLabels.ts
 *
 * Domain-specific humanized labels, value formatters, and plain-English
 * civic explanations for the Jaipur Urban Heat Island diagnostic system.
 *
 * Strict Design System:
 * - Neutral dark slate palette (no color hues except amber for heat only).
 * - Status by shape and text (filled dot ●, hollow dot ○, dashed dot ◌).
 * - Typography: strict 12px, 14px, 20px, 28px.
 * - 8px spacing grid, 1px borders, no glows.
 */

export interface FeatureInfo {
  label: string;
  category: "actionable" | "geographic_control";
  formatValue: (raw: number) => string;
  hypothesisLabel: (direction: string) => string;
}

export const FEATURE_MAP: Record<string, FeatureInfo> = {
  built_frac: {
    label: "Concrete & Built-up Density",
    category: "actionable",
    formatValue: (v) => `${(v * 100).toFixed(1)}%`,
    hypothesisLabel: (dir) =>
      dir === "higher"
        ? "Impervious concrete & building density is too high"
        : "Built-up surface area reduction",
  },

  tree_frac: {
    label: "Tree Canopy Cover",
    category: "actionable",
    formatValue: (v) => `${(v * 100).toFixed(1)}%`,
    hypothesisLabel: (dir) =>
      dir === "lower"
        ? "Tree canopy cover is deficient (insufficient shade)"
        : "Tree canopy density expansion",
  },

  bare_frac: {
    label: "Exposed Bare & Paved Ground",
    category: "actionable",
    formatValue: (v) => `${(v * 100).toFixed(1)}%`,
    hypothesisLabel: (dir) =>
      dir === "higher"
        ? "Exposed bare soil fraction is excessive"
        : "Permeable ground cover restoration",
  },

  grass_frac: {
    label: "Urban Green Lawn & Turf Cover",
    category: "actionable",
    formatValue: (v) => `${(v * 100).toFixed(1)}%`,
    hypothesisLabel: (dir) =>
      dir === "lower"
        ? "Turf and vegetated ground cover is deficient"
        : "Vegetated verge and lawn expansion",
  },

  water_frac: {
    label: "Surface Water Bodies",
    category: "actionable",
    formatValue: (v) => `${(v * 100).toFixed(1)}%`,
    hypothesisLabel: (dir) =>
      dir === "lower"
        ? "Surface water presence is absent"
        : "Water retention and surface water restoration",
  },

  ndvi: {
    label: "Vegetation Health Index (NDVI)",
    category: "actionable",
    formatValue: (v) => v.toFixed(2),
    hypothesisLabel: (dir) =>
      dir === "lower"
        ? "Living plant biomass (NDVI) is deficient"
        : "Vegetative biomass density expansion",
  },

  elev_m: {
    label: "Terrain Elevation",
    category: "geographic_control",
    formatValue: (v) => `${Math.round(v)} m above sea level`,
    hypothesisLabel: (_dir) => "Terrain elevation (Geographic Control)",
  },

  dist_water_m: {
    label: "Distance to Nearest Water Body",
    category: "geographic_control",
    formatValue: (v) => {
      if (v >= 1000) return `${(v / 1000).toFixed(1)} km`;
      return `${Math.round(v)} m`;
    },
    hypothesisLabel: (_dir) => "Distance to water body (Geographic Control)",
  },
};

/**
 * Neutral description of the feature hypothesis tested (without claiming agent test order unless recorded).
 */
export function getWhyTestNext(feature: string, direction?: string, stepNum?: number): string {
  const stepPrefix = typeof stepNum === "number" ? `Step ${stepNum}: ` : "";
  const dirLabel = direction === "lower" ? "lower" : direction === "higher" ? "higher" : "contrasting";
  switch (feature) {
    case "tree_frac":
      return `${stepPrefix}Tested observational association between ${dirLabel} tree canopy cover and surface temperature.`;
    case "built_frac":
      return `${stepPrefix}Tested observational association between ${dirLabel} built-up surface fraction and surface temperature.`;
    case "ndvi":
      return `${stepPrefix}Tested observational association between ${dirLabel} NDVI vegetation index and surface temperature.`;
    case "bare_frac":
      return `${stepPrefix}Tested observational association between ${dirLabel} bare/sparse ground fraction and surface temperature.`;
    case "grass_frac":
      return `${stepPrefix}Tested observational association between ${dirLabel} grassland cover and surface temperature.`;
    case "water_frac":
      return `${stepPrefix}Tested observational association between ${dirLabel} surface water fraction and surface temperature.`;
    default:
      return `${stepPrefix}Tested matched study-area association for ${feature} (${dirLabel}).`;
  }
}

/**
 * One-sentence observational summary for a cell work card (handles missing excess safely).
 */
export function getOneSentenceVerdict(
  cellId: number,
  excessHeatC: number | null | undefined,
  supportedCauses: Array<{ feature: string; effect_c?: number }>,
  neighborhoodName?: string
): string {
  const name = neighborhoodName || `Cell #${cellId}`;
  const hasExcess = typeof excessHeatC === "number" && Number.isFinite(excessHeatC);
  const excessPhrase = hasExcess
    ? `Observed excess heat (${excessHeatC >= 0 ? "+" : ""}${excessHeatC.toFixed(2)}°C vs. study-area median)`
    : "Observed temperature anomaly (excess figure unavailable)";

  const validCauses = (supportedCauses || []).filter(
    (c) => c.feature !== "elev_m" && c.feature !== "dist_water_m"
  );

  if (validCauses.length === 0) {
    return `${excessPhrase} in ${name} has no single surface factor meeting statistical support and balance thresholds in matched comparisons (further investigation required).`;
  }

  const causeDescriptions = validCauses.map((c) => {
    switch (c.feature) {
      case "tree_frac":
        return "lower tree canopy cover";
      case "built_frac":
        return "built-up surface fraction contrasts";
      case "ndvi":
        return "lower vegetation index (NDVI)";
      case "bare_frac":
        return "exposed bare ground cover";
      case "grass_frac":
        return "grassland cover contrasts";
      default:
        return c.feature;
    }
  });

  const causeString =
    causeDescriptions.length === 1
      ? causeDescriptions[0]
      : causeDescriptions.slice(0, -1).join(", ") + " and " + causeDescriptions[causeDescriptions.length - 1];

  return `${excessPhrase} in ${name} shows a supported observational association with ${causeString} in matched study-area comparisons (not causal proof; further validation required).`;
}

/**
 * Plain-English explanation generator for twin hypothesis tests
 */
export function humanReadableReason(
  feature: string,
  _direction: string,
  status: "supported" | "rejected" | "not_testable" | string,
  effect_c: number | null | undefined,
  p_value: number | null | undefined,
  n_twins: number | null | undefined,
  rawReason?: string
): string {
  const fi = FEATURE_MAP[feature];
  const label = fi?.label || feature;

  // Case 1: Exogenous control or not_testable
  if (feature === "elev_m" || feature === "dist_water_m") {
    return `Fixed Geographic Condition: ${label} is an exogenous topographic control, not an actionable municipal lever. Controlled for in baseline matching.`;
  }

  if (status === "not_testable" || effect_c == null || p_value == null || !Number.isFinite(effect_c) || !Number.isFinite(p_value)) {
    return rawReason || `Not testable: Prerequisite sample, balance, or spatial cluster requirements were not met for ${label.toLowerCase()}.`;
  }

  const twinsCount = n_twins ?? 0;

  // Case 3: Supported by statistical twin matching
  if (status === "supported") {
    return `Matched association across ${twinsCount} balanced areas in the study area: contrasting ${label.toLowerCase()} areas differed by ${effect_c >= 0 ? "+" : ""}${effect_c.toFixed(2)} °C (p = ${p_value.toFixed(4)} < 0.05). Observational association only, not causal proof.`;
  }

  // Case 4: Tested cleanly (balanced, sufficient twins & clusters) but failed support criteria
  const parts: string[] = [];
  if (effect_c < 1.0) {
    parts.push(
      `observed contrast (${effect_c >= 0 ? "+" : ""}${effect_c.toFixed(2)} °C) is below the 1.0 °C threshold`
    );
  }
  if (p_value >= 0.05) {
    parts.push(`permutation difference is not statistically significant (p = ${p_value.toFixed(4)} >= 0.05)`);
  }

  return rawReason || `Tested against ${twinsCount} matched study-area cells: ${parts.join("; ") || "failed statistical criteria"}.`;
}

export function humanFeatureLabel(feature: string): string {
  return FEATURE_MAP[feature]?.label || feature;
}
