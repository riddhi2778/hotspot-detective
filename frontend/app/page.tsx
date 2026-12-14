"use client";

import React, { useState, useEffect, useCallback, useRef } from "react";
import { Header } from "../components/Header";
import { RunStrip } from "../components/RunStrip";
import { RankedHotspots, CellSummary } from "../components/RankedHotspots";
import { MapPane } from "../components/MapPane";
import { DetailPane, TraceStatus } from "../components/DetailPane";
import { ModelCallsRail } from "../components/ModelCallsRail";
import { SettingsDashboard } from "../components/SettingsDashboard";
import { TelemetryCall } from "../components/LiveTelemetry";
import tracesBundle from "../utils/traces_bundle.json";
import {
  GridCellTuple,
  TelemetrySummary,
  DEFAULT_BBOX_WGS84,
  computeModelResidual,
  computeMedianExcess,
  formatCellLocalityDisplay,
  getDashboardModeLabel,
  isTraceValidForCell,
  isFiniteNumber,
  resolveApiBaseUrl,
  validateCompletedInvestigationStream,
} from "../utils/metrics";

const getApiBase = (): string =>
  resolveApiBaseUrl(
    process.env.NEXT_PUBLIC_API_URL,
    typeof window !== "undefined" ? window.location : null
  );

const EMPTY_TELEMETRY_SUMMARY: TelemetrySummary = {
  totalLogged: 0,
  liveApiCalls: 0,
  offlineEmulatorCalls: 0,
  simulatedFallbackCalls: 0,
  simulatedCalls: 0,
  actualApiInputTokens: 0,
  actualApiOutputTokens: 0,
  actualApiTokens: 0,
  estimatedOfflineTokens: 0,
  liveCostUsd: 0,
  executionModeCounts: {},
  state: "ok",
};

const initialCells: CellSummary[] = Object.values(tracesBundle)
  .map((t: any) => {
    const cityMed = isFiniteNumber(t.city_median_lst_c) ? t.city_median_lst_c : null;
    const medianEx =
      isFiniteNumber(t.excess_over_median_c)
        ? t.excess_over_median_c
        : computeMedianExcess(t.observed_lst_c, cityMed) ?? (t.excess_lst_c ?? 0);
    const modelRes =
      isFiniteNumber(t.residual_excess_lst_c)
        ? t.residual_excess_lst_c
        : computeModelResidual(t.observed_lst_c, t.baseline_lst_c) ?? 0;

    return {
      cell_id: t.cell_id,
      centroid_lat: t.centroid_lat,
      centroid_lon: t.centroid_lon,
      observed_lst_c: t.observed_lst_c,
      baseline_lst_c: t.baseline_lst_c,
      residual_excess_lst_c: modelRes,
      city_median_lst_c: cityMed,
      excess_over_median_c: medianEx,
      excess_lst_c: medianEx,
      population: t.population,
      tree_frac: t.timeline?.[0]?.details?.features?.tree_frac?.value ?? null,
      priority_score: t.priority_score,
      priority_rank: t.rank,
    };
  })
  .sort((a, b) => a.priority_rank - b.priority_rank);

const firstCellId = initialCells[0]?.cell_id ?? null;
const initialDatasetVersion =
  (firstCellId !== null ? (tracesBundle as any)[String(firstCellId)]?.dataset_version : "") || "";
const initialStudyAreaMedian =
  (firstCellId !== null && isFiniteNumber(initialCells[0]?.city_median_lst_c)
    ? initialCells[0].city_median_lst_c
    : null);

export default function DashboardPage() {
  const [cells, setCells] = useState<CellSummary[]>(initialCells);
  const [gridCells, setGridCells] = useState<GridCellTuple[]>([]);
  const [gridBounds, setGridBounds] = useState<[number, number, number, number]>(DEFAULT_BBOX_WGS84);
  const [gridDatasetVersion, setGridDatasetVersion] = useState<string>("");
  const [studyAreaMedianLstC, setStudyAreaMedianLstC] = useState<number | null>(initialStudyAreaMedian);

  const [activeCellId, setActiveCellId] = useState<number | null>(firstCellId);
  const activeCellIdRef = useRef<number | null>(firstCellId);
  const traceAbortRef = useRef<AbortController | null>(null);

  const [activeTrace, setActiveTrace] = useState<any>(
    firstCellId !== null && isTraceValidForCell((tracesBundle as any)[String(firstCellId)], firstCellId, initialDatasetVersion)
      ? (tracesBundle as any)[String(firstCellId)]
      : null
  );
  const [traceStatus, setTraceStatus] = useState<TraceStatus>({ state: "ready" });

  const [useLiveAgent, setUseLiveAgent] = useState<boolean>(false);
  const [isStreaming, setIsStreaming] = useState<boolean>(false);
  const [calls, setCalls] = useState<TelemetryCall[]>([]);
  const [telemetrySummary, setTelemetrySummary] = useState<TelemetrySummary>(EMPTY_TELEMETRY_SUMMARY);
  const [hasLiveApiKey, setHasLiveApiKey] = useState<boolean>(false);
  const [totalGridCells, setTotalGridCells] = useState<number>(0);
  const [datasetVersion, setDatasetVersion] = useState<string>(initialDatasetVersion);
  const datasetVersionRef = useRef<string>(initialDatasetVersion);
  const [dateRangeLabel, setDateRangeLabel] = useState<string>("Apr 1 to Jun 15, 2026");
  const [isLoadingCells] = useState<boolean>(false);
  const [activeDashboard, setActiveDashboard] = useState<"diagnostics" | "settings">("diagnostics");

  useEffect(() => {
    datasetVersionRef.current = datasetVersion;
  }, [datasetVersion]);

  const fetchMetadata = useCallback(async () => {
    try {
      const res = await fetch(`${getApiBase()}/metadata`);
      if (!res.ok) return;
      const meta = await res.json();
      if (meta.dataset_version) {
        setDatasetVersion(meta.dataset_version);
        datasetVersionRef.current = meta.dataset_version;
      }
      if (typeof meta.total_cells === "number") setTotalGridCells(meta.total_cells);
      if (isFiniteNumber(meta.city_median_lst_c)) setStudyAreaMedianLstC(meta.city_median_lst_c);
      if (typeof meta.has_live_api_key === "boolean") setHasLiveApiKey(meta.has_live_api_key);
      if (meta.date_range_queried) setDateRangeLabel(meta.date_range_queried.replace("/", " to "));
    } catch {
      // Static preview without backend
    }
  }, []);

  const fetchTopCells = useCallback(async () => {
    try {
      const res = await fetch(`${getApiBase()}/cells/top?count=25`);
      if (!res.ok) return;
      const json = await res.json();
      if (json.dataset_version) {
        setDatasetVersion(json.dataset_version);
        datasetVersionRef.current = json.dataset_version;
      }
      if (typeof json.total_grid_cells === "number") setTotalGridCells(json.total_grid_cells);
      if (isFiniteNumber(json.city_median_lst_c)) setStudyAreaMedianLstC(json.city_median_lst_c);

      const rawList = Array.isArray(json) ? json : json.cells || [];
      if (rawList.length > 0) {
        const formatted: CellSummary[] = rawList.map((c: any) => {
          const cityMed = isFiniteNumber(c.city_median_lst_c)
            ? c.city_median_lst_c
            : isFiniteNumber(json.city_median_lst_c)
            ? json.city_median_lst_c
            : null;
          const medianEx =
            isFiniteNumber(c.excess_over_median_c)
              ? c.excess_over_median_c
              : computeMedianExcess(c.observed_lst_c ?? c.lst_c, cityMed) ?? (c.excess_lst_c ?? 0);
          const modelRes =
            isFiniteNumber(c.residual_excess_lst_c)
              ? c.residual_excess_lst_c
              : computeModelResidual(c.observed_lst_c ?? c.lst_c, c.baseline_lst_c) ?? 0;

          return {
            cell_id: c.cell_id,
            centroid_lat: c.centroid_lat,
            centroid_lon: c.centroid_lon,
            observed_lst_c: c.observed_lst_c ?? c.lst_c,
            baseline_lst_c: c.baseline_lst_c,
            residual_excess_lst_c: modelRes,
            city_median_lst_c: cityMed,
            excess_over_median_c: medianEx,
            excess_lst_c: medianEx,
            population: c.population ?? c.pop,
            tree_frac: isFiniteNumber(c.tree_frac) ? c.tree_frac : null,
            priority_score: c.priority_score,
            priority_rank: c.priority_rank ?? c.rank ?? 1,
            locality_name: c.locality_name ?? null,
            locality_source: c.locality_source ?? null,
            locality_match_type: c.locality_match_type ?? null,
            locality_confidence: c.locality_confidence ?? null,
            locality_status: c.locality_status ?? "unresolved",
          };
        });
        setCells(formatted);
        setActiveCellId((prev) => {
          const nextId =
            prev !== null && formatted.some((item) => item.cell_id === prev) ? prev : formatted[0].cell_id;
          activeCellIdRef.current = nextId;
          return nextId;
        });
      }
    } catch {
      // Static tracesBundle fallback
    }
  }, []);

  const fetchGridCells = useCallback(async () => {
    try {
      const res = await fetch(`${getApiBase()}/cells/grid`);
      if (!res.ok) return;
      const json = await res.json();
      if (Array.isArray(json.cells)) {
        setGridCells(json.cells);
        if (Array.isArray(json.grid_bounds) && json.grid_bounds.length === 4) {
          setGridBounds(json.grid_bounds as [number, number, number, number]);
        } else if (Array.isArray(json.bbox_wgs84) && json.bbox_wgs84.length === 4) {
          setGridBounds(json.bbox_wgs84 as [number, number, number, number]);
        }
        if (json.dataset_version) setGridDatasetVersion(json.dataset_version);
        if (isFiniteNumber(json.city_median_lst_c)) setStudyAreaMedianLstC(json.city_median_lst_c);
      }
    } catch {
      // Full grid unavailable offline; MapPane renders explicit priority-cells-only label
    }
  }, []);

  const fetchTelemetry = useCallback(async () => {
    try {
      const res = await fetch(`${getApiBase()}/calls?limit=40`);
      if (!res.ok) {
        setCalls([]);
        setTelemetrySummary({
          ...EMPTY_TELEMETRY_SUMMARY,
          state: "unavailable",
          errorMessage: `GET /calls returned HTTP ${res.status}.`,
        });
        return;
      }
      const data = await res.json();
      setCalls(data.calls || []);
      setTelemetrySummary({
        totalLogged: data.total_logged || 0,
        liveApiCalls: data.live_api_calls || 0,
        offlineEmulatorCalls: data.offline_emulator_calls || 0,
        simulatedFallbackCalls: data.simulated_fallback_calls || 0,
        simulatedCalls: data.simulated_calls || 0,
        actualApiInputTokens: data.actual_api_input_tokens || 0,
        actualApiOutputTokens: data.actual_api_output_tokens || 0,
        actualApiTokens: data.actual_api_tokens || 0,
        estimatedOfflineTokens: data.estimated_offline_tokens || 0,
        liveCostUsd: data.live_cost_usd || 0,
        executionModeCounts: data.execution_mode_counts || {},
        state: "ok",
      });
      if (typeof data.has_live_api_key === "boolean") setHasLiveApiKey(data.has_live_api_key);
    } catch (err) {
      console.warn("Telemetry fetch error:", err);
      setCalls([]);
      setTelemetrySummary({
        ...EMPTY_TELEMETRY_SUMMARY,
        state: "unavailable",
        errorMessage: "Unable to reach GET /calls endpoint on backend.",
      });
    }
  }, []);

  const fetchTrace = useCallback(async (cellId: number) => {
    traceAbortRef.current?.abort();
    const controller = new AbortController();
    traceAbortRef.current = controller;

    // Immediately clear stale evidence before async fetch completes
    setActiveTrace(null);
    setTraceStatus({ state: "loading", message: `Fetching replay trace for Grid #${cellId}...` });

    try {
      const res = await fetch(`${getApiBase()}/traces/${cellId}`, { signal: controller.signal });
      if (controller.signal.aborted || activeCellIdRef.current !== cellId) return;

      if (!res.ok) {
        let detail = `Backend returned HTTP ${res.status}.`;
        try {
          const errJson = await res.json();
          if (errJson?.detail) detail = String(errJson.detail);
        } catch {
          // Ignore non-JSON error body
        }
        setActiveTrace(null);
        setTraceStatus({
          state: res.status === 409 ? "version_mismatch" : res.status === 404 ? "unavailable" : "error",
          message: detail,
        });
        return;
      }

      const data = await res.json();
      if (controller.signal.aborted || activeCellIdRef.current !== cellId) return;

      if (!isTraceValidForCell(data, cellId, datasetVersionRef.current)) {
        setActiveTrace(null);
        setTraceStatus({
          state: "version_mismatch",
          message: `Trace cell_id or dataset_version (${data?.dataset_version}) did not match Grid #${cellId} (${datasetVersionRef.current}).`,
        });
        return;
      }

      setActiveTrace(data);
      setTraceStatus({ state: "ready" });
    } catch (err: any) {
      if (controller.signal.aborted || err?.name === "AbortError") return;
      if (activeCellIdRef.current !== cellId) return;

      // Offline standalone fallback ONLY on network error AND strict cell/version verification
      const bundled = (tracesBundle as any)[String(cellId)];
      if (isTraceValidForCell(bundled, cellId, datasetVersionRef.current)) {
        setActiveTrace(bundled);
        setTraceStatus({ state: "ready" });
      } else {
        setActiveTrace(null);
        setTraceStatus({
          state: "unavailable",
          message: `Backend unreachable and no version-matched offline bundle exists for Grid #${cellId}.`,
        });
      }
    }
  }, []);

  const runLiveInvestigation = useCallback(
    async (cellId: number) => {
      traceAbortRef.current?.abort();
      const controller = new AbortController();
      traceAbortRef.current = controller;

      setActiveTrace(null);
      setIsStreaming(true);
      setTraceStatus({ state: "loading", message: `Running agent investigation for Grid #${cellId}...` });

      try {
        const res = await fetch(`${getApiBase()}/investigate/${cellId}?replay=false`, {
          method: "POST",
          signal: controller.signal,
        });
        if (controller.signal.aborted || activeCellIdRef.current !== cellId) return;

        if (!res.ok || !res.body) {
          let detail = `Investigation request failed (HTTP ${res.status}).`;
          try {
            const errJson = await res.json();
            if (errJson?.detail) detail = String(errJson.detail);
          } catch {
            // ignore
          }
          setActiveTrace(null);
          setTraceStatus({ state: res.status === 409 ? "version_mismatch" : "error", message: detail });
          return;
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let evidencePayload: any = null;
        const toolResults: any[] = [];
        let criticPayload: any = null;
        let workCardPayload: any = null;
        let completePayload: any = null;
        let execMode: string | null = null;
        let fallbackReason: string | null = null;
        let activeVer = datasetVersionRef.current;

        while (true) {
          const { done, value } = await reader.read();
          if (controller.signal.aborted || activeCellIdRef.current !== cellId) {
            await reader.cancel().catch(() => {});
            return;
          }
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const blocks = buffer.split("\n\n");
          buffer = blocks.pop() || "";
          for (const block of blocks) {
            const eventMatch = block.match(/event:\s*(.+)/);
            const dataMatch = block.match(/data:\s*(.+)/);
            if (!eventMatch || !dataMatch) continue;
            const evName = eventMatch[1].trim();
            const payload = JSON.parse(dataMatch[1]);
            if (evName === "start") {
              if (payload.dataset_version) activeVer = payload.dataset_version;
            }
            if (evName === "evidence") evidencePayload = payload;
            if (evName === "tool_result") toolResults.push(payload);
            if (evName === "critic") criticPayload = payload;
            if (evName === "work_card") workCardPayload = payload;
            if (evName === "complete") {
              completePayload = payload;
              if (payload.execution_mode) execMode = payload.execution_mode;
              if (payload.fallback_reason) fallbackReason = payload.fallback_reason;
              if (payload.dataset_version) activeVer = payload.dataset_version;
            }
          }
        }

        if (controller.signal.aborted || activeCellIdRef.current !== cellId) return;

        const streamCheck = validateCompletedInvestigationStream({
          cellId,
          expectedDatasetVersion: datasetVersionRef.current,
          completePayload,
          workCardPayload,
        });

        if (evidencePayload && streamCheck.valid && execMode) {
          const timeline: any[] = [
            {
              step: 1,
              type: "evidence",
              title: "Satellite Clues & Baseline Gathered",
              details: evidencePayload,
            },
          ];
          toolResults.forEach((tr, idx) => {
            timeline.push({
              step: idx + 2,
              type: "hypothesis_test",
              title: `Twin Test: ${tr.direction} ${tr.feature}`,
              ...tr,
            });
          });
          if (criticPayload) {
            timeline.push({
              step: timeline.length + 1,
              type: "critic_review",
              title: "Meta Muse Wonder Second Opinion",
              ...criticPayload,
            });
          }
          if (workCardPayload) {
            timeline.push({
              step: timeline.length + 1,
              type: "work_card",
              title: "Evidence-Checked Work Card Produced",
              card: workCardPayload,
            });
          }
          setActiveTrace({
            cell_id: cellId,
            dataset_version: activeVer,
            execution_mode: execMode,
            trace_origin_mode: execMode,
            fallback_reason: fallbackReason,
            city_median_lst_c: evidencePayload.city_median_lst_c,
            residual_excess_lst_c: computeModelResidual(
              evidencePayload.observed_lst_c,
              evidencePayload.predicted_lst_c
            ),
            excess_over_median_c: evidencePayload.excess_over_median_c,
            timeline,
            work_card: workCardPayload,
          });
          setTraceStatus({ state: "ready" });
        } else {
          setActiveTrace(null);
          setTraceStatus({
            state: streamCheck.isVersionMismatch ? "version_mismatch" : "error",
            message:
              streamCheck.reason ||
              `Investigation stream for Grid #${cellId} ended without complete validated evidence.`,
          });
        }
        fetchTelemetry();
      } catch (err: any) {
        if (controller.signal.aborted || err?.name === "AbortError") return;
        setActiveTrace(null);
        setTraceStatus({ state: "error", message: `Investigation error: ${err?.message || "unknown error"}` });
      } finally {
        if (activeCellIdRef.current === cellId) {
          setIsStreaming(false);
        }
      }
    },
    [fetchTelemetry]
  );

  useEffect(() => {
    fetchMetadata();
    fetchTopCells();
    fetchGridCells();
    fetchTelemetry();
    return () => {
      traceAbortRef.current?.abort();
    };
  }, [fetchMetadata, fetchTopCells, fetchGridCells, fetchTelemetry]);

  useEffect(() => {
    if (activeCellId === null) return;
    if (!useLiveAgent) {
      fetchTrace(activeCellId);
    }
  }, [activeCellId, useLiveAgent, datasetVersion, fetchTrace]);

  const handleSelectCell = (cellId: number) => {
    activeCellIdRef.current = cellId;
    setActiveCellId(cellId);
    if (useLiveAgent) {
      runLiveInvestigation(cellId);
    }
  };

  const activeCell = cells.find((c) => c.cell_id === activeCellId) || cells[0] || null;
  const activeLoc = activeCell ? formatCellLocalityDisplay(activeCell) : null;
  const activeAreaName = activeLoc?.hasLocality ? activeLoc.primaryLabel : undefined;
  const modeLabel = getDashboardModeLabel({
    useLiveAgent,
    isStreaming,
    activeTrace,
    traceStatusState: traceStatus.state,
  });

  return (
    <div className="flex flex-col h-screen overflow-hidden bg-[#F7F6F3]">
      <Header
        activeDashboard={activeDashboard}
        onChangeDashboard={setActiveDashboard}
        useLiveAgent={useLiveAgent}
        onToggleLive={(live) => {
          if (!live) {
            traceAbortRef.current?.abort();
            setIsStreaming(false);
          }
          setUseLiveAgent(live);
          if (live && activeCellId !== null) {
            runLiveInvestigation(activeCellId);
          }
        }}
        isStreaming={isStreaming}
        totalCells={totalGridCells}
        dateRange={dateRangeLabel}
        hasLiveApiKey={hasLiveApiKey}
      />

      <RunStrip
        cellsCount={cells.length}
        callsCount={telemetrySummary.totalLogged}
        liveCallsCount={telemetrySummary.liveApiCalls}
        offlineEmulatorCalls={telemetrySummary.offlineEmulatorCalls}
        simulatedFallbackCalls={telemetrySummary.simulatedFallbackCalls}
        telemetryState={telemetrySummary.state === "unavailable" ? "unavailable" : "ready"}
        datasetVersion={datasetVersion}
        modeLabel={modeLabel}
      />

      {activeDashboard === "settings" ? (
        <SettingsDashboard
          calls={calls}
          telemetrySummary={telemetrySummary}
          hasLiveApiKey={hasLiveApiKey}
          totalCells={totalGridCells}
          datasetVersion={datasetVersion}
          dateRangeLabel={dateRangeLabel}
          onBackToDiagnostics={() => setActiveDashboard("diagnostics")}
        />
      ) : (
        <div className="flex flex-1 overflow-hidden">
          <RankedHotspots
            cells={cells}
            activeCellId={activeCellId}
            onSelectCell={handleSelectCell}
            isLoading={isLoadingCells}
            studyAreaMedianLstC={studyAreaMedianLstC}
          />

          <main className="flex-1 overflow-y-auto p-4 space-y-4 bg-[#F7F6F3]">
            <MapPane
              cells={cells}
              gridCells={gridCells}
              gridBounds={gridBounds}
              gridDatasetVersion={gridDatasetVersion}
              datasetVersion={datasetVersion}
              activeCellId={activeCellId}
              onSelectCell={handleSelectCell}
            />

            <DetailPane
              activeCell={activeCell}
              neighborhoodName={activeAreaName}
              traceData={activeTrace}
              traceStatus={traceStatus}
              isLive={useLiveAgent && isStreaming}
              isReplay={!useLiveAgent}
              totalCells={totalGridCells}
              datasetVersion={datasetVersion}
              studyAreaMedianLstC={studyAreaMedianLstC}
            />
          </main>

          <ModelCallsRail
            calls={calls}
            telemetrySummary={telemetrySummary}
            onViewAllSettings={() => setActiveDashboard("settings")}
            isStreaming={useLiveAgent && isStreaming}
            modeLabel={modeLabel}
          />
        </div>
      )}
    </div>
  );
}
