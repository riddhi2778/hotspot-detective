"use client";

import React, { useState } from "react";
import {
  CellLike,
  isFiniteNumber,
  sortHotspots,
  formatCellLocalityDisplay,
} from "../utils/metrics";

export interface CellSummary extends CellLike {
  cell_id: number;
  centroid_lat: number;
  centroid_lon: number;
  observed_lst_c: number;
  baseline_lst_c: number;
  residual_excess_lst_c?: number | null;
  city_median_lst_c?: number | null;
  excess_over_median_c?: number | null;
  excess_lst_c: number;
  population: number;
  tree_frac?: number | null;
  priority_score?: number;
  priority_rank: number;
  locality_name?: string | null;
  locality_source?: string | null;
  locality_match_type?: string | null;
  locality_confidence?: string | null;
  locality_status?: string | null;
}

interface RankedHotspotsProps {
  cells: CellSummary[];
  activeCellId: number | null;
  onSelectCell: (id: number) => void;
  isLoading: boolean;
  studyAreaMedianLstC?: number | null;
}

export const RankedHotspots: React.FC<RankedHotspotsProps> = ({
  cells,
  activeCellId,
  onSelectCell,
  isLoading,
  studyAreaMedianLstC,
}) => {
  const [rankingMode, setRankingMode] = useState<"people" | "heat">("people");

  const sortedCells = sortHotspots(cells, rankingMode);

  const validExcesses = cells
    .map((c) => c.excess_over_median_c ?? c.excess_lst_c)
    .filter(isFiniteNumber);
  const maxExcess = Math.max(...validExcesses, 1.0);

  const resolvedMedian = isFiniteNumber(studyAreaMedianLstC)
    ? studyAreaMedianLstC
    : cells.find((c) => isFiniteNumber(c.city_median_lst_c))?.city_median_lst_c ?? null;

  return (
    <aside className="w-[320px] bg-white border-r border-[#E4E2DC] flex flex-col h-full shrink-0 select-none">
      {/* Header section with toggle */}
      <div className="p-3 border-b border-[#E4E2DC] space-y-2">
        <div className="text-[12px] font-semibold text-[#16181D]">
          {rankingMode === "people"
            ? "Top 25 priority hotspots (median excess × est. population)"
            : "Top 25 priority cells reordered by median excess"}
        </div>
        <div className="flex items-center p-0.5 rounded-[6px] border border-[#E4E2DC] bg-[#F7F6F3] text-[12px]">
          <button
            type="button"
            onClick={() => setRankingMode("people")}
            className={`flex-1 py-1 rounded-[4px] text-center font-medium transition-colors ${
              rankingMode === "people"
                ? "bg-white text-[#16181D] shadow-xs"
                : "text-[#5B6068] hover:text-[#16181D]"
            }`}
          >
            Heat × est. pop.
          </button>
          <button
            type="button"
            onClick={() => setRankingMode("heat")}
            className={`flex-1 py-1 rounded-[4px] text-center font-medium transition-colors ${
              rankingMode === "heat"
                ? "bg-white text-[#16181D] shadow-xs"
                : "text-[#5B6068] hover:text-[#16181D]"
            }`}
          >
            Reorder 25 by heat
          </button>
        </div>
        {rankingMode === "heat" && (
          <div className="text-[11px] text-[#8A8F98] leading-tight">
            Reorders the 25 population-prioritized cells only (not all study-area cells).
          </div>
        )}
      </div>

      {/* Table header */}
      <div className="grid grid-cols-12 px-3 py-1.5 border-b border-[#E4E2DC] text-[12px] text-[#8A8F98] font-medium bg-[#FAF9F6]">
        <span className="col-span-2">{rankingMode === "people" ? "#" : "Sort"}</span>
        <span className="col-span-4">Area</span>
        <span className="col-span-3 text-right">Med. excess</span>
        <span className="col-span-3 text-right">Est. population</span>
      </div>

      {/* Rows */}
      <div className="flex-1 overflow-y-auto">
        {isLoading && cells.length === 0 ? (
          <div className="p-6 text-center text-[12px] text-[#8A8F98]">
            Loading areas...
          </div>
        ) : (
          sortedCells.map((c, idx) => {
            const isSelected = c.cell_id === activeCellId;
            const loc = formatCellLocalityDisplay(c);
            const medExcess = c.excess_over_median_c ?? c.excess_lst_c;
            const hasExcess = isFiniteNumber(medExcess);
            const barWidthPct = hasExcess
              ? Math.min(100, Math.max(8, (Math.max(0, medExcess) / maxExcess) * 100))
              : 0;

            return (
              <div
                key={c.cell_id}
                onClick={() => onSelectCell(c.cell_id)}
                className={`grid grid-cols-12 px-3 py-2 text-[12px] cursor-pointer transition-colors border-b border-[#E4E2DC]/50 items-center ${
                  isSelected
                    ? "bg-[#F1EFEA] border-l-2 border-l-[#B54708]"
                    : "hover:bg-[#F1EFEA] border-l-2 border-l-transparent"
                }`}
              >
                {/* Rank / Sort index preserving true priority rank */}
                <span className="col-span-2 font-mono text-[#8A8F98] text-[11px]">
                  {rankingMode === "people" ? c.priority_rank : `${idx + 1} (P${c.priority_rank})`}
                </span>

                {/* Locality + distinct Cell ID */}
                <div className="col-span-4 min-w-0 pr-1">
                  <div className="font-medium text-[#16181D] truncate" title={loc.primaryLabel}>
                    {loc.primaryLabel}
                  </div>
                  <div className="text-[10px] font-mono text-[#8A8F98] truncate">
                    {loc.secondaryLabel}
                  </div>
                </div>

                {/* Study-area median excess */}
                <div className="col-span-3 flex flex-col items-end justify-center pr-1">
                  <span className="font-mono font-medium text-[#16181D]">
                    {hasExcess ? `${medExcess >= 0 ? "+" : ""}${medExcess.toFixed(2)}` : "—"}
                  </span>
                  {hasExcess && (
                    <div className="w-full bg-[#E4E2DC] h-[2px] rounded-full mt-0.5 overflow-hidden flex justify-end">
                      <div
                        style={{ width: `${barWidthPct}%` }}
                        className="bg-[#B54708] h-full"
                      />
                    </div>
                  )}
                </div>

                {/* Residents */}
                <span className="col-span-3 text-right font-mono text-[#5B6068]">
                  {isFiniteNumber(c.population) ? Math.round(c.population).toLocaleString() : "—"}
                </span>
              </div>
            );
          })
        )}
      </div>

      {/* Footer note */}
      <div className="p-2.5 border-t border-[#E4E2DC] text-[11px] text-[#8A8F98] bg-[#FAF9F6] leading-snug">
        {resolvedMedian !== null
          ? `Median excess (°C) above ${resolvedMedian.toFixed(2)} °C Jaipur Bounding-Box Study Area median (not official municipal boundary).`
          : "Median excess (°C) above Jaipur Bounding-Box Study Area median (loading from backend)."}
      </div>
    </aside>
  );
};
