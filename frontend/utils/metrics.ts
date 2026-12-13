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
  { colors: string[]; lowLabel: string; highLabel: string; legendTitle: string }
> = {
  heat: {
    colors: ["#DDE6EE", "#F5E9C8", "#F8C95C", "#EE8F2A", "#C4521A", "#7A2410"],
    lowLabel: "< 0 °C (cooler)",
    highLabel: ">= +3.8 °C vs median",
    legendTitle: "Study-area median excess (°C), 300 m grid",
  },
  people: {
    colors: ["#EFECE4", "#CBD5E1", "#64748B", "#334155", "#0F172A"],
    lowLabel: "< 250 residents",
    highLabel: ">= 1,300 / cell",
    legendTitle: "Population count per 300 m cell (WorldPop 2020)",
  },
  tree: {
    colors: ["#EFECE4", "#CBE3B8", "#7BB66F", "#3E8E4E", "#1B5E2D"],
    lowLabel: "< 2% canopy",
    highLabel: ">= 35% canopy",
    legendTitle: "Tree canopy cover (%, WorldCover 2021), 300 m grid",
  },
};

export function getLayerColor(layer: MapLayer, val: number | null | undefined): string {
  if (!isFiniteNumber(val)) return "#D4D4D8";
  if (layer === "heat") {
    if (val < 0.0) return LAYER_RAMPS.heat.colors[0];
    if (val < 1.0) return LAYER_RAMPS.heat.colors[1];
    if (val < 2.0) return LAYER_RAMPS.heat.colors[2];
    if (val < 3.0) return LAYER_RAMPS.heat.colors[3];
    if (val < 3.8) return LAYER_RAMPS.heat.colors[4];
    return LAYER_RAMPS.heat.colors[5];
  }
  if (layer === "people") {
    if (val < 250) return LAYER_RAMPS.people.colors[0];
    if (val < 600) return LAYER_RAMPS.people.colors[1];
    if (val < 1000) return LAYER_RAMPS.people.colors[2];
    if (val < 1300) return LAYER_RAMPS.people.colors[3];
    return LAYER_RAMPS.people.colors[4];
  }
  if (val < 0.02) return LAYER_RAMPS.tree.colors[0];
  if (val < 0.08) return LAYER_RAMPS.tree.colors[1];
  if (val < 0.18) return LAYER_RAMPS.tree.colors[2];
  if (val < 0.35) return LAYER_RAMPS.tree.colors[3];
  return LAYER_RAMPS.tree.colors[4];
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
      ? `${name}: Population unavailable`
      : `${name}: ${Math.round(val).toLocaleString()} residents (WorldPop 2020)`;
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

