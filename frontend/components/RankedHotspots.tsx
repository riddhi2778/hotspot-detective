"use client";

import React, { useState } from "react";

export interface CellSummary {
  cell_id: number;
  centroid_lat: number;
  centroid_lon: number;
  observed_lst_c: number;
  baseline_lst_c: number;
  excess_lst_c: number;
  population: number;
  priority_rank: number;
}

export interface GazetteerEntry {
  name: string;
  lat: number;
  lon: number;
  full_address: string;
}

interface RankedHotspotsProps {
  cells: CellSummary[];
  activeCellId: number | null;
  onSelectCell: (id: number) => void;
  isLoading: boolean;
  gazetteer?: Record<string, GazetteerEntry>;
}

export const RankedHotspots: React.FC<RankedHotspotsProps> = ({
  cells,
  activeCellId,
  onSelectCell,
  isLoading,
  gazetteer = {},
}) => {
  const [rankingMode, setRankingMode] = useState<"people" | "heat">("people");

  // Sort based on ranking mode
  const sortedCells = [...cells].sort((a, b) => {
    if (rankingMode === "people") {
      const scoreA = a.excess_lst_c * a.population;
      const scoreB = b.excess_lst_c * b.population;
      return scoreB - scoreA;
    }
    return b.excess_lst_c - a.excess_lst_c;
  });

  // Maximum extra heat among cells for proportional bar
  const maxExcess = Math.max(...cells.map((c) => c.excess_lst_c), 1.8);

  return (
    <aside className="w-[320px] bg-white border-r border-[#E4E2DC] flex flex-col h-full shrink-0 select-none">
      {/* Header section with toggle */}
      <div className="p-3 border-b border-[#E4E2DC] space-y-2">
        <div className="text-[12px] font-semibold text-[#16181D]">
          Ranked by {rankingMode === "people" ? "extra heat × residents" : "extra heat only"}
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
            Heat × people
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
            Heat only
          </button>
        </div>
      </div>

      {/* Table header */}
      <div className="grid grid-cols-12 px-3 py-1.5 border-b border-[#E4E2DC] text-[12px] text-[#8A8F98] font-medium bg-[#FAF9F6]">
        <span className="col-span-1">#</span>
        <span className="col-span-5">Area</span>
        <span className="col-span-3 text-right">Extra heat</span>
        <span className="col-span-3 text-right">Residents</span>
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
            const gaz = gazetteer[String(c.cell_id)];
            const areaName = gaz?.name || `Cell #${c.cell_id}`;
            const barWidthPct = Math.min(100, Math.max(10, (c.excess_lst_c / maxExcess) * 100));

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
                {/* Rank # */}
                <span className="col-span-1 font-mono text-[#8A8F98]">
                  {idx + 1}
                </span>

                {/* Name */}
                <span className="col-span-5 font-medium text-[#16181D] truncate pr-1">
                  {areaName}
                </span>

                {/* Extra heat with thin amber bar */}
                <div className="col-span-3 flex flex-col items-end justify-center pr-1">
                  <span className="font-mono font-medium text-[#16181D]">
                    +{c.excess_lst_c.toFixed(2)}
                  </span>
                  <div className="w-full bg-[#E4E2DC] h-[2px] rounded-full mt-0.5 overflow-hidden flex justify-end">
                    <div
                      style={{ width: `${barWidthPct}%` }}
                      className="bg-[#B54708] h-full"
                    />
                  </div>
                </div>

                {/* Residents */}
                <span className="col-span-3 text-right font-mono text-[#5B6068]">
                  {Math.round(c.population).toLocaleString()}
                </span>
              </div>
            );
          })
        )}
      </div>

      {/* Footer note */}
      <div className="p-2.5 border-t border-[#E4E2DC] text-[12px] text-[#8A8F98] bg-[#FAF9F6]">
        Extra heat in °C above the 48.2 °C city baseline
      </div>
    </aside>
  );
};
