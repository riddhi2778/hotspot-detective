"use client";

import React, { useState, useEffect, useRef, useCallback } from "react";
import { Header } from "../components/Header";
import { RunStrip } from "../components/RunStrip";
import { RankedHotspots, CellSummary } from "../components/RankedHotspots";
import { MapPane } from "../components/MapPane";
import { DetailPane } from "../components/DetailPane";
import { ModelCallsRail } from "../components/ModelCallsRail";
import { SettingsDashboard } from "../components/SettingsDashboard";
import { TelemetryCall } from "../components/LiveTelemetry";
import gazetteerData from "../utils/jaipur_gazetteer.json";
import tracesBundle from "../utils/traces_bundle.json";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

// Pre-initialize all 25 authentic cells from calibrated trace records
const initialCells: CellSummary[] = Object.values(tracesBundle).map((t: any) => ({
  cell_id: t.cell_id,
  centroid_lat: t.centroid_lat,
  centroid_lon: t.centroid_lon,
  observed_lst_c: t.observed_lst_c,
  baseline_lst_c: 48.19,
  excess_lst_c: t.excess_lst_c,
  population: t.population,
  priority_rank: t.rank,
})).sort((a, b) => a.priority_rank - b.priority_rank);

export default function DashboardPage() {
  const [cells, setCells] = useState<CellSummary[]>(initialCells);
  const [activeCellId, setActiveCellId] = useState<number | null>(6446);
  const [activeTrace, setActiveTrace] = useState<any>((tracesBundle as any)["6446"] || null);
  const [useLiveAgent, setUseLiveAgent] = useState<boolean>(false);
  const [isStreaming, setIsStreaming] = useState<boolean>(false);
  const [calls, setCalls] = useState<TelemetryCall[]>([]);
  const [totalCallsLogged, setTotalCallsLogged] = useState<number>(73);
  const [isLoadingCells, setIsLoadingCells] = useState<boolean>(false);
  const [activeDashboard, setActiveDashboard] = useState<"diagnostics" | "settings">("diagnostics");

  // 1. Fetch top cells on mount (overriding with dynamic server data if live)
  const fetchTopCells = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/cells/top?count=25`);
      if (!res.ok) return;
      const json = await res.json();
      const rawList = Array.isArray(json) ? json : json.cells || [];
      if (rawList.length > 0) {
        const formatted: CellSummary[] = rawList.map((c: any) => ({
          cell_id: c.cell_id,
          centroid_lat: c.centroid_lat,
          centroid_lon: c.centroid_lon,
          observed_lst_c: c.observed_lst_c ?? c.lst_c ?? 49.43,
          baseline_lst_c: c.baseline_lst_c ?? 48.19,
          excess_lst_c: c.excess_lst_c ?? c.excess_heat_c ?? 1.24,
          population: c.population ?? c.pop ?? 2076,
          priority_rank: c.priority_rank ?? c.rank ?? 1,
        }));
        setCells(formatted);
      }
    } catch (err) {
      // Using pre-initialized initialCells
    }
  }, []);

  // 2. Fetch trace for active cell
  const fetchTrace = useCallback(async (cellId: number) => {
    try {
      const res = await fetch(`${API_BASE}/traces/${cellId}`);
      if (!res.ok) return;
      const data = await res.json();
      setActiveTrace(data);
    } catch (err) {
      // Fallback already synchronously loaded from tracesBundle
    }
  }, []);

  // 3. Fetch telemetry
  const fetchTelemetry = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/calls?limit=40`);
      if (!res.ok) return;
      const data = await res.json();
      setCalls(data.calls || []);
      setTotalCallsLogged(data.total_logged || 73);
    } catch (err) {
      console.warn("Telemetry fetch error:", err);
    }
  }, []);

  useEffect(() => {
    fetchTopCells();
    fetchTelemetry();
  }, [fetchTopCells, fetchTelemetry]);

  // When activeCellId changes, load its real trace
  useEffect(() => {
    if (activeCellId !== null) {
      const bundled = (tracesBundle as any)[String(activeCellId)];
      if (bundled) {
        setActiveTrace(bundled);
      }
      fetchTrace(activeCellId);
    }
  }, [activeCellId, fetchTrace]);

  // Select cell handler
  const handleSelectCell = (cellId: number) => {
    setActiveCellId(cellId);
    const bundled = (tracesBundle as any)[String(cellId)];
    if (bundled) {
      setActiveTrace(bundled);
    }
    fetchTrace(cellId);
  };

  const activeCell = cells.find((c) => c.cell_id === activeCellId) || cells[0] || null;
  const activeAreaName = activeCell ? (gazetteerData as any)[String(activeCell.cell_id)]?.name : undefined;

  return (
    <div className="flex flex-col h-screen overflow-hidden bg-[#F7F6F3]">
      {/* 1. Top Bar (48px) */}
      <Header
        activeDashboard={activeDashboard}
        onChangeDashboard={setActiveDashboard}
        useLiveAgent={useLiveAgent}
        onToggleLive={(live) => setUseLiveAgent(live)}
        isStreaming={isStreaming}
      />

      {/* 2. Run Strip */}
      <RunStrip cellsCount={25} callsCount={totalCallsLogged} />

      {/* 3. Main Workspace */}
      {activeDashboard === "settings" ? (
        <SettingsDashboard
          calls={calls}
          totalLogged={totalCallsLogged}
          onBackToDiagnostics={() => setActiveDashboard("diagnostics")}
        />
      ) : (
        <div className="flex flex-1 overflow-hidden">
          {/* Left Column (320px) */}
          <RankedHotspots
            cells={cells}
            activeCellId={activeCellId}
            onSelectCell={handleSelectCell}
            isLoading={isLoadingCells}
            gazetteer={gazetteerData as any}
          />

          {/* Centre Column: Map on top (360px) + Detail Pane below */}
          <main className="flex-1 overflow-y-auto p-4 space-y-4 bg-[#F7F6F3]">
            {/* Map Pane */}
            <MapPane
              cells={cells}
              activeCellId={activeCellId}
              onSelectCell={handleSelectCell}
              gazetteer={gazetteerData as any}
            />

            {/* Detail Pane with REAL active cell trace */}
            <DetailPane
              activeCell={activeCell}
              neighborhoodName={activeAreaName}
              traceData={activeTrace}
              isLive={useLiveAgent && isStreaming}
            />
          </main>

          {/* Right Rail (280px, collapsible) */}
          <ModelCallsRail
            calls={calls}
            totalLogged={totalCallsLogged}
            onViewAllSettings={() => setActiveDashboard("settings")}
            isLive={useLiveAgent}
          />
        </div>
      )}
    </div>
  );
}
