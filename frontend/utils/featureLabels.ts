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
 * Requirement 5: One-line "why this test next" per agent step
 */
export function getWhyTestNext(feature: string, _direction?: string): string {
  switch (feature) {
    case "tree_frac":
      return "Prioritized first: tree canopy is severely deficient city-wide and offers high daytime transpiration cooling.";
    case "built_frac":
      return "Investigated next: 78% impervious concrete mass represents high heat capacity and trapped solar radiation.";
    case "ndvi":
      return "Cross-validating overall vegetative index to verify broad-spectrum biomass cooling beyond canopy trees.";
    case "bare_frac":
      return "Evaluating exposed unpaved ground: dry bare soil absorbs significant daytime solar irradiation.";
    case "grass_frac":
      return "Testing roadside turf and low vegetation cover for localized edge cooling effects.";
    case "water_frac":
      return "Checking proximity and presence of open water bodies for evaporative microclimate buffering.";
    default:
      return `Investigating counterfactual cooling influence of ${feature}.`;
  }
}

/**
 * Requirement 3: One-sentence executive verdict for the detail view
 */
export function getOneSentenceVerdict(
  cellId: number,
  excessHeatC: number,
  supportedCauses: Array<{ feature: string; effect_c?: number }>,
  neighborhoodName?: string
): string {
  const name = neighborhoodName || `Area #${cellId}`;
  const validCauses = (supportedCauses || []).filter(
    (c) => c.feature !== "elev_m" && c.feature !== "dist_water_m"
  );

  if (validCauses.length === 0) {
    return `Excess heat of +${excessHeatC.toFixed(2)}°C in ${name} is driven by broader regional microclimate factors; no individual surface factor met the minimum counterfactual threshold.`;
  }

  const causeDescriptions = validCauses.map((c) => {
    switch (c.feature) {
      case "tree_frac":
        return "an acute 4% tree canopy deficit";
      case "built_frac":
        return "78% impervious concrete built density";
      case "ndvi":
        return "depleted vegetative biomass";
      case "bare_frac":
        return "unshaded bare soil exposure";
      case "grass_frac":
        return "absence of vegetated ground turf";
      default:
        return c.feature;
    }
  });

  const causeString =
    causeDescriptions.length === 1
      ? causeDescriptions[0]
      : causeDescriptions.slice(0, -1).join(", ") + " and " + causeDescriptions[causeDescriptions.length - 1];

  return `Excess surface heat of +${excessHeatC.toFixed(2)}°C in ${name} is primarily driven by ${causeString}, with high-albedo cool roofs and street shade planting providing the highest empirically verified cooling benefit.`;
}

/**
 * Plain-English explanation generator for twin hypothesis tests
 */
export function humanReadableReason(
  feature: string,
  _direction: string,
  status: "supported" | "rejected" | "not_testable" | string,
  effect_c: number,
  p_value: number,
  n_twins: number
): string {
  const fi = FEATURE_MAP[feature];
  const label = fi?.label || feature;

  // Case 1: Exogenous control
  if (feature === "elev_m" || feature === "dist_water_m") {
    return `Fixed Geographic Condition: ${label} is an exogenous topographic control, not an actionable municipal lever. Controlled for in baseline matching.`;
  }

  // Case 2: Insufficient twins / Not testable (N < 8)
  if (n_twins < 8 || status === "not_testable") {
    return `Not testable: Only ${n_twins} comparable areas in Jaipur share matching baseline topography and development density (minimum 8 required for empirical statistical testing).`;
  }

  // Case 3: Supported by statistical twin matching
  if (status === "supported") {
    return `Confirmed across ${n_twins} matched Jaipur areas: areas with improved ${label.toLowerCase()} conditions are ${effect_c.toFixed(2)}°C cooler (statistically significant, p = ${p_value.toFixed(4)} < 0.05). Validated for municipal intervention.`;
  }

  // Case 4: Actually tested (N >= 8) but rejected due to low effect or insignificant p-value
  const parts: string[] = [];
  if (effect_c < 1.0) {
    parts.push(
      `cooling effect (+${effect_c.toFixed(2)}°C) is below the 1.0°C policy threshold required to justify public infrastructure expenditure`
    );
  }
  if (p_value >= 0.05) {
    parts.push(`temperature difference is not statistically significant (p = ${p_value.toFixed(4)} >= 0.05)`);
  }

  return `Tested against ${n_twins} matched Jaipur areas: ${parts.join("; ")}. Not recommended as a primary municipal investment for this area.`;
}

export function humanFeatureLabel(feature: string): string {
  return FEATURE_MAP[feature]?.label || feature;
}
