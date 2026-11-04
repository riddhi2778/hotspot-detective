"use client";

import React, { useState } from "react";
import { CellSummary, GazetteerEntry } from "./RankedHotspots";

interface MapPaneProps {
  cells: CellSummary[];
  activeCellId: number | null;
  onSelectCell: (id: number) => void;
  gazetteer?: Record<string, GazetteerEntry>;
}

export const MapPane: React.FC<MapPaneProps> = ({
  cells,
  activeCellId,
  onSelectCell,
  gazetteer = {},
}) => {
  const [activeLayer, setActiveLayer] = useState<"heat" | "people" | "tree">("heat");
  const [zoomLevel, setZoomLevel] = useState<number>(1);
  const [hoveredCellId, setHoveredCellId] = useState<number | null>(null);

  // Jaipur boundary range
  const minLon = 75.68;
  const maxLon = 75.88;
  const minLat = 26.83;
  const maxLat = 27.02;

  // Color heat ramp
  const HEAT_RAMP = ["#FDF0C8", "#F8C95C", "#EE8F2A", "#C4521A", "#7A2410"];

  // Helper to compute coordinate positions on the 780x360 SVG canvas
  const getCoords = (lon: number, lat: number) => {
    const x = ((lon - minLon) / (maxLon - minLon)) * 620 + 70;
    const y = 330 - ((lat - minLat) / (maxLat - minLat)) * 290;
    return { x, y };
  };

  const hoveredCell = cells.find((c) => c.cell_id === hoveredCellId);
  const hoveredGaz = hoveredCell ? gazetteer[String(hoveredCell.cell_id)] : null;

  return (
    <div className="bg-white border border-[#E4E2DC] rounded-[6px] h-[360px] relative overflow-hidden flex flex-col select-none">
      {/* Top Left: Layer Switch */}
      <div className="absolute top-3 left-3 z-20 flex items-center p-0.5 rounded-[6px] border border-[#E4E2DC] bg-white/90 backdrop-blur-xs text-[12px] shadow-xs">
        <button
          type="button"
          onClick={() => setActiveLayer("heat")}
          className={`px-2.5 py-1 rounded-[4px] font-medium transition-colors ${
            activeLayer === "heat"
              ? "bg-[#16181D] text-white"
              : "text-[#5B6068] hover:text-[#16181D]"
          }`}
        >
          Extra heat
        </button>
        <button
          type="button"
          onClick={() => setActiveLayer("people")}
          className={`px-2.5 py-1 rounded-[4px] font-medium transition-colors ${
            activeLayer === "people"
              ? "bg-[#16181D] text-white"
              : "text-[#5B6068] hover:text-[#16181D]"
          }`}
        >
          People
        </button>
        <button
          type="button"
          onClick={() => setActiveLayer("tree")}
          className={`px-2.5 py-1 rounded-[4px] font-medium transition-colors ${
            activeLayer === "tree"
              ? "bg-[#16181D] text-white"
              : "text-[#5B6068] hover:text-[#16181D]"
          }`}
        >
          Tree cover
        </button>
      </div>

      {/* Top Right: Zoom Controls */}
      <div className="absolute top-3 right-3 z-20 flex flex-col gap-1">
        <button
          type="button"
          onClick={() => setZoomLevel((z) => Math.min(1.4, z + 0.1))}
          className="w-7 h-7 rounded-[4px] border border-[#E4E2DC] bg-white hover:bg-[#F1EFEA] text-[#16181D] font-mono font-medium flex items-center justify-center text-[14px] shadow-xs transition-colors"
          title="Zoom in"
        >
          +
        </button>
        <button
          type="button"
          onClick={() => setZoomLevel((z) => Math.max(0.8, z - 0.1))}
          className="w-7 h-7 rounded-[4px] border border-[#E4E2DC] bg-white hover:bg-[#F1EFEA] text-[#16181D] font-mono font-medium flex items-center justify-center text-[14px] shadow-xs transition-colors"
          title="Zoom out"
        >
          −
        </button>
      </div>

      {/* SVG Map Canvas */}
      <svg
        viewBox="0 0 760 360"
        className="w-full h-full bg-[#F7F6F3]"
        style={{ transform: `scale(${zoomLevel})`, transformOrigin: "center center", transition: "transform 0.2s ease" }}
      >
        <defs>
          {/* Radial thermal bloom around old city core */}
          <radialGradient id="heatCore" cx="54%" cy="46%" r="48%">
            <stop offset="0%" stopColor="#C4521A" stopOpacity="0.85" />
            <stop offset="25%" stopColor="#EE8F2A" stopOpacity="0.75" />
            <stop offset="55%" stopColor="#F8C95C" stopOpacity="0.55" />
            <stop offset="85%" stopColor="#FDF0C8" stopOpacity="0.35" />
            <stop offset="100%" stopColor="#FDF0C8" stopOpacity="0.0" />
          </radialGradient>

          <radialGradient id="heatWest" cx="38%" cy="58%" r="35%">
            <stop offset="0%" stopColor="#EE8F2A" stopOpacity="0.75" />
            <stop offset="50%" stopColor="#F8C95C" stopOpacity="0.45" />
            <stop offset="100%" stopColor="#FDF0C8" stopOpacity="0.0" />
          </radialGradient>
        </defs>

        {/* Muted background grid guides */}
        <pattern id="cityGrid" width="20" height="20" patternUnits="userSpaceOnUse">
          <path d="M 20 0 L 0 0 0 20" fill="none" stroke="#E4E2DC" strokeWidth="0.5" />
        </pattern>
        <rect width="760" height="360" fill="url(#cityGrid)" />

        {/* Thermal bloom gradients */}
        <ellipse cx="430" cy="170" rx="260" ry="140" fill="url(#heatCore)" />
        <ellipse cx="280" cy="210" rx="180" ry="110" fill="url(#heatWest)" />

        {/* Geographic Context: Aravalli Hills ridge (light grey contour) */}
        <path
          d="M 540 20 Q 580 80 560 140 T 630 260 T 680 340"
          fill="none"
          stroke="#D8D5CD"
          strokeWidth="14"
          strokeLinecap="round"
          opacity="0.8"
        />
        <text x="590" y="80" fill="#8A8F98" fontSize="10" fontFamily="Inter" fontStyle="italic">
          Nahargarh Ridge
        </text>

        {/* Geographic Context: Lake Mansagar (light grey shape) */}
        <ellipse cx="570" cy="180" rx="35" ry="18" fill="#D0CCC3" />
        <text x="558" y="184" fill="#FFFFFF" fontSize="10" fontFamily="Inter" fontWeight="500">
          Lake
        </text>

        {/* 300m grid cells rendered for top hotspots */}
        {cells.map((c) => {
          const { x, y } = getCoords(c.centroid_lon, c.centroid_lat);
          const isSelected = c.cell_id === activeCellId;
          const isHovered = c.cell_id === hoveredCellId;

          // Color based on layer
          let fillColor = HEAT_RAMP[2];
          if (activeLayer === "heat") {
            if (c.excess_lst_c >= 1.5) fillColor = HEAT_RAMP[4];
            else if (c.excess_lst_c >= 1.35) fillColor = HEAT_RAMP[3];
            else if (c.excess_lst_c >= 1.2) fillColor = HEAT_RAMP[2];
            else if (c.excess_lst_c >= 1.0) fillColor = HEAT_RAMP[1];
            else fillColor = HEAT_RAMP[0];
          } else if (activeLayer === "people") {
            fillColor = c.population > 1800 ? HEAT_RAMP[3] : HEAT_RAMP[1];
          } else {
            // Tree canopy
            fillColor = c.cell_id === 6446 ? HEAT_RAMP[4] : HEAT_RAMP[2];
          }

          return (
            <g
              key={c.cell_id}
              className="cursor-pointer"
              onClick={() => onSelectCell(c.cell_id)}
              onMouseEnter={() => setHoveredCellId(c.cell_id)}
              onMouseLeave={() => setHoveredCellId(null)}
            >
              {/* 300m Square */}
              <rect
                x={x - 12}
                y={y - 12}
                width="24"
                height="24"
                fill={fillColor}
                stroke={isHovered ? "#16181D" : "#FFFFFF"}
                strokeWidth={isHovered ? "1.5" : "0.75"}
                strokeDasharray={isHovered ? "2,2" : undefined}
                rx="2"
              />

              {/* Numbered marker */}
              <circle
                cx={x}
                cy={y}
                r="7"
                fill="#16181D"
              />
              <text
                x={x}
                y={y + 3}
                fill="#FFFFFF"
                fontSize="9"
                fontWeight="600"
                textAnchor="middle"
                fontFamily="Inter"
              >
                {c.priority_rank}
              </text>

              {/* Solid dark ring on selected square (pulses once) */}
              {isSelected && (
                <rect
                  x={x - 15}
                  y={y - 15}
                  width="30"
                  height="30"
                  fill="none"
                  stroke="#16181D"
                  strokeWidth="2"
                  rx="4"
                  className="selected-ring-pulse"
                />
              )}
            </g>
          );
        })}

        {/* Hover Tooltip (Mockup match: "Bais Godam: +1.39 °C extra heat · dense built-up · 1,773 residents") */}
        {hoveredCell && (
          (() => {
            const { x, y } = getCoords(hoveredCell.centroid_lon, hoveredCell.centroid_lat);
            const name = hoveredGaz?.name || `Cell #${hoveredCell.cell_id}`;
            const tooltipText = `${name}: +${hoveredCell.excess_lst_c.toFixed(2)} °C extra heat · dense built-up · ${Math.round(hoveredCell.population).toLocaleString()} residents`;
            const tooltipWidth = tooltipText.length * 5.8 + 16;
            const tooltipX = Math.min(760 - tooltipWidth - 10, Math.max(10, x + 16));
            const tooltipY = Math.max(20, y - 10);

            return (
              <g className="pointer-events-none transition-all">
                <rect
                  x={tooltipX}
                  y={tooltipY - 14}
                  width={tooltipWidth}
                  height="22"
                  fill="#FFFFFF"
                  stroke="#E4E2DC"
                  strokeWidth="1"
                  rx="4"
                  filter="drop-shadow(0px 2px 4px rgba(0,0,0,0.06))"
                />
                <text
                  x={tooltipX + 8}
                  y={tooltipY + 1}
                  fill="#16181D"
                  fontSize="11"
                  fontFamily="Inter"
                  fontWeight="500"
                >
                  {tooltipText}
                </text>
              </g>
            );
          })()
        )}
      </svg>

      {/* Bottom Left: Map Legend */}
      <div className="absolute bottom-3 left-3 z-20 bg-white/90 backdrop-blur-xs border border-[#E4E2DC] rounded-[4px] p-2 space-y-1 shadow-xs">
        <div className="text-[11px] text-[#5B6068]">
          Extra heat, one square = 300 m
        </div>
        <div className="flex items-center gap-1.5">
          <span className="text-[10px] text-[#8A8F98]">Cooler</span>
          <div className="flex items-center gap-0.5">
            {HEAT_RAMP.map((color, idx) => (
              <div
                key={idx}
                style={{ backgroundColor: color }}
                className="w-4 h-2.5 rounded-[1px] border border-black/10"
              />
            ))}
          </div>
          <span className="text-[10px] text-[#8A8F98]">Hotter</span>
        </div>
      </div>
    </div>
  );
};

