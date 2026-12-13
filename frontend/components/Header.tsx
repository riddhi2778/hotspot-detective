"use client";

import React from "react";

interface HeaderProps {
  activeDashboard: "diagnostics" | "settings";
  onChangeDashboard: (mode: "diagnostics" | "settings") => void;
  useLiveAgent: boolean;
  onToggleLive: (val: boolean) => void;
  isStreaming: boolean;
  totalCells?: number;
  dateRange?: string;
  hasLiveApiKey?: boolean;
}

export const Header: React.FC<HeaderProps> = ({
  activeDashboard,
  onChangeDashboard,
  useLiveAgent,
  onToggleLive,
  totalCells,
  dateRange = "Apr 1 to Jun 15, 2026",
  hasLiveApiKey = false,
}) => {
  return (
    <header className="bg-white border-b border-[#E4E2DC] px-4 flex items-center justify-between h-12 shrink-0 select-none">
      {/* Left: Text wordmark and context info */}
      <div className="flex items-center gap-3">
        <span
          onClick={() => onChangeDashboard("diagnostics")}
          className="text-[14px] font-semibold text-[#16181D] tracking-tight cursor-pointer hover:opacity-80 transition-opacity"
        >
          Hotspot Detective
        </span>
        <span className="text-[12px] text-[#8A8F98]">
          Jaipur · 300 m grid · {(totalCells ?? 0) > 0 ? `${totalCells!.toLocaleString()} cells · ` : ""}{dateRange}
        </span>
      </div>

      {/* Right: Dashboard Switch and Replay | Live segmented control */}
      <div className="flex items-center gap-3">

        {/* Dashboard Switcher */}
        <div className="flex items-center p-0.5 rounded-[6px] border border-[#E4E2DC] bg-[#F7F6F3] text-[12px]">
          <button
            type="button"
            onClick={() => onChangeDashboard("diagnostics")}
            className={`px-2.5 py-1 rounded-[4px] transition-colors font-medium ${
              activeDashboard === "diagnostics"
                ? "bg-white text-[#16181D] shadow-xs"
                : "text-[#5B6068] hover:text-[#16181D]"
            }`}
          >
            Diagnostics
          </button>
          <button
            type="button"
            onClick={() => onChangeDashboard("settings")}
            className={`px-2.5 py-1 rounded-[4px] transition-colors font-medium ${
              activeDashboard === "settings"
                ? "bg-white text-[#16181D] shadow-xs"
                : "text-[#5B6068] hover:text-[#16181D]"
            }`}
          >
            Settings & Telemetry
          </button>
        </div>

        {/* Replay | Live Segmented Control */}
        <div className="flex items-center p-0.5 rounded-[6px] border border-[#E4E2DC] bg-[#F7F6F3] text-[12px]">
          <button
            type="button"
            onClick={() => onToggleLive(false)}
            className={`px-3 py-1 rounded-[4px] transition-colors font-medium ${
              !useLiveAgent
                ? "bg-[#16181D] text-white"
                : "text-[#5B6068] hover:text-[#16181D]"
            }`}
          >
            Replay
          </button>
          <button
            type="button"
            onClick={() => onToggleLive(true)}
            title={
              hasLiveApiKey
                ? "Run Agent (attempts configured API; falls back to offline emulator on failure)"
                : "Run Agent (offline emulator — no live API key configured)"
            }
            className={`px-3 py-1 rounded-[4px] transition-colors font-medium ${
              useLiveAgent
                ? "bg-[#16181D] text-white"
                : "text-[#5B6068] hover:text-[#16181D]"
            }`}
          >
            Run Agent
          </button>
        </div>
      </div>
    </header>
  );
};
