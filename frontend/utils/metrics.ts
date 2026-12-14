export type MapLayer = "heat" | "people" | "tree";

// Tuple from GET /cells/grid: [cell_id, lon, lat, excess_over_median_c, pop, tree_frac]
export type GridCellTuple = [
  number,
  number,
  number,
  number | null,
  number | null,
  number | null
];

export interface CellLike {
  cell_id: number;
  centroid_lat: number;
  centroid_lon: number;
  observed_lst_c: number | null;
  baseline_lst_c: number | null;
  residual_excess_lst_c?: number | null;
  city_median_lst_c?: number | null;
  excess_over_median_c?: number | null;
  excess_lst_c?: number | null;
  population: number | null;
  tree_frac?: number | null;
  priority_score?: number;
  priority_rank: number;
}

export const DEFAULT_BBOX_WGS84: [number, number, number, number] = [
  75.65, 26.75, 75.95, 27.05,
];

export const DEFAULT_CITY_FOCUS_WGS84: [number, number, number, number] = [
  75.65, 26.855, 75.954, 27.01,
];

export function isFiniteNumber(val: unknown): val is number {
  return typeof val === "number" && Number.isFinite(val);
}

/** Ridge model residual: observed_lst_c - baseline_lst_c */
export function computeModelResidual(
  observedLstC: number | null | undefined,
  baselineLstC: number | null | undefined
): number | null {
  if (!isFiniteNumber(observedLstC) || !isFiniteNumber(baselineLstC)) {
    return null;
  }
  return Number((observedLstC - baselineLstC).toFixed(2));
}

/** Study-area median excess: observed_lst_c - city_median_lst_c */
export function computeMedianExcess(
  observedLstC: number | null | undefined,
  cityMedianLstC: number | null | undefined
): number | null {
  if (!isFiniteNumber(observedLstC) || !isFiniteNumber(cityMedianLstC)) {
    return null;
  }
  return Number((observedLstC - cityMedianLstC).toFixed(2));
}

/** Strictly map each layer to its true underlying variable without silent substitutions. */
export function getLayerMetricValue(
  cell: Pick<CellLike, "excess_over_median_c" | "excess_lst_c" | "population" | "tree_frac">,
  layer: MapLayer
): number | null {
  if (layer === "heat") {
    const val = cell.excess_over_median_c ?? cell.excess_lst_c;
    return isFiniteNumber(val) ? val : null;
  }
  if (layer === "people") {
    return isFiniteNumber(cell.population) ? cell.population : null;
  }
  return isFiniteNumber(cell.tree_frac) ? cell.tree_frac : null;
}

export const LAYER_RAMPS: Record<
  MapLayer,
  { colors: string[]; ticks: string[]; lowLabel: string; highLabel: string; legendTitle: string }
> = {
  heat: {
    colors: [
      "#DDE6EE",
      "#F5E9C8",
      "#F6DC9D",
      "#F8C95C",
      "#F3A83E",
      "#EE8F2A",
      "#DA6D20",
      "#C4521A",
      "#7A2410",
    ],
    ticks: ["< 0 °C", "+0.5", "+1.6", "+2.8", ">= +3.8 °C"],
    lowLabel: "< 0 °C (cooler)",
    highLabel: ">= +3.8 °C vs median",
    legendTitle: "Study-area median excess (°C), 300 m grid",
  },
  people: {
    colors: ["#EFECE4", "#DCE3EC", "#B6C5D8", "#8399B8", "#536B8B", "#2E415B", "#0F172A"],
    ticks: ["< 100", "250", "700", "1,000", ">= 1,300"],
    lowLabel: "< 100 est. pop.",
    highLabel: ">= 1,300 / cell",
    legendTitle: "Estimated population (WorldPop 2020) per 300 m cell",
  },
  tree: {
    colors: ["#EFECE4", "#DCEBD1", "#B8DBA2", "#88C279", "#56A15B", "#327E43", "#1B5E2D"],
    ticks: ["< 2%", "5%", "16%", "24%", ">= 35%"],
    lowLabel: "< 2% canopy",
    highLabel: ">= 35% canopy",
    legendTitle: "Tree canopy cover (%, WorldCover 2021), 300 m grid",
  },
};

export function getLayerColor(layer: MapLayer, val: number | null | undefined): string {
  if (!isFiniteNumber(val)) return "#D4D4D8";
  if (layer === "heat") {
    if (val < 0.0) return LAYER_RAMPS.heat.colors[0];
    if (val < 0.5) return LAYER_RAMPS.heat.colors[1];
    if (val < 1.0) return LAYER_RAMPS.heat.colors[2];
    if (val < 1.6) return LAYER_RAMPS.heat.colors[3];
    if (val < 2.2) return LAYER_RAMPS.heat.colors[4];
    if (val < 2.8) return LAYER_RAMPS.heat.colors[5];
    if (val < 3.4) return LAYER_RAMPS.heat.colors[6];
    if (val < 3.8) return LAYER_RAMPS.heat.colors[7];
    return LAYER_RAMPS.heat.colors[8];
  }
  if (layer === "people") {
    if (val < 100) return LAYER_RAMPS.people.colors[0];
    if (val < 250) return LAYER_RAMPS.people.colors[1];
    if (val < 450) return LAYER_RAMPS.people.colors[2];
    if (val < 700) return LAYER_RAMPS.people.colors[3];
    if (val < 1000) return LAYER_RAMPS.people.colors[4];
    if (val < 1300) return LAYER_RAMPS.people.colors[5];
    return LAYER_RAMPS.people.colors[6];
  }
  if (val < 0.02) return LAYER_RAMPS.tree.colors[0];
  if (val < 0.05) return LAYER_RAMPS.tree.colors[1];
  if (val < 0.10) return LAYER_RAMPS.tree.colors[2];
  if (val < 0.16) return LAYER_RAMPS.tree.colors[3];
  if (val < 0.24) return LAYER_RAMPS.tree.colors[4];
  if (val < 0.35) return LAYER_RAMPS.tree.colors[5];
  return LAYER_RAMPS.tree.colors[6];
}

export function formatLayerTooltip(
  name: string,
  cell: Pick<CellLike, "excess_over_median_c" | "excess_lst_c" | "observed_lst_c" | "population" | "tree_frac">,
  layer: MapLayer
): string {
  if (layer === "heat") {
    const val = getLayerMetricValue(cell, "heat");
    const obsStr = isFiniteNumber(cell.observed_lst_c) ? ` · Obs ${cell.observed_lst_c.toFixed(1)} °C` : "";
    if (val === null) return `${name}: Median excess unavailable${obsStr}`;
    return `${name}: ${val >= 0 ? "+" : ""}${val.toFixed(2)} °C vs study-area median${obsStr}`;
  }
  if (layer === "people") {
    const val = getLayerMetricValue(cell, "people");
    return val === null
      ? `${name}: Estimated population (WorldPop 2020) unavailable`
      : `${name}: ${Math.round(val).toLocaleString()} estimated population (WorldPop 2020)`;
  }
  const val = getLayerMetricValue(cell, "tree");
  return val === null
    ? `${name}: Tree canopy unavailable`
    : `${name}: ${(val * 100).toFixed(1)}% tree canopy (WorldCover 2021)`;
}

export interface LocalityDisplay {
  primaryLabel: string;
  secondaryLabel: string;
  isBoundaryVerified: boolean;
  isApproximate: boolean;
  hasLocality: boolean;
  badgeText: string;
  sourceMetaLabel: string | null;
}

export function formatCellLocalityDisplay(
  cell: {
    cell_id: number;
    locality_name?: string | null;
    locality_status?: string | null;
    locality_source?: string | null;
    locality_match_type?: string | null;
    locality_confidence?: string | null;
  }
): LocalityDisplay {
  const rawName = (cell.locality_name || "").trim();
  const status = cell.locality_status || (rawName ? "provider_reported" : "unresolved");
  if (!rawName || status === "unresolved") {
    return {
      primaryLabel: `Cell #${cell.cell_id}`,
      secondaryLabel: "Locality unavailable",
      isBoundaryVerified: false,
      isApproximate: false,
      hasLocality: false,
      badgeText: "Locality unavailable",
      sourceMetaLabel: null,
    };
  }
  const isBoundaryVerified =
    status === "boundary_verified" && cell.locality_match_type === "boundary_polygon";
  const isApprox = status === "approximate" || cell.locality_confidence === "low";
  const primaryLabel = isApprox ? `${rawName} (approx.)` : rawName;
  const badgeText = isBoundaryVerified
    ? `Boundary-confirmed locality (${cell.locality_confidence || "high"})`
    : isApprox
    ? `Approximate area (${cell.locality_confidence || "low"})`
    : `Provider-reported locality (${cell.locality_confidence || "medium"})`;
  const sourceParts = [
    cell.locality_source,
    cell.locality_confidence ? `${cell.locality_confidence} confidence` : null,
  ].filter(Boolean);
  return {
    primaryLabel,
    secondaryLabel: `Cell #${cell.cell_id}`,
    isBoundaryVerified,
    isApproximate: isApprox,
    hasLocality: true,
    badgeText,
    sourceMetaLabel: sourceParts.length > 0 ? sourceParts.join(" · ") : null,
  };
}

export function formatFeatureStat(
  feat: { value?: number | null; percentile?: number | null; contribution_c?: number | null } | undefined,
  multiplier = 1,
  suffix = "",
  decimals = 1
): { valStr: string; hasData: boolean; pct: number | null; pctText: string } {
  if (!feat || !isFiniteNumber(feat.value)) {
    return { valStr: "Data unavailable", hasData: false, pct: null, pctText: "—" };
  }
  const val = feat.value * multiplier;
  const pct = isFiniteNumber(feat.percentile) ? feat.percentile : null;
  return {
    valStr: `${val.toFixed(decimals)}${suffix}`,
    hasData: true,
    pct,
    pctText: pct !== null ? `${pct.toFixed(1)}th` : "—",
  };
}

export function sortHotspots<T extends CellLike>(
  cells: T[],
  rankingMode: "people" | "heat"
): T[] {
  return [...cells].sort((a, b) => {
    if (rankingMode === "people") {
      const exA = getLayerMetricValue(a, "heat");
      const exB = getLayerMetricValue(b, "heat");
      const scoreA = isFiniteNumber(a.priority_score)
        ? a.priority_score
        : exA !== null && isFiniteNumber(a.population)
        ? Math.max(0, exA) * a.population
        : -Infinity;
      const scoreB = isFiniteNumber(b.priority_score)
        ? b.priority_score
        : exB !== null && isFiniteNumber(b.population)
        ? Math.max(0, exB) * b.population
        : -Infinity;
      if (scoreB !== scoreA) return scoreB - scoreA;
      return a.priority_rank - b.priority_rank;
    }
    const heatA = getLayerMetricValue(a, "heat") ?? -Infinity;
    const heatB = getLayerMetricValue(b, "heat") ?? -Infinity;
    if (heatB !== heatA) return heatB - heatA;
    return a.priority_rank - b.priority_rank;
  });
}

export function isTraceValidForCell(
  trace: any,
  cellId: number | null,
  activeDatasetVersion?: string
): boolean {
  if (!trace || typeof trace !== "object" || cellId === null) return false;
  if (trace.cell_id !== cellId) return false;
  if (activeDatasetVersion && trace.dataset_version !== activeDatasetVersion) {
    return false;
  }
  return Boolean(trace.dataset_version);
}

export function partitionHypotheses(timelineSteps: any[], workCard: any) {
  const hypSteps = (timelineSteps || []).filter((s: any) => s.type === "hypothesis_test" || s.type === "hypothesis");
  const testable = hypSteps.filter(
    (s: any) => s.status === "supported" || s.status === "rejected"
  );
  const notTestable = hypSteps.filter((s: any) => s.status === "not_testable");

  const seenNotTestableFeatures = new Set(notTestable.map((s: any) => s.feature));
  for (const nt of workCard?.not_testable_hypotheses || []) {
    if (nt?.feature && !seenNotTestableFeatures.has(nt.feature)) {
      notTestable.push({
        type: "hypothesis_test",
        feature: nt.feature,
        status: "not_testable",
        effect_c: null,
        p_value: null,
        n_twins: null,
        reason: nt.reason,
        call_id: nt.cited_call_ids?.[0],
      });
      seenNotTestableFeatures.add(nt.feature);
    }
  }

  return { testable, notTestable };
}

export function formatNullableTempDiff(val: unknown): string {
  if (!isFiniteNumber(val)) return "—";
  return `${val >= 0 ? "+" : ""}${val.toFixed(2)} °C twin diff`;
}

export function formatNullablePValue(val: unknown): string {
  if (!isFiniteNumber(val)) return "—";
  return val < 0.001 ? "p < 0.001" : `p = ${val.toFixed(4)}`;
}

/** Require BOTH active datasetVersion and gridDatasetVersion to be non-empty and identical. */
export function isFullGridVersionValid(
  gridCellsCount: number,
  datasetVersion?: string | null,
  gridDatasetVersion?: string | null
): boolean {
  return (
    gridCellsCount > 0 &&
    Boolean(datasetVersion) &&
    Boolean(gridDatasetVersion) &&
    datasetVersion === gridDatasetVersion
  );
}

export function formatExecutionModeDisplay(
  mode?: string | null,
  isReplay = false,
  originMode?: string | null
): string {
  const mapSingle = (m?: string | null): string => {
    switch (m) {
      case "live_api":
        return "Live API";
      case "offline_emulator":
        return "Offline Emulator";
      case "simulated_fallback":
        return "Simulated Fallback";
      case "saved_replay":
        return "Saved Replay";
      case "skipped":
        return "Skipped";
      case "legacy_unverified":
        return "Legacy / Unverified";
      default:
        return m ? m : "Unknown";
    }
  };
  if (isReplay) {
    const resolvedOrigin = originMode || (mode && mode !== "saved_replay" ? mode : null);
    return resolvedOrigin
      ? `Saved Replay (origin: ${mapSingle(resolvedOrigin)})`
      : "Saved Replay (origin unrecorded)";
  }
  return mapSingle(mode);
}

export function formatTelemetryModeBadge(
  executionMode?: string | null,
  isLiveApi?: boolean
): string {
  if (executionMode === "live_api" && isLiveApi === true) return "Live API";
  if (executionMode === "offline_emulator") return "Offline Emulator";
  if (executionMode === "simulated_fallback") return "Simulated Fallback";
  if (executionMode === "saved_replay") return "Saved Replay";
  if (executionMode === "skipped") return "Skipped";
  return "Legacy / Unverified";
}

export function resolveWorkCardExcess(
  card:
    | {
        city_median_excess_heat?: unknown;
        excess_over_median_c?: unknown;
      }
    | null
    | undefined
): number | null {
  if (!card) return null;
  if (isFiniteNumber(card.city_median_excess_heat)) return card.city_median_excess_heat;
  if (isFiniteNumber(card.excess_over_median_c)) return card.excess_over_median_c;
  return null;
}

export function formatWorkCardExcess(val: number | null): string {
  if (!isFiniteNumber(val)) return "Data unavailable";
  return `${val >= 0 ? "+" : ""}${val.toFixed(2)}°C`;
}

export function resolveApiBaseUrl(
  envUrl?: string | null,
  winLocation?: { protocol?: string; hostname?: string; port?: string } | null
): string {
  const trimmed = typeof envUrl === "string" ? envUrl.trim() : "";
  if (trimmed) {
    return trimmed.replace(/\/+$/, "");
  }
  if (!winLocation) {
    return "";
  }
  if (winLocation.protocol === "file:") {
    return "http://127.0.0.1:8000";
  }
  const host = winLocation.hostname || "";
  if ((host === "localhost" || host === "127.0.0.1") && winLocation.port === "3000") {
    return `http://${host}:8000`;
  }
  return "";
}

export interface StreamValidationInput {
  cellId: number;
  expectedDatasetVersion?: string | null;
  completePayload: any;
  workCardPayload: any;
}

export function validateCompletedInvestigationStream(
  input: StreamValidationInput
): { valid: boolean; isVersionMismatch?: boolean; reason?: string } {
  const { cellId, expectedDatasetVersion, completePayload, workCardPayload } = input;
  if (!completePayload || typeof completePayload !== "object") {
    return {
      valid: false,
      reason: `Investigation stream for Grid #${cellId} ended before receiving a valid completion event.`,
    };
  }
  if (completePayload.status !== "investigation_complete") {
    return {
      valid: false,
      reason: `Investigation for Grid #${cellId} did not complete cleanly (status: ${String(
        completePayload.status || "incomplete"
      )}).`,
    };
  }
  if (completePayload.cell_id !== cellId) {
    return {
      valid: false,
      reason: `Completed event cell_id (${String(completePayload.cell_id)}) did not match requested Grid #${cellId}.`,
    };
  }
  const actualVer = completePayload.dataset_version;
  if (!actualVer || (expectedDatasetVersion && actualVer !== expectedDatasetVersion)) {
    return {
      valid: false,
      isVersionMismatch: true,
      reason: `Completed stream dataset_version (${String(actualVer)}) did not match active dataset (${String(
        expectedDatasetVersion
      )}).`,
    };
  }
  if (!workCardPayload || typeof workCardPayload !== "object") {
    return {
      valid: false,
      reason: `Investigation for Grid #${cellId} finished without a valid work card.`,
    };
  }
  if (workCardPayload.cell_id !== cellId) {
    return {
      valid: false,
      reason: `Work card cell_id (${String(workCardPayload.cell_id)}) did not match Grid #${cellId}.`,
    };
  }
  if (
    workCardPayload.evidence_validated !== true ||
    completePayload.evidence_validated === false
  ) {
    return {
      valid: false,
      reason: `Work card for Grid #${cellId} failed backend evidence validation.`,
    };
  }
  return { valid: true };
}

export function getDashboardModeLabel(params: {
  useLiveAgent: boolean;
  isStreaming: boolean;
  activeTrace: any;
  traceStatusState?: string;
}): string {
  const { useLiveAgent, isStreaming, activeTrace, traceStatusState } = params;
  if (!useLiveAgent) {
    if (!activeTrace) {
      return traceStatusState === "loading" ? "Loading replay…" : "Investigation unavailable";
    }
    return formatExecutionModeDisplay(
      activeTrace.execution_mode,
      true,
      activeTrace.trace_origin_mode || activeTrace.execution_mode
    );
  }
  if (isStreaming) {
    return "Running Agent…";
  }
  if (!activeTrace) {
    return traceStatusState === "error" ||
      traceStatusState === "version_mismatch" ||
      traceStatusState === "unavailable"
      ? "Investigation unavailable"
      : "No completed run";
  }
  return formatExecutionModeDisplay(activeTrace.execution_mode, false);
}

export interface TelemetrySummary {
  totalLogged: number;
  liveApiCalls: number;
  offlineEmulatorCalls: number;
  simulatedFallbackCalls: number;
  simulatedCalls: number;
  actualApiInputTokens: number;
  actualApiOutputTokens: number;
  actualApiTokens: number;
  estimatedOfflineTokens: number;
  liveCostUsd: number;
  executionModeCounts: Record<string, number>;
  state: "ok" | "unavailable";
  errorMessage?: string;
}

const MAX_MERCATOR_LAT = 85.05112878;
const EARTH_CIRCUMFERENCE_M = 40075016.686;

/** Normalized EPSG:3857 Web Mercator X coordinate in [0, 1]. */
export function lonToMercX(lon: number): number {
  return (lon + 180) / 360;
}

/** Normalized EPSG:3857 Web Mercator Y coordinate in [0, 1] (0 = north pole). */
export function latToMercY(lat: number): number {
  const clamped = Math.max(-MAX_MERCATOR_LAT, Math.min(MAX_MERCATOR_LAT, lat));
  const sinLat = Math.sin((clamped * Math.PI) / 180);
  return 0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI);
}

/** Inverse Web Mercator latitude (degrees) from normalized [0, 1] Y. */
export function mercYToLat(mercY: number): number {
  const n = Math.PI - 2 * Math.PI * mercY;
  return (180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
}

export function getMercatorBounds(bounds: [number, number, number, number]) {
  const [minLon, minLat, maxLon, maxLat] = bounds;
  const x0 = lonToMercX(minLon);
  const x1 = lonToMercX(maxLon);
  const y0 = latToMercY(maxLat);
  const y1 = latToMercY(minLat);
  return {
    x0,
    x1,
    y0,
    y1,
    cx: (x0 + x1) / 2,
    cy: (y0 + y1) / 2,
    spanX: Math.max(1e-9, x1 - x0),
    spanY: Math.max(1e-9, y1 - y0),
  };
}

/** Compute screen pixels per normalized Mercator world unit that fits bounds cleanly in viewport. */
export function getFitWorldPxPerUnit(
  viewW: number,
  viewH: number,
  bounds: [number, number, number, number],
  padX = 36,
  padY = 24
): number {
  const mb = getMercatorBounds(bounds);
  const usableW = Math.max(80, viewW - padX * 2);
  const usableH = Math.max(80, viewH - padY * 2);
  return Math.min(usableW / mb.spanX, usableH / mb.spanY);
}

/** Compute responsive Landscape City Focus camera (un-distorted Web Mercator zoom + center). */
export function getCityFocusCamera(
  viewW: number,
  viewH: number,
  gridBounds: [number, number, number, number] = DEFAULT_BBOX_WGS84
): { zoom: number; centerX: number; centerY: number } {
  const [gMinLon, gMinLat, gMaxLon, gMaxLat] = gridBounds;
  const [cMinLon, cMinLat, cMaxLon, cMaxLat] = DEFAULT_CITY_FOCUS_WGS84;
  const clipped: [number, number, number, number] = [
    Math.max(gMinLon, cMinLon),
    Math.max(gMinLat, cMinLat),
    Math.min(gMaxLon, cMaxLon),
    Math.min(gMaxLat, cMaxLat),
  ];
  const validClip = clipped[0] < clipped[2] && clipped[1] < clipped[3];
  const targetBounds = validClip ? clipped : gridBounds;

  const fitScale = getFitWorldPxPerUnit(viewW, viewH, gridBounds, 36, 22);
  const cityScale = getFitWorldPxPerUnit(viewW, viewH, targetBounds, 20, 18);
  const zoom = Math.max(1, Math.min(8, Number((cityScale / fitScale).toFixed(2))));
  const targetMerc = getMercatorBounds(targetBounds);
  return {
    zoom,
    centerX: targetMerc.cx,
    centerY: targetMerc.cy,
  };
}

export function projectMercatorToScreen(
  lon: number,
  lat: number,
  centerX: number,
  centerY: number,
  worldPxPerUnit: number,
  viewW: number,
  viewH: number
): { x: number; y: number } {
  return {
    x: viewW / 2 + (lonToMercX(lon) - centerX) * worldPxPerUnit,
    y: viewH / 2 + (latToMercY(lat) - centerY) * worldPxPerUnit,
  };
}

/** Compute a human-readable metric scale bar matching Web Mercator ground resolution. */
export function computeScaleBar(
  worldPxPerUnit: number,
  centerLatDeg: number,
  minPx = 46,
  maxPx = 116
): { widthPx: number; label: string; meters: number } {
  const safeScale = Math.max(1, worldPxPerUnit);
  const metersPerWorld = EARTH_CIRCUMFERENCE_M * Math.cos((centerLatDeg * Math.PI) / 180);
  const metersPerPx = metersPerWorld / safeScale;
  const candidates = [50, 100, 200, 250, 500, 1000, 2000, 5000, 10000, 20000];
  let chosen = candidates[candidates.length - 1];
  for (const meters of candidates) {
    const px = meters / metersPerPx;
    if (px >= minPx && px <= maxPx) {
      chosen = meters;
      break;
    }
    if (px > maxPx) {
      chosen = meters;
      break;
    }
  }
  const widthPx = Math.max(32, Math.min(140, Math.round(chosen / metersPerPx)));
  const label = chosen >= 1000 ? `${chosen / 1000} km` : `${chosen} m`;
  return { widthPx, label, meters: chosen };
}

export interface SlippyTilePlacement {
  key: string;
  z: number;
  x: number;
  y: number;
  sub: string;
  left: number;
  top: number;
  size: number;
}

/** Enumerate slippy Web Mercator tiles covering viewport with exact pixel alignment. */
export function computeTileCoverage(
  centerX: number,
  centerY: number,
  worldPxPerUnit: number,
  viewW: number,
  viewH: number
): { z: number; tiles: SlippyTilePlacement[] } {
  const rawZ = Math.log2(Math.max(256, worldPxPerUnit) / 256);
  const z = Math.max(10, Math.min(16, Math.round(rawZ + 0.15)));
  const n = Math.pow(2, z);
  const tileSize = worldPxPerUnit / n;

  const worldLeft = centerX - viewW / (2 * worldPxPerUnit);
  const worldRight = centerX + viewW / (2 * worldPxPerUnit);
  const worldTop = centerY - viewH / (2 * worldPxPerUnit);
  const worldBottom = centerY + viewH / (2 * worldPxPerUnit);

  const txMin = Math.floor(worldLeft * n);
  const txMax = Math.floor(worldRight * n);
  const tyMin = Math.max(0, Math.floor(worldTop * n));
  const tyMax = Math.min(n - 1, Math.floor(worldBottom * n));

  const subs = ["a", "b", "c", "d"];
  const tiles: SlippyTilePlacement[] = [];
  for (let ty = tyMin; ty <= tyMax; ty++) {
    for (let txRaw = txMin; txRaw <= txMax; txRaw++) {
      const tx = ((txRaw % n) + n) % n;
      const left = viewW / 2 + (txRaw / n - centerX) * worldPxPerUnit;
      const top = viewH / 2 + (ty / n - centerY) * worldPxPerUnit;
      const sub = subs[Math.abs(tx + ty) % subs.length];
      tiles.push({
        key: `${z}/${txRaw}/${ty}`,
        z,
        x: tx,
        y: ty,
        sub,
        left,
        top,
        size: tileSize,
      });
    }
  }
  return { z, tiles };
}


