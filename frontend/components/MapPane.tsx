"use client";

import React, { useState, useEffect, useRef } from "react";
import { CellSummary } from "./RankedHotspots";
import {
  MapLayer,
  GridCellTuple,
  DEFAULT_BBOX_WGS84,
  LAYER_RAMPS,
  getLayerMetricValue,
  getLayerColor,
  formatLayerTooltip,
  formatCellLocalityDisplay,
  isFullGridVersionValid,
} from "../utils/metrics";

interface MapPaneProps {
  cells: CellSummary[];
  gridCells?: GridCellTuple[];
  gridBounds?: [number, number, number, number];
  gridDatasetVersion?: string;
  datasetVersion?: string;
  activeCellId: number | null;
  onSelectCell: (id: number) => void;
}

export const MapPane: React.FC<MapPaneProps> = ({
  cells,
  gridCells = [],
  gridBounds = DEFAULT_BBOX_WGS84,
  gridDatasetVersion,
  datasetVersion,
  activeCellId,
  onSelectCell,
}) => {
  const [activeLayer, setActiveLayer] = useState<MapLayer>("heat");
  const [zoomLevel, setZoomLevel] = useState<number>(1);
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const [hoveredCellId, setHoveredCellId] = useState<number | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const dragStateRef = useRef<{
    active: boolean;
    moved: boolean;
    startX: number;
    startY: number;
    origPanX: number;
    origPanY: number;
  }>({ active: false, moved: false, startX: 0, startY: 0, origPanX: 0, origPanY: 0 });

  const [minLon, minLat, maxLon, maxLat] = gridBounds;
  const lonSpan = Math.max(1e-6, maxLon - minLon);
  const latSpan = Math.max(1e-6, maxLat - minLat);

  const hasValidFullGrid = isFullGridVersionValid(
    gridCells.length,
    datasetVersion,
    gridDatasetVersion
  );

  const clampPan = (px: number, py: number, z: number) => {
    if (z <= 1) return { x: 0, y: 0 };
    const maxPanX = 360 * z;
    const maxPanY = 170 * z;
    return {
      x: Math.max(-maxPanX, Math.min(maxPanX, px)),
      y: Math.max(-maxPanY, Math.min(maxPanY, py)),
    };
  };

  const applyZoom = (nextZoomRaw: number, anchorX = 380, anchorY = 180) => {
    const nextZoom = Math.max(1, Math.min(8, Number(nextZoomRaw.toFixed(2))));
    if (nextZoom <= 1) {
      setZoomLevel(1);
      setPan({ x: 0, y: 0 });
      return;
    }
    const worldX = (anchorX - 380 - pan.x) / zoomLevel + 380;
    const worldY = (anchorY - 180 - pan.y) / zoomLevel + 180;
    const nextPanX = anchorX - 380 - (worldX - 380) * nextZoom;
    const nextPanY = anchorY - 180 - (worldY - 180) * nextZoom;
    setZoomLevel(nextZoom);
    setPan(clampPan(nextPanX, nextPanY, nextZoom));
  };

  // Project WGS84 coordinates onto the 760x360 viewport with zoom + pan
  const getBaseCoords = (lon: number, lat: number) => ({
    bx: ((lon - minLon) / lonSpan) * 620 + 70,
    by: 330 - ((lat - minLat) / latSpan) * 290,
  });

  const getCoords = (lon: number, lat: number) => {
    const { bx, by } = getBaseCoords(lon, lat);
    return {
      x: (bx - 380) * zoomLevel + 380 + pan.x,
      y: (by - 180) * zoomLevel + 180 + pan.y,
    };
  };

  // Draw genuine 300 m observed cells onto aligned canvas under hotspot markers
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = typeof window !== "undefined" ? Math.min(2, window.devicePixelRatio || 1) : 1;
    const width = 760;
    const height = 360;
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);

    if (!hasValidFullGrid) return;

    // 300 m cell footprint scaled by zoom so cells pull apart cleanly
    const cellW = Math.max(3, (620 / 100) * 1.05 * zoomLevel);
    const cellH = Math.max(2.6, (290 / 111) * 1.05 * zoomLevel);

    for (let i = 0; i < gridCells.length; i++) {
      const [, lon, lat, excessMed, pop, treeFrac] = gridCells[i];
      const bx = ((lon - minLon) / lonSpan) * 620 + 70;
      const by = 330 - ((lat - minLat) / latSpan) * 290;
      const x = (bx - 380) * zoomLevel + 380 + pan.x;
      const y = (by - 180) * zoomLevel + 180 + pan.y;
      if (x + cellW < 0 || x - cellW > width || y + cellH < 0 || y - cellH > height) continue;

      const metric =
        activeLayer === "heat" ? excessMed : activeLayer === "people" ? pop : treeFrac;
      ctx.fillStyle = getLayerColor(activeLayer, metric);
      ctx.fillRect(x - cellW / 2, y - cellH / 2, cellW, cellH);
    }
  }, [gridCells, hasValidFullGrid, activeLayer, minLon, minLat, lonSpan, latSpan, zoomLevel, pan]);

  const hoveredCell = cells.find((c) => c.cell_id === hoveredCellId);
  const rampMeta = LAYER_RAMPS[activeLayer];

  return (
    <div className="bg-white border border-[#E4E2DC] rounded-[6px] h-[360px] relative overflow-hidden flex flex-col select-none">
      {/* Top Left: Layer Switch */}
      <div className="absolute top-3 left-3 z-20 flex items-center p-0.5 rounded-[6px] border border-[#E4E2DC] bg-white/95 backdrop-blur-xs text-[12px] shadow-xs">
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

      {/* Top Right: Zoom & Reset Controls */}
      <div className="absolute top-3 right-3 z-20 flex flex-col gap-1">
        <button
          type="button"
          onClick={() => applyZoom(zoomLevel * 1.5)}
          className="w-7 h-7 rounded-[4px] border border-[#E4E2DC] bg-white hover:bg-[#F1EFEA] text-[#16181D] font-mono font-medium flex items-center justify-center text-[14px] shadow-xs transition-colors"
          title="Zoom in (up to 8x) to separate overlapping cells"
        >
          +
        </button>
        <button
          type="button"
          onClick={() => applyZoom(zoomLevel / 1.5)}
          className="w-7 h-7 rounded-[4px] border border-[#E4E2DC] bg-white hover:bg-[#F1EFEA] text-[#16181D] font-mono font-medium flex items-center justify-center text-[14px] shadow-xs transition-colors"
          title="Zoom out"
        >
          −
        </button>
        {(zoomLevel > 1 || pan.x !== 0 || pan.y !== 0) && (
          <button
            type="button"
            onClick={() => {
              setZoomLevel(1);
              setPan({ x: 0, y: 0 });
            }}
            className="w-7 h-7 rounded-[4px] border border-[#E4E2DC] bg-white hover:bg-[#F1EFEA] text-[#5B6068] font-mono font-medium flex items-center justify-center text-[10px] shadow-xs transition-colors"
            title="Reset zoom and pan"
          >
            {zoomLevel.toFixed(1)}×
          </button>
        )}
      </div>

      {/* Synchronized Full-Grid Canvas + Interactive SVG Priority Overlay */}
      <div
        ref={containerRef}
        onPointerDown={(e) => {
          dragStateRef.current = {
            active: true,
            moved: false,
            startX: e.clientX,
            startY: e.clientY,
            origPanX: pan.x,
            origPanY: pan.y,
          };
          setIsDragging(false);
        }}
        onPointerMove={(e) => {
          const st = dragStateRef.current;
          if (!st.active || zoomLevel <= 1) return;
          const rect = containerRef.current?.getBoundingClientRect();
          if (!rect) return;
          const dx = ((e.clientX - st.startX) / rect.width) * 760;
          const dy = ((e.clientY - st.startY) / rect.height) * 360;
          if (Math.abs(e.clientX - st.startX) > 4 || Math.abs(e.clientY - st.startY) > 4) {
            st.moved = true;
            setIsDragging(true);
          }
          if (st.moved) {
            setPan(clampPan(st.origPanX + dx, st.origPanY + dy, zoomLevel));
          }
        }}
        onPointerUp={() => {
          dragStateRef.current.active = false;
          setTimeout(() => setIsDragging(false), 0);
        }}
        onPointerLeave={() => {
          dragStateRef.current.active = false;
          setIsDragging(false);
        }}
        onWheel={(e) => {
          const rect = containerRef.current?.getBoundingClientRect();
          if (!rect) return;
          const anchorX = ((e.clientX - rect.left) / rect.width) * 760;
          const anchorY = ((e.clientY - rect.top) / rect.height) * 360;
          const factor = e.deltaY < 0 ? 1.25 : 1 / 1.25;
          applyZoom(zoomLevel * factor, anchorX, anchorY);
        }}
        className={`w-full h-full relative bg-[#F7F6F3] ${
          zoomLevel > 1 ? (isDragging ? "cursor-grabbing" : "cursor-grab") : ""
        }`}
      >
        <canvas
          ref={canvasRef}
          aria-label="Observed Jaipur 300 m grid layer"
          className="absolute inset-0 w-full h-full pointer-events-none"
        />

        <svg
          id="jaipurMapCanvas"
          viewBox="0 0 760 360"
          preserveAspectRatio="none"
          className="absolute inset-0 w-full h-full"
        >
          {/* Subtle coordinate grid frame when full raster grid is unavailable */}
          {!hasValidFullGrid && (
            <>
              <pattern id="cityGrid" width="20" height="20" patternUnits="userSpaceOnUse">
                <path d="M 20 0 L 0 0 0 20" fill="none" stroke="#E4E2DC" strokeWidth="0.5" />
              </pattern>
              <rect width="760" height="360" fill="url(#cityGrid)" />
            </>
          )}

          {/* Study area bounding box outline */}
          <rect
            x={(70 - 380) * zoomLevel + 380 + pan.x}
            y={(40 - 180) * zoomLevel + 180 + pan.y}
            width={620 * zoomLevel}
            height={290 * zoomLevel}
            fill="none"
            stroke="#C7C4BC"
            strokeWidth="1"
            strokeDasharray="3,3"
          />

          {/* Selected priority 300 m hotspot markers (constant screen size so zoom spreads pins apart) */}
          {[...cells]
            .sort((a, b) => {
              const pa = a.cell_id === activeCellId ? 2 : a.cell_id === hoveredCellId ? 1 : 0;
              const pb = b.cell_id === activeCellId ? 2 : b.cell_id === hoveredCellId ? 1 : 0;
              return pa - pb;
            })
            .map((c) => {
              const { x, y } = getCoords(c.centroid_lon, c.centroid_lat);
              const isSelected = c.cell_id === activeCellId;
              const isHovered = c.cell_id === hoveredCellId;
              const metricVal = getLayerMetricValue(c, activeLayer);
              const fillColor = getLayerColor(activeLayer, metricVal);

              return (
                <g
                  key={c.cell_id}
                  className="cursor-pointer"
                  onClick={() => {
                    if (!dragStateRef.current.moved) onSelectCell(c.cell_id);
                  }}
                  onMouseEnter={() => setHoveredCellId(c.cell_id)}
                  onMouseLeave={() => setHoveredCellId(null)}
                >
                  <rect
                    x={x - 9}
                    y={y - 9}
                    width="18"
                    height="18"
                    fill={fillColor}
                    stroke={isHovered || isSelected ? "#16181D" : "#FFFFFF"}
                    strokeWidth={isHovered || isSelected ? "1.5" : "0.9"}
                    rx="2"
                  />
                  <circle cx={x} cy={y} r="6" fill="#16181D" />
                  <text
                    x={x}
                    y={y + 3}
                    fill="#FFFFFF"
                    fontSize="8"
                    fontWeight="600"
                    textAnchor="middle"
                    fontFamily="Inter"
                  >
                    {c.priority_rank}
                  </text>

                  {isSelected && (
                    <rect
                      x={x - 12}
                      y={y - 12}
                      width="24"
                      height="24"
                      fill="none"
                      stroke="#16181D"
                      strokeWidth="2"
                      rx="3"
                      className="selected-ring-pulse"
                    />
                  )}
                </g>
              );
            })}

          {/* Hover Tooltip */}
          {hoveredCell && (() => {
            const { x, y } = getCoords(hoveredCell.centroid_lon, hoveredCell.centroid_lat);
            const loc = formatCellLocalityDisplay(hoveredCell);
            const name = loc.hasLocality
              ? `${loc.primaryLabel} (Cell #${hoveredCell.cell_id})`
              : `Cell #${hoveredCell.cell_id} (Locality unavailable)`;
            const tooltipText = formatLayerTooltip(name, hoveredCell, activeLayer);
            const tooltipWidth = Math.max(180, tooltipText.length * 5.7 + 16);
            const tooltipX = Math.min(760 - tooltipWidth - 10, Math.max(10, x + 14));
            const tooltipY = Math.max(24, y - 10);

            return (
              <g className="pointer-events-none">
                <rect
                  x={tooltipX}
                  y={tooltipY - 14}
                  width={tooltipWidth}
                  height="22"
                  fill="#FFFFFF"
                  stroke="#E4E2DC"
                  strokeWidth="1"
                  rx="4"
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
          })()}
        </svg>
      </div>

      {/* Bottom Left: Variable-Specific Map Legend */}
      <div className="absolute bottom-3 left-3 z-20 bg-white/95 backdrop-blur-xs border border-[#E4E2DC] rounded-[4px] p-2 space-y-1 shadow-xs">
        <div className="text-[11px] font-medium text-[#5B6068]">{rampMeta.legendTitle}</div>
        <div className="flex items-center gap-1.5">
          <span className="text-[10px] text-[#8A8F98]">{rampMeta.lowLabel}</span>
          <div className="flex items-center gap-0.5">
            {rampMeta.colors.map((color, idx) => (
              <div
                key={idx}
                style={{ backgroundColor: color }}
                className="w-4 h-2.5 rounded-[1px] border border-black/10"
              />
            ))}
          </div>
          <span className="text-[10px] text-[#8A8F98]">{rampMeta.highLabel}</span>
        </div>
      </div>

      {/* Bottom Right: Data Extent & Coverage Truth Badge */}
      <div className="absolute bottom-3 right-3 z-20 bg-white/95 backdrop-blur-xs border border-[#E4E2DC] rounded-[4px] px-2 py-1 text-[10px] font-mono text-[#5B6068] shadow-xs">
        {hasValidFullGrid
          ? `${gridCells.length.toLocaleString()} observed cells · ${minLon.toFixed(2)}–${maxLon.toFixed(2)}°E, ${minLat.toFixed(2)}–${maxLat.toFixed(2)}°N`
          : `Showing ${cells.length} selected priority cells only (full grid unavailable)`}
      </div>
    </div>
  );
};
