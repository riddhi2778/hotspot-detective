"use client";

import React, { useState, useEffect, useRef, useMemo } from "react";
import { LocateFixed, Maximize2 } from "lucide-react";
import { CellSummary } from "./RankedHotspots";
import {
  MapLayer,
  GridCellTuple,
  DEFAULT_BBOX_WGS84,
  LAYER_RAMPS,
  isFiniteNumber,
  getLayerMetricValue,
  getLayerColor,
  formatCellLocalityDisplay,
  isFullGridVersionValid,
  lonToMercX,
  latToMercY,
  mercYToLat,
  getMercatorBounds,
  getFitWorldPxPerUnit,
  getCityFocusCamera,
  projectMercatorToScreen,
  computeScaleBar,
  computeTileCoverage,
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

const DEFAULT_VIEW = { w: 800, h: 400 };
const CELL_DLON_DEG = 0.00302;
const CELL_DLAT_DEG = 0.00271;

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
  const [viewSize, setViewSize] = useState<{ w: number; h: number }>(DEFAULT_VIEW);
  const mercBounds = useMemo(() => getMercatorBounds(gridBounds), [gridBounds]);
  const initialCityCamera = getCityFocusCamera(DEFAULT_VIEW.w, DEFAULT_VIEW.h, gridBounds);
  const [zoomLevel, setZoomLevel] = useState<number>(initialCityCamera.zoom);
  const [center, setCenter] = useState<{ x: number; y: number }>({
    x: initialCityCamera.centerX,
    y: initialCityCamera.centerY,
  });
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const [hoveredCellId, setHoveredCellId] = useState<number | null>(null);
  const [failedTiles, setFailedTiles] = useState<Record<string, boolean>>({});
  const [loadedTilesCount, setLoadedTilesCount] = useState<number>(0);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const userCameraLockedRef = useRef<boolean>(false);
  const dragStateRef = useRef<{
    active: boolean;
    moved: boolean;
    startX: number;
    startY: number;
    origCenterX: number;
    origCenterY: number;
  }>({ active: false, moved: false, startX: 0, startY: 0, origCenterX: 0, origCenterY: 0 });

  const [minLon, minLat, maxLon, maxLat] = gridBounds;

  const hasValidFullGrid = isFullGridVersionValid(
    gridCells.length,
    datasetVersion,
    gridDatasetVersion
  );

  // Track exact pixel dimensions of map viewport so canvas, tiles, and SVG share 1:1 Web Mercator scale
  useEffect(() => {
    const el = containerRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const syncSize = () => {
      const w = Math.max(300, Math.round(el.clientWidth));
      const h = Math.max(240, Math.round(el.clientHeight));
      setViewSize((prev) => (prev.w === w && prev.h === h ? prev : { w, h }));
    };
    syncSize();
    const ro = new ResizeObserver(syncSize);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Reset camera lock when dataset bounds change
  const boundsKey = gridBounds.join(",");
  useEffect(() => {
    userCameraLockedRef.current = false;
  }, [boundsKey]);

  // Keep default Landscape City Focus aligned cleanly to measured container dimensions until user moves camera
  useEffect(() => {
    if (userCameraLockedRef.current) return;
    const cam = getCityFocusCamera(viewSize.w, viewSize.h, gridBounds);
    setZoomLevel(cam.zoom);
    setCenter({ x: cam.centerX, y: cam.centerY });
  }, [viewSize.w, viewSize.h, boundsKey, gridBounds]);

  const fitWorldPx = getFitWorldPxPerUnit(viewSize.w, viewSize.h, gridBounds, 36, 22);
  const worldPxPerUnit = fitWorldPx * zoomLevel;

  const clampCenter = (cx: number, cy: number, z: number) => {
    if (z <= 1) return { x: mercBounds.cx, y: mercBounds.cy };
    const padX = mercBounds.spanX * 0.45;
    const padY = mercBounds.spanY * 0.45;
    return {
      x: Math.max(mercBounds.x0 - padX, Math.min(mercBounds.x1 + padX, cx)),
      y: Math.max(mercBounds.y0 - padY, Math.min(mercBounds.y1 + padY, cy)),
    };
  };

  const applyZoom = (
    nextZoomRaw: number,
    anchorX = viewSize.w / 2,
    anchorY = viewSize.h / 2
  ) => {
    userCameraLockedRef.current = true;
    const nextZoom = Math.max(1, Math.min(16, Number(nextZoomRaw.toFixed(2))));
    if (nextZoom <= 1) {
      setZoomLevel(1);
      setCenter({ x: mercBounds.cx, y: mercBounds.cy });
      return;
    }
    const worldX = center.x + (anchorX - viewSize.w / 2) / worldPxPerUnit;
    const worldY = center.y + (anchorY - viewSize.h / 2) / worldPxPerUnit;
    const nextWorldPx = fitWorldPx * nextZoom;
    const nextCx = worldX - (anchorX - viewSize.w / 2) / nextWorldPx;
    const nextCy = worldY - (anchorY - viewSize.h / 2) / nextWorldPx;
    setZoomLevel(nextZoom);
    setCenter(clampCenter(nextCx, nextCy, nextZoom));
  };

  const fitFullStudyArea = () => {
    userCameraLockedRef.current = true;
    setZoomLevel(1);
    setCenter({ x: mercBounds.cx, y: mercBounds.cy });
  };

  const resetToCityFocus = () => {
    userCameraLockedRef.current = true;
    const cam = getCityFocusCamera(viewSize.w, viewSize.h, gridBounds);
    setZoomLevel(cam.zoom);
    setCenter({ x: cam.centerX, y: cam.centerY });
  };

  const focusSelectedCell = () => {
    const target = cells.find((c) => c.cell_id === activeCellId);
    if (!target) return;
    userCameraLockedRef.current = true;
    const nextZoom = Math.max(7.5, zoomLevel);
    setZoomLevel(nextZoom);
    setCenter(
      clampCenter(lonToMercX(target.centroid_lon), latToMercY(target.centroid_lat), nextZoom)
    );
  };

  const tileCoverage = useMemo(
    () =>
      computeTileCoverage(
        center.x,
        center.y,
        worldPxPerUnit,
        viewSize.w,
        viewSize.h
      ),
    [center.x, center.y, worldPxPerUnit, viewSize.w, viewSize.h]
  );

  // Approximate 300 m grid cell width/height in current screen pixels
  const midLat = (minLat + maxLat) / 2;
  const cellW = Math.max(
    1.5,
    (CELL_DLON_DEG / 360) * worldPxPerUnit
  );
  const cellH = Math.max(
    1.5,
    (latToMercY(midLat - CELL_DLAT_DEG / 2) - latToMercY(midLat + CELL_DLAT_DEG / 2)) *
      worldPxPerUnit
  );

  // Render all observed 300 m cells aligned in Web Mercator coordinates without blurring or interpolation
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = typeof window !== "undefined" ? Math.min(2, window.devicePixelRatio || 1) : 1;
    const { w, h } = viewSize;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.imageSmoothingEnabled = false;
    ctx.clearRect(0, 0, w, h);

    if (!hasValidFullGrid) return;

    ctx.globalAlpha = 0.78;
    const halfW = w / 2;
    const halfH = h / 2;
    const seam = 0.35;

    for (let i = 0; i < gridCells.length; i++) {
      const [, lon, lat, excessMed, pop, treeFrac] = gridCells[i];
      const x = halfW + (lonToMercX(lon) - center.x) * worldPxPerUnit;
      const y = halfH + (latToMercY(lat) - center.y) * worldPxPerUnit;
      if (x + cellW < -2 || x - cellW > w + 2 || y + cellH < -2 || y - cellH > h + 2) {
        continue;
      }
      const metric =
        activeLayer === "heat" ? excessMed : activeLayer === "people" ? pop : treeFrac;
      ctx.fillStyle = getLayerColor(activeLayer, metric);
      ctx.fillRect(x - cellW / 2, y - cellH / 2, cellW + seam, cellH + seam);
    }
    ctx.globalAlpha = 1;
  }, [
    gridCells,
    hasValidFullGrid,
    activeLayer,
    viewSize,
    center.x,
    center.y,
    worldPxPerUnit,
    cellW,
    cellH,
  ]);

  const hoveredCell = cells.find((c) => c.cell_id === hoveredCellId) || null;
  const activeCell = cells.find((c) => c.cell_id === activeCellId) || null;
  const rampMeta = LAYER_RAMPS[activeLayer];
  const centerLatDeg = mercYToLat(center.y);
  const scaleBar = computeScaleBar(worldPxPerUnit, centerLatDeg);
  const failedCount = Object.keys(failedTiles).length;
  const basemapOffline = loadedTilesCount === 0 && failedCount > 0;

  // Attach non-passive wheel listener so map zoom never scrolls page or warns about passive default prevention
  const wheelHandlerRef = useRef<(e: WheelEvent) => void>(() => {});
  wheelHandlerRef.current = (e: WheelEvent) => {
    e.preventDefault();
    const rect = containerRef.current?.getBoundingClientRect();
    if (!rect) return;
    const anchorX = e.clientX - rect.left;
    const anchorY = e.clientY - rect.top;
    const factor = e.deltaY < 0 ? 1.25 : 1 / 1.25;
    applyZoom(zoomLevel * factor, anchorX, anchorY);
  };

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const listener = (e: WheelEvent) => wheelHandlerRef.current(e);
    el.addEventListener("wheel", listener, { passive: false });
    return () => el.removeEventListener("wheel", listener);
  }, []);

  return (
    <div className="bg-white border border-[#E4E2DC] rounded-[8px] h-[400px] relative overflow-hidden flex flex-col select-none">
      {/* Top Left: Layer Switcher */}
      <div className="absolute top-3 left-3 z-20 flex items-center p-0.5 rounded-[7px] border border-[#DFDDD6] bg-white/95 backdrop-blur-sm text-[12px] shadow-sm">
        <button
          type="button"
          onClick={() => setActiveLayer("heat")}
          className={`px-2.5 py-1 rounded-[5px] font-medium transition-colors ${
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
          className={`px-2.5 py-1 rounded-[5px] font-medium transition-colors ${
            activeLayer === "people"
              ? "bg-[#16181D] text-white"
              : "text-[#5B6068] hover:text-[#16181D]"
          }`}
        >
          Est. population
        </button>
        <button
          type="button"
          onClick={() => setActiveLayer("tree")}
          className={`px-2.5 py-1 rounded-[5px] font-medium transition-colors ${
            activeLayer === "tree"
              ? "bg-[#16181D] text-white"
              : "text-[#5B6068] hover:text-[#16181D]"
          }`}
        >
          Tree cover
        </button>
      </div>

      {/* Top Right: Fit Full Study Area + Zoom, City Reset & Selected Focus Controls */}
      <div className="absolute top-3 right-3 z-20 flex items-start gap-1.5">
        <button
          type="button"
          data-testid="fit-full-study-area"
          aria-label="Fit full study area"
          onClick={fitFullStudyArea}
          className={`h-8 ${viewSize.w >= 540 ? "px-2.5" : "w-8 justify-center"} rounded-[7px] border text-[11px] font-medium flex items-center gap-1.5 shadow-sm transition-colors backdrop-blur-sm ${
            zoomLevel <= 1.02
              ? "border-[#16181D] bg-[#16181D] text-white"
              : "border-[#DFDDD6] bg-white/95 hover:bg-[#F4F3EF] text-[#16181D]"
          }`}
          title="Fit full study area (all 11,312 cells at 1.0x)"
        >
          <Maximize2 className="w-3.5 h-3.5 shrink-0" />
          {viewSize.w >= 540 && <span>Fit full study area</span>}
        </button>

        <div className="flex flex-col gap-1.5">
          <div className="flex flex-col rounded-[7px] border border-[#DFDDD6] bg-white/95 backdrop-blur-sm shadow-sm overflow-hidden">
            <button
              type="button"
              onClick={() => applyZoom(zoomLevel * 1.5)}
              className="w-8 h-8 hover:bg-[#F4F3EF] text-[#16181D] font-mono font-medium flex items-center justify-center text-[15px] border-b border-[#ECEAE4] transition-colors"
              title="Zoom in (up to 16x) to separate neighboring hotspots"
            >
              +
            </button>
            <button
              type="button"
              onClick={() => applyZoom(zoomLevel / 1.5)}
              disabled={zoomLevel <= 1}
              className="w-8 h-8 hover:bg-[#F4F3EF] disabled:opacity-40 text-[#16181D] font-mono font-medium flex items-center justify-center text-[15px] border-b border-[#ECEAE4] transition-colors"
              title="Zoom out"
            >
              −
            </button>
            <button
              type="button"
              data-testid="reset-city-focus"
              onClick={resetToCityFocus}
              className="w-8 h-7 hover:bg-[#F4F3EF] text-[#5B6068] font-mono font-medium flex items-center justify-center text-[10px] transition-colors"
              title="Reset to Landscape City Focus"
            >
              {zoomLevel.toFixed(1)}×
            </button>
          </div>

          {activeCell && (
            <button
              type="button"
              onClick={focusSelectedCell}
              className="w-8 h-8 rounded-[7px] border border-[#DFDDD6] bg-white/95 hover:bg-[#F4F3EF] text-[#B54708] flex items-center justify-center shadow-sm transition-colors"
              title="Zoom to selected hotspot cell"
              aria-label="Zoom to selected hotspot cell"
            >
              <LocateFixed className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {/* Synchronized Web Mercator Basemap + Full-Grid Canvas + Vector Labels + Markers */}
      <div
        ref={containerRef}
        onPointerDown={(e) => {
          dragStateRef.current = {
            active: true,
            moved: false,
            startX: e.clientX,
            startY: e.clientY,
            origCenterX: center.x,
            origCenterY: center.y,
          };
          setIsDragging(false);
        }}
        onPointerMove={(e) => {
          const st = dragStateRef.current;
          if (!st.active || zoomLevel <= 1) return;
          const dx = e.clientX - st.startX;
          const dy = e.clientY - st.startY;
          if (Math.abs(dx) > 4 || Math.abs(dy) > 4) {
            st.moved = true;
            userCameraLockedRef.current = true;
            setIsDragging(true);
          }
          if (st.moved) {
            const nextCx = st.origCenterX - dx / worldPxPerUnit;
            const nextCy = st.origCenterY - dy / worldPxPerUnit;
            setCenter(clampCenter(nextCx, nextCy, zoomLevel));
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
        className={`w-full h-full relative bg-[#F2F1EC] overflow-hidden ${
          zoomLevel > 1 ? (isDragging ? "cursor-grabbing" : "cursor-grab") : "cursor-default"
        }`}
      >
        {/* Subtle Light-Grey Esri World Light Gray Base (Land & Roads Under Grid) */}
        <div
          aria-hidden="true"
          className="absolute inset-0 pointer-events-none overflow-hidden"
        >
          {tileCoverage.tiles.map((tile) => {
            if (failedTiles[tile.key]) return null;
            return (
              <img
                key={`base-${tile.key}`}
                src={`https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/${tile.z}/${tile.y}/${tile.x}`}
                alt=""
                draggable={false}
                onLoad={() => setLoadedTilesCount((c) => c + 1)}
                onError={() =>
                  setFailedTiles((prev) => (prev[tile.key] ? prev : { ...prev, [tile.key]: true }))
                }
                style={{
                  position: "absolute",
                  left: `${tile.left}px`,
                  top: `${tile.top}px`,
                  width: `${tile.size + 0.75}px`,
                  height: `${tile.size + 0.75}px`,
                  maxWidth: "none",
                }}
              />
            );
          })}
        </div>

        {/* Unblurred 11,312 Observed 300 m Grid Cells */}
        <canvas
          ref={canvasRef}
          aria-label="Observed Jaipur 300 m grid layer"
          className="absolute inset-0 w-full h-full pointer-events-none"
        />

        {/* Crisp Locality & Road Reference Labels Above Grid Squares, Below Markers */}
        <div
          aria-hidden="true"
          className="absolute inset-0 pointer-events-none overflow-hidden"
          style={{ opacity: 0.92 }}
        >
          {tileCoverage.tiles.map((tile) => {
            if (failedTiles[`lbl-${tile.key}`]) return null;
            return (
              <img
                key={`lbl-${tile.key}`}
                src={`https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/${tile.z}/${tile.y}/${tile.x}`}
                alt=""
                draggable={false}
                onError={() =>
                  setFailedTiles((prev) =>
                    prev[`lbl-${tile.key}`] ? prev : { ...prev, [`lbl-${tile.key}`]: true }
                  )
                }
                style={{
                  position: "absolute",
                  left: `${tile.left}px`,
                  top: `${tile.top}px`,
                  width: `${tile.size + 0.75}px`,
                  height: `${tile.size + 0.75}px`,
                  maxWidth: "none",
                }}
              />
            );
          })}
        </div>

        {/* Interactive Circular Numbered Hotspot Overlay (True 1:1 Screen SVG Coordinates) */}
        <svg
          id="jaipurMapCanvas"
          viewBox={`0 0 ${viewSize.w} ${viewSize.h}`}
          className="absolute inset-0 w-full h-full"
        >
          <defs>
            <filter id="markerShadow" x="-30%" y="-30%" width="160%" height="160%">
              <feDropShadow dx="0" dy="1" stdDeviation="1.2" floodColor="#16181D" floodOpacity="0.28" />
            </filter>
          </defs>

          {[...cells]
            .sort((a, b) => {
              const pa = a.cell_id === activeCellId ? 2 : a.cell_id === hoveredCellId ? 1 : 0;
              const pb = b.cell_id === activeCellId ? 2 : b.cell_id === hoveredCellId ? 1 : 0;
              return pa - pb;
            })
            .map((c) => {
              const { x, y } = projectMercatorToScreen(
                c.centroid_lon,
                c.centroid_lat,
                center.x,
                center.y,
                worldPxPerUnit,
                viewSize.w,
                viewSize.h
              );
              if (x < -28 || x > viewSize.w + 28 || y < -28 || y > viewSize.h + 28) {
                return null;
              }
              const isSelected = c.cell_id === activeCellId;
              const isHovered = c.cell_id === hoveredCellId;
              const radius = isSelected ? 10 : isHovered ? 9.5 : 8;
              const fillColor = isSelected ? "#B54708" : "#16181D";

              return (
                <g
                  key={c.cell_id}
                  data-cell-id={c.cell_id}
                  data-priority-rank={c.priority_rank}
                  className="cursor-pointer"
                  onClick={() => {
                    if (!dragStateRef.current.moved) onSelectCell(c.cell_id);
                  }}
                  onMouseEnter={() => setHoveredCellId(c.cell_id)}
                  onMouseLeave={() => setHoveredCellId(null)}
                >
                  {/* Selected 300 m grid cell outline when zoomed enough to resolve cell square */}
                  {isSelected && cellW >= 6 && (
                    <rect
                      x={x - cellW / 2}
                      y={y - cellH / 2}
                      width={cellW}
                      height={cellH}
                      fill="none"
                      stroke="#B54708"
                      strokeWidth="1.5"
                      strokeOpacity="0.75"
                      pointerEvents="none"
                    />
                  )}

                  {isSelected && (
                    <circle
                      cx={x}
                      cy={y}
                      r={radius + 4.5}
                      fill="none"
                      stroke="#B54708"
                      strokeWidth="1.75"
                      strokeOpacity="0.45"
                      pointerEvents="none"
                      className="selected-ring-pulse"
                    />
                  )}

                  <circle
                    data-marker-badge="true"
                    cx={x}
                    cy={y}
                    r={radius}
                    fill={fillColor}
                    stroke="#FFFFFF"
                    strokeWidth={isSelected ? "2" : "1.5"}
                    filter="url(#markerShadow)"
                  />
                  <text
                    x={x}
                    y={y + 3.2}
                    fill="#FFFFFF"
                    fontSize={isSelected ? "9" : "8.5"}
                    fontWeight="600"
                    textAnchor="middle"
                    fontFamily="Inter, sans-serif"
                  >
                    {c.priority_rank}
                  </text>
                </g>
              );
            })}
        </svg>

        {/* Compact Locality-Based Hover Tooltip */}
        {hoveredCell && (() => {
          const { x, y } = projectMercatorToScreen(
            hoveredCell.centroid_lon,
            hoveredCell.centroid_lat,
            center.x,
            center.y,
            worldPxPerUnit,
            viewSize.w,
            viewSize.h
          );
          const loc = formatCellLocalityDisplay(hoveredCell);
          const val = getLayerMetricValue(hoveredCell, activeLayer);
          const left = Math.min(viewSize.w - 260, Math.max(12, x + 14));
          const top = Math.max(12, Math.min(viewSize.h - 68, y - 24));

          return (
            <div
              role="tooltip"
              style={{ left: `${left}px`, top: `${top}px` }}
              className="absolute z-30 pointer-events-none bg-white/[0.97] border border-[#D7D4CC] rounded-[6px] px-2.5 py-1.5 shadow-md text-[#16181D] max-w-[250px]"
            >
              <div className="flex items-center gap-1.5 text-[11px] leading-tight">
                <span className="inline-flex items-center justify-center px-1.5 py-0.5 rounded-full bg-[#16181D] text-white text-[9px] font-mono font-semibold shrink-0">
                  #{hoveredCell.priority_rank}
                </span>
                <span className="font-semibold truncate">
                  {loc.hasLocality ? loc.primaryLabel : `Cell #${hoveredCell.cell_id}`}
                </span>
                <span className="text-[#6B7280] font-mono shrink-0">
                  {loc.hasLocality ? `· Cell #${hoveredCell.cell_id}` : "(Locality unavailable)"}
                </span>
              </div>
              <div className="text-[11px] mt-1 leading-tight text-[#5B6068]">
                {activeLayer === "heat" && (
                  <>
                    <span className="font-mono font-semibold text-[#B54708]">
                      {val === null ? "Unavailable" : `${val >= 0 ? "+" : ""}${val.toFixed(2)} °C`}
                    </span>{" "}
                    <span>vs median</span>
                    {isFiniteNumber(hoveredCell.observed_lst_c) && (
                      <span> · Obs {hoveredCell.observed_lst_c.toFixed(1)} °C</span>
                    )}
                  </>
                )}
                {activeLayer === "people" && (
                  <>
                    <span className="font-mono font-semibold text-[#16181D]">
                      {val === null ? "Unavailable" : Math.round(val).toLocaleString()}
                    </span>{" "}
                    <span>est. pop. (WorldPop 2020)</span>
                  </>
                )}
                {activeLayer === "tree" && (
                  <>
                    <span className="font-mono font-semibold text-[#1B5E2D]">
                      {val === null ? "Unavailable" : `${(val * 100).toFixed(1)}%`}
                    </span>{" "}
                    <span>tree canopy (WorldCover 2021)</span>
                  </>
                )}
              </div>
            </div>
          );
        })()}
      </div>

      {/* Bottom Left: Data-Specific Multi-Stop Legend */}
      <div className="absolute bottom-3 left-3 z-20 bg-white/95 backdrop-blur-sm border border-[#DFDDD6] rounded-[6px] px-2.5 py-2 shadow-sm w-[224px] max-w-[calc(100%-24px)]">
        <div className="text-[11px] font-medium text-[#374151] mb-1.5 leading-snug">
          {rampMeta.legendTitle}
        </div>
        <div className="flex h-2.5 w-full rounded-[2px] overflow-hidden border border-black/10">
          {rampMeta.colors.map((color, idx) => (
            <div key={idx} style={{ backgroundColor: color }} className="flex-1 h-full" />
          ))}
        </div>
        <div className="flex justify-between text-[10px] font-mono text-[#6B7280] mt-1 tabular-nums">
          {rampMeta.ticks.map((tick, idx) => (
            <span key={idx}>{tick}</span>
          ))}
        </div>
      </div>

      {/* Bottom Right: Metric Scale Bar + Coverage & Basemap Attribution */}
      <div className="absolute bottom-3 right-3 z-20 flex flex-col items-end gap-1.5 pointer-events-none max-w-[calc(100%-252px)]">
        <div className="bg-white/95 backdrop-blur-sm border border-[#DFDDD6] rounded-[5px] px-2 py-1 shadow-sm flex items-center gap-2">
          <div
            data-testid="map-scale-bar"
            className="h-[5px] border-x-[1.5px] border-b-[1.5px] border-[#16181D]"
            style={{ width: `${scaleBar.widthPx}px` }}
          />
          <span className="text-[10px] font-mono font-medium text-[#16181D] tabular-nums">
            {scaleBar.label}
          </span>
        </div>

        <div className="bg-white/[0.94] backdrop-blur-sm border border-[#DFDDD6] rounded-[4px] px-2 py-0.5 text-[10px] font-mono text-[#5B6068] shadow-sm text-right leading-snug">
          {hasValidFullGrid
            ? `${gridCells.length.toLocaleString()} observed cells · ${minLon.toFixed(2)}–${maxLon.toFixed(2)}°E, ${minLat.toFixed(2)}–${maxLat.toFixed(2)}°N`
            : `Showing ${cells.length} selected priority cells only (full grid unavailable)`}
          {basemapOffline
            ? " · Basemap tiles unavailable offline"
            : " · Basemap: Esri, HERE, Garmin, © OpenStreetMap contributors"}
        </div>
      </div>
    </div>
  );
};
