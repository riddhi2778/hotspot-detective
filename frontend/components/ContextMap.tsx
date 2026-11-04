"use client";

import React, { useEffect, useRef } from "react";

interface Cell {
  cell_id: number;
  centroid_lat: number;
  centroid_lon: number;
  observed_lst_c: number;
  excess_lst_c: number;
  population: number;
  priority_rank: number;
}

interface ContextMapProps {
  cells: Cell[];
  activeCellId: number | null;
  onSelectCell: (id: number) => void;
}

export const ContextMap: React.FC<ContextMapProps> = ({
  cells,
  activeCellId,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !cells.length) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    ctx.clearRect(0, 0, canvas.width, canvas.height);

    const minLon = 75.65, maxLon = 75.95;
    const minLat = 26.75, maxLat = 27.05;

    // Draw boundary border (1px slate)
    ctx.strokeStyle = "#334155";
    ctx.lineWidth = 1;
    ctx.strokeRect(8, 8, canvas.width - 16, canvas.height - 16);

    // Grid center guide lines (neutral slate)
    ctx.strokeStyle = "#1e293b";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(canvas.width / 2, 8);
    ctx.lineTo(canvas.width / 2, canvas.height - 8);
    ctx.moveTo(8, canvas.height / 2);
    ctx.lineTo(canvas.width - 8, canvas.height / 2);
    ctx.stroke();

    // Hotspot points (amber accent for heat only)
    cells.forEach((c) => {
      const x =
        8 + ((c.centroid_lon - minLon) / (maxLon - minLon)) * (canvas.width - 16);
      const y =
        canvas.height -
        8 -
        ((c.centroid_lat - minLat) / (maxLat - minLat)) * (canvas.height - 16);

      const isActive = c.cell_id === activeCellId;

      ctx.beginPath();
      ctx.arc(x, y, isActive ? 5 : 2.5, 0, 2 * Math.PI);
      ctx.fillStyle = "#f59e0b"; // Amber heat accent
      ctx.fill();

      if (isActive) {
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 1.5;
        ctx.stroke();
      }
    });
  }, [cells, activeCellId]);

  return (
    <div className="p-2 border-t border-slate-800 bg-slate-950 flex flex-col items-center">
      <div className="w-full flex items-center justify-between text-xs text-slate-400 mb-1 px-1">
        <span className="font-medium text-slate-300">Spatial Footprint</span>
        <span className="font-mono text-slate-500">25 Hotspots</span>
      </div>
      <canvas
        ref={canvasRef}
        width={260}
        height={110}
        className="rounded border border-slate-800 bg-slate-900"
      />
    </div>
  );
};
